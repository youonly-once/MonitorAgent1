"""
Event Agent 的图节点实现模块。

包含 LlmNode（大模型推理节点）和 ConfirmNode（用户确认中断节点）。
所有节点均遵循 LangGraph 节点协议：接收 state 字典，返回更新后的 state 片段。
"""
from langchain_core.messages import message_chunk_to_message, AIMessage, ToolMessage, SystemMessage, \
    BaseMessage
from langgraph.config import get_stream_writer
from langgraph.types import interrupt


class ToolExecutorNode:
    """
    工具执行节点。

    替代 LangGraph 预构建的 ToolNode，增加对工具执行过程的实时推送：
    - 执行前提示正在调用哪个工具；
    - 执行失败时通过 stream writer 把错误信息推送给客户端，避免"服务端报错但客户端无输出"；
    - 同时将错误信息包装成 ToolMessage 返回给 LLM，保持图流程不中断。
    """

    NAME = "tool"

    def __init__(self, tools):
        """
        初始化 ToolExecutorNode。

        Args:
            tools: 工具对象列表，每个工具需支持 ainvoke 方法且具有 name 属性。
        """
        self.tools = {t.name: t for t in tools}

    async def __call__(self, state):
        """
        执行工具调用。

        从 state["tool_calls"] 读取经用户批准的工具调用列表，
        逐个执行；捕获异常并通过 stream writer 推送错误信息。

        Args:
            state: 当前图状态，需包含 tool_calls（经批准的工具列表）和 messages。

        Returns:
            dict: 包含 messages 键的状态更新片段，值为工具执行结果 ToolMessage 列表。
        """
        writer = get_stream_writer()
        tool_calls = state.get("tool_calls", []) or []
        writer(f"[{type(self).__name__}] 收到 {len(tool_calls)} 个经批准的工具调用\n")

        results = []
        for idx, tc in enumerate(tool_calls, 1):
            name = tc.get("name")
            args = tc.get("args", {}) or {}
            tc_id = tc.get("id")
            tool = self.tools.get(name)

            if tool is None:
                msg = f"工具 {name} 不存在，无法执行\n"
                writer(f"[{type(self).__name__}] {msg}\n")
                results.append(ToolMessage(content=msg, tool_call_id=tc_id))
                continue

            writer(f"[{type(self).__name__}] ({idx}/{len(tool_calls)}) 正在执行工具：{name}({args})\n")
            try:
                result = await tool.ainvoke(args)
                # result 可能是字符串、ToolMessage 或其它带 content 的对象
                if isinstance(result, str):
                    content = result
                elif hasattr(result, "content"):
                    content = result.content
                else:
                    content = str(result)
                # 截断过长的结果用于日志展示
                preview = content if len(content) <= 200 else content[:200] + "..."
                writer(f"[{type(self).__name__}] 工具 {name} 执行成功，结果预览：{preview}\n")
                results.append(ToolMessage(content=content, tool_call_id=tc_id))
            except Exception as e:
                err = f"工具 {name} 执行失败：{e}"
                writer(f"[{type(self).__name__}] {err}\n")
                # 把错误信息作为 ToolMessage 返回，LLM 可据此生成补救回复
                results.append(ToolMessage(content=err, tool_call_id=tc_id))

        writer(f"[{type(self).__name__}] 工具执行阶段完成，共产生 {len(results)} 条结果\n")
        return {"messages": results}

