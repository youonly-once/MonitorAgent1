"""
Event Agent 的图节点实现模块。

包含 LlmNode（大模型推理节点）和 ConfirmNode（用户确认中断节点）。
所有节点均遵循 LangGraph 节点协议：接收 state 字典，返回更新后的 state 片段。
"""
from langchain_milvus import Milvus
from langchain_community.embeddings import DashScopeEmbeddings
from langchain_core.messages import HumanMessage, message_chunk_to_message, AIMessage, ToolMessage, SystemMessage
from langgraph.config import get_stream_writer
from langgraph.types import interrupt


class ToolExecutorNode:
    """
    工具执行节点。

    替代 LangGraph 预构建的 ToolNode，增加对工具执行过程的实时推送：
    - 执行前提示正在调用哪个工具；
    - 执行失败时通过 stream writer 把错误信息推送给客户端，避免“服务端报错但客户端无输出”；
    - 同时将错误信息包装成 ToolMessage 返回给 LLM，保持图流程不中断。
    """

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

        从最后一条 AIMessage 的 tool_calls 中读取待执行的工具调用，
        逐个执行；捕获异常并通过 stream writer 推送错误信息。

        Args:
            state: 当前图状态，需包含 messages 列表，最后一条为含 tool_calls 的 AIMessage。

        Returns:
            dict: 包含 messages 键的状态更新片段，值为工具执行结果 ToolMessage 列表。
        """
        writer = get_stream_writer()
        last_message = state["messages"][-1]
        tool_calls = last_message.tool_calls or []
        writer(f"[ToolExecutorNode] 收到 {len(tool_calls)} 个工具调用\n")

        results = []
        for idx, tc in enumerate(tool_calls, 1):
            name = tc.get("name")
            args = tc.get("args", {}) or {}
            tc_id = tc.get("id")
            tool = self.tools.get(name)

            if tool is None:
                msg = f"工具 {name} 不存在，无法执行"
                writer(f"[ToolExecutorNode] {msg}\n")
                results.append(ToolMessage(content=msg, tool_call_id=tc_id))
                continue

            writer(f"[ToolExecutorNode] ({idx}/{len(tool_calls)}) 正在执行工具：{name}({args})\n")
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
                writer(f"[ToolExecutorNode] 工具 {name} 执行成功，结果预览：{preview}\n")
                results.append(ToolMessage(content=content, tool_call_id=tc_id))
            except Exception as e:
                err = f"工具 {name} 执行失败：{e}"
                writer(f"[ToolExecutorNode] {err}\n")
                # 把错误信息作为 ToolMessage 返回，LLM 可据此生成补救回复
                results.append(ToolMessage(content=err, tool_call_id=tc_id))

        writer(f"[ToolExecutorNode] 工具执行阶段完成，共产生 {len(results)} 条结果\n")
        return {"messages": results}

class ConfirmNode:
    """
    用户确认节点。

    当 LLM 产生 tool_calls 时，本节点通过 interrupt 暂停图执行，
    等待用户审批。审批结果（approved）将决定后续路由走向。
    """

    def __init__(self, llm_with_tools):
        """
        初始化 ConfirmNode。

        Args:
            llm_with_tools: 已绑定工具的 LLM 实例（当前节点未直接使用，保持接口一致性）。
        """
        pass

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
            writer("[ConfirmNode] 未检测到工具调用，approval_status=no_tools\n")
            return {
                "approved": False,
                "tool_calls": [],
                "total_tool_calls": [],
                "approval_status": "no_tools"
            }
        writer(f"[ConfirmNode] 待确认工具调用共 {len(total_tool_calls)} 个，等待用户审批...\n")
        approved_tools = []

        for idx, tc in enumerate(total_tool_calls, 1):
            writer(f"[ConfirmNode] ({idx}/{len(total_tool_calls)}) 请求确认：{tc['name']}({tc['args']})\n")
            result = interrupt({
                "type": "tool_confirm",
                "tool": tc,
                "content": f"请确认是否执行工具：{tc['name']}({tc['args']})"
            })

            if result.get("approved", False):
                writer(f"[ConfirmNode] 用户批准执行：{tc['name']}\n")
                approved_tools.append(tc)
            else:
                # 用户拒绝，可以选择跳过或中断整个流程
                writer(f"[ConfirmNode] 用户拒绝执行：{tc['name']}\n")

        approval_status = (
            "partial" if 0 < len(approved_tools) < len(total_tool_calls)
            else "all" if len(approved_tools) == len(total_tool_calls)
            else "none"
        )
        writer(f"[ConfirmNode] 审批完成：批准 {len(approved_tools)}/{len(total_tool_calls)}，approval_status={approval_status}\n")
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
    """

    def __init__(self, llm_with_tools):
        """
        初始化 LlmNode。

        Args:
            llm_with_tools: 已绑定 MCP 工具的 LLM 实例，支持 astream 流式输出。
        """
        self.llm_with_tools = llm_with_tools

    async def __call__(self, state):
        """
        执行 LLM 流式推理。

        Args:
            state: 当前图状态，需包含 messages 列表。

        Returns:
            dict: 包含 messages 键的状态更新片段，值为聚合后的 AIMessage 列表。
        """
        writer = get_stream_writer()
        msg_count = len(state["messages"])
        writer(f"[LlmNode] 进入 LLM 节点，当前消息数：{msg_count}\n")

        accumulated = None
        async for chunk in self.llm_with_tools.astream(state["messages"]):
            if accumulated is None:
                accumulated = chunk
            else:
                accumulated += chunk
            # LLM token 流式由 stream_mode="messages" 捕获，无需 writer 推送

        final_message = message_chunk_to_message(accumulated)
        # 输出本次推理的概要信息
        if final_message.tool_calls:
            tool_names = [tc.get("name", "?") for tc in final_message.tool_calls]
            writer(f"[LlmNode] 推理完成，产生 {len(final_message.tool_calls)} 个工具调用：{tool_names}\n")
        else:
            content_preview = (final_message.content or "")[:100]
            writer(f"[LlmNode] 推理完成，未触发工具调用，回复预览：{content_preview}\n")
        return {
            "messages": [final_message]
        }