class ConfirmNode:
    """
    用户确认节点。

    当 LLM 产生 tool_calls 时，本节点通过 interrupt 暂停图执行，
    等待用户审批。审批结果（approved）将决定后续路由走向。
    """

    NAME = "confirm"

    def __init__(self, prompt_engine=None):
        """
        初始化 ConfirmNode。

        Args:
            prompt_engine: 提示词模板引擎实例。
        """
        self.prompt_engine = prompt_engine

    async def __call__(self, state):
        """
        执行用户确认逻辑。

        遍历 LLM 产生的所有 tool_calls，对每个工具调用中断并等待用户审批。

        Args:
            state: 当前图状态，需包含 messages（最后一条为 AIMessage 且含 tool_calls）。

        Returns:
            dict: 包含以下键的状态更新片段：
                - approved: 是否至少有一个工具被批准。
                - tool_calls: 被批准的工具调用列表。
                - total_tool_calls: 所有原始工具调用列表。
                - approval_status: "all" / "partial" / "none" / "no_tools"。
        """
        writer = get_stream_writer()
        total_tool_calls = state["messages"][-1].tool_calls
        if not total_tool_calls:
            writer(f"[{type(self).__name__}] 未检测到工具调用，approval_status=no_tools\n")
            return {
                "approved": False,
                "tool_calls": [],
                "total_tool_calls": [],
                "approval_status": "no_tools"
            }
        writer(f"[{type(self).__name__}] 待确认工具调用共 {len(total_tool_calls)} 个，等待用户审批...\n")
        approved_tools = []

        for idx, tc in enumerate(total_tool_calls, 1):
            writer(f"[{type(self).__name__}] ({idx}/{len(total_tool_calls)}) 请求确认：{tc['name']}({tc['args']})\n")
            if self.prompt_engine:
                try:
                    content = self.prompt_engine.render("tool/approval.txt", {
                        "tool_name": tc['name'],
                        "tool_args": str(tc['args'])
                    })
                except Exception as e:
                    writer(f"[{type(self).__name__}] 模板渲染失败，使用默认提示词：{e}\n")
                    content = f"请确认是否执行工具：{tc['name']}({tc['args']})"
            else:
                content = f"请确认是否执行工具：{tc['name']}({tc['args']})"
            result = interrupt({
                "type": "tool_confirm",
                "tool": tc,
                "content": content
            })

            if result.get("approved", False):
                writer(f"[{type(self).__name__}] 用户批准执行：{tc['name']}\n")
                approved_tools.append(tc)
            else:
                # 用户拒绝，可以选择跳过或中断整个流程
                writer(f"[{type(self).__name__}] 用户拒绝执行：{tc['name']}\n")

        approval_status = (
            "partial" if 0 < len(approved_tools) < len(total_tool_calls)
            else "all" if len(approved_tools) == len(total_tool_calls)
            else "none"
        )
        writer(f"[{type(self).__name__}] 审批完成：批准 {len(approved_tools)}/{len(total_tool_calls)}，approval_status={approval_status}\n")
        return {
            "approved": len(approved_tools) > 0,
            "tool_calls": approved_tools,  # 只包含批准的工具
            "total_tool_calls": total_tool_calls,  # 所有工具（用于比较）
            "approval_status": approval_status
        }


class LlmNode:
    """
    大模型推理节点。

    调用已绑定工具的 LLM，以流式方式处理用户消息，并通过 stream writer
    将中间内容实时推送出去。最终返回聚合后的完整消息。

    支持多模型动态选择：
    - 接收 llms 多模型字典
    - 根据 state["model_name"] 动态选择使用的模型
    - 若指定模型不存在或未配置，回退到默认模型
    """

    NAME = "llm"

    def __init__(self, prompt_engine=None, llms=None):
        """
        初始化 LlmNode。

        Args:
            prompt_engine: 提示词模板引擎实例。
            llms: 多模型实例字典，键为模型标识，值为已绑定工具的模型实例（可选）。
        """
        self.prompt_engine = prompt_engine
        self.llms = llms or {}

    def _get_llm(self, model_name: str | None):
        """
        根据模型名称获取对应的模型实例。

        Args:
            model_name: 模型标识，为 None 或不存在时返回默认模型。

        Returns:
            ChatOpenAI: 已绑定工具的模型实例。
        """
        if model_name is None:
            return self.llms[self.llms["default_llm"]]
        if model_name and model_name in self.llms:
            return self.llms[model_name]
        raise ValueError(f"无可用模型：{model_name}")

    async def __call__(self, state):
        """
        执行 LLM 流式推理。

        Args:
            state: 当前图状态，需包含 messages 列表和 context（可选）。
                可选包含 model_name 字段用于指定使用的模型。

        Returns:
            dict: 包含 messages 键的状态更新片段，值为聚合后的 AIMessage 列表。
        """
        writer = get_stream_writer()
        msg_count = len(state["messages"])

        model_name = state.get("model_name")
        llm = self._get_llm(model_name)

        writer(f"[{type(self).__name__}] 进入 LLM 节点 {model_name}，当前消息数：{msg_count}，模型：{model_name or 'default'}\n")

        system_messages = []

        if self.prompt_engine:
            try:
                system_prompt = self.prompt_engine.render("system/main.txt", {
                    "agent_name": "IoT Agent",
                })
                system_messages.append(SystemMessage(content=system_prompt))
                writer(f"[{type(self).__name__}] 已加载系统提示词模板：system/main.txt\n")
            except Exception as e:
                writer(f"[{type(self).__name__}] 系统提示词模板加载失败，使用默认：{e}\n")

        context = state.get("context") or ""
        if context:
            system_messages.append(SystemMessage(content=context))

        messages = system_messages + state["messages"]

        accumulated:BaseMessage = None
        async for chunk in llm.astream(messages):
            if accumulated is None:
                accumulated = chunk
            else:
                accumulated += chunk
            # 输出推理内容（Ollama reasoning 模式）
            if hasattr(chunk, 'additional_kwargs') and chunk.additional_kwargs:
                reasoning = chunk.additional_kwargs.get("reasoning_content")
                if reasoning:
                    writer(f"[REASONING]{reasoning}[/REASONING]")
        final_message:AIMessage = message_chunk_to_message(accumulated)
        if final_message.tool_calls:
            tool_names = [tc.get("name", "?") for tc in final_message.tool_calls]
            writer(f"\n\n[{type(self).__name__}] 推理完成，产生 {len(final_message.tool_calls)} 个工具调用：{tool_names}\n\n")
        else:
            writer(f"\n\n[{type(self).__name__}] 推理完成，未触发工具调用。\n")
        if final_message.usage_metadata:
            metadata = final_message.usage_metadata
            writer(f"[{type(self).__name__}] input={metadata.get('input_tokens', 0)}, "
            f"output={metadata.get('output_tokens', 0)}, "
            f"total={metadata.get('total_tokens', 0)}\n\n")
        return {
            "messages": [final_message],
            "usage": final_message.usage_metadata
        }

class RetrieverNode:
    """
    RAG 检索节点。

    负责从向量数据库中检索相关文档，使用提示词模板格式化为上下文文本，
    并存入 state["context"]，供后续 LLM 节点拼接到消息头部使用。
    """

    NAME = "retrieval_node"

    def __init__(self, prompt_engine=None):
        """
        初始化 RetrieverNode。

        Args:
            retriever: LangChain Retriever 实例，用于从向量数据库检索文档。
            prompt_engine: 提示词模板引擎实例。
        """
       # self.retriever = retriever
        self.prompt_engine = prompt_engine

    async def __call__(self, state):
        """
        执行 RAG 检索。

        根据用户最新一条消息从向量数据库中检索相关文档，
        使用提示词模板格式化为上下文文本，存入 state["context"]。

        Args:
            state: 当前图状态，需包含 messages 列表。

        Returns:
            dict: 包含 context 键的状态更新片段，值为格式化后的上下文字符串。
        """
        writer = get_stream_writer()
        message = state["messages"][-1]
        query_preview = (message.content or "")[:80]
        writer(f"[{type(self).__name__}] 开始检索，问题预览：{query_preview}\n")
        # results = self.retriever.invoke(
        #     message.content
        # )
        results = None
        if results:
            context_text = "\n".join(doc.page_content for doc in results)
            writer(f"[{type(self).__name__}] 检索到 {len(results)} 条相关文档\n")

            if self.prompt_engine:
                try:
                    context_text = self.prompt_engine.render("rag/retrieval_results.txt", {
                        "context": context_text
                    })
                    writer(f"[{type(self).__name__}] 已使用提示词模板格式化检索结果\n")
                except Exception as e:
                    writer(f"[{type(self).__name__}] 模板渲染失败，使用默认格式：{e}\n")
                    context_text = f"以下是相关参考资料，请结合这些资料回答用户问题：\n{context_text}"
            else:
                context_text = f"以下是相关参考资料，请结合这些资料回答用户问题：\n{context_text}"

            return {"context": context_text}
        else:
            writer(f"[{type(self).__name__}] 未检索到相关文档\n")
            if self.prompt_engine:
                try:
                    context_text = self.prompt_engine.render("rag/no_results.txt")
                    return {"context": context_text}
                except Exception as e:
                    writer(f"[{type(self).__name__}] 无结果模板渲染失败：{e}\n")
            return {"context": ""}