class RetrieverNode:
    """
    RAG 检索节点。

    负责从向量数据库中检索相关文档，并将检索结果与用户问题组合为上下文，
    传递给后续的 LLM 节点进行回答。
    """

    def __init__(self, retriever):
        """
        初始化 RetrieverNode。

        Args:
            retriever: LangChain Retriever 实例，用于从向量数据库检索文档。
        """
        self.retriever = retriever

    async def __call__(self, state):
        """
        执行 RAG 检索。

        根据用户问题从向量数据库中检索相关文档，将检索到的资料以 SystemMessage
        形式注入消息列表，作为系统级上下文供后续 LLM 节点参考。
        原始用户问题（HumanMessage）保持不变，避免重复。

        Args:
            state: 当前图状态，需包含 messages 列表。

        Returns:
            dict: 包含 messages 键的状态更新片段，值为装载资料的 SystemMessage。
        """
        writer = get_stream_writer()
        message = state["messages"][-1]
        query_preview = (message.content or "")[:80]
        writer(f"[RetrieverNode] 开始检索，query 预览：{query_preview}\n")
        results = self.retriever.invoke(
            message.content
        )
        if results:
            context = "\n".join(
                doc.page_content
                for doc in results
            )
            system_content = f"以下是相关参考资料，请结合这些资料回答用户问题：\n{context}"
            writer(f"[RetrieverNode] 检索到 {len(results)} 条相关文档，上下文长度 {len(context)} 字符\n")
            return {
                "messages": [AIMessage(content=system_content)]
            }

        else:
            writer("[RetrieverNode] 未检索到相关文档，将提示 LLM 使用自身知识\n")
            return {}
