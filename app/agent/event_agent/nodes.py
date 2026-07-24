"""
Event Agent 的图节点实现模块。

包含 ConfirmNode（用户确认中断节点）、RetrieverNode（RAG 检索节点）、
ToolExecutorNode（工具执行节点）。

注意：LlmNode 与 ContextCompactNode 已迁移至 llm_graph 子图内部，
本模块仅保留主图所需的节点实现。所有节点均遵循 LangGraph 节点协议：
接收 state 字典，返回更新后的 state 片段。
"""
from typing import (

    Any,

)

from langchain_core.messages import ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.config import get_stream_writer
from langgraph.prebuilt import ToolNode
from langgraph.types import interrupt

from utils.json_util import format_json


class ToolExecutorNode(ToolNode):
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
        super().__init__(tools)
        self.tools = {t.name: t for t in tools}

    async def ainvoke(
            self, state: Any, config: RunnableConfig | None = None, **kwargs: Any
    ) -> Any:
        writer = get_stream_writer()
        tool_calls = state.get("tool_calls", []) or []
        writer(f"**[{type(self).__name__}]** 收到 {len(tool_calls)} 个经批准的工具调用\n")
        for idx, tc in enumerate(tool_calls, 1):
            name = tc.get("name")
            args = tc.get("args", {}) or {}
            writer(f"**[{type(self).__name__}]** ({idx}/{len(tool_calls)}) 正在执行工具：{name}({format_json(args) if args else '无参'})\n")
        try:
            # ============================================================
            # 方案 B（当前启用）：构造 state 副本，仅修改最后一条 AIMessage 的 tool_calls
            #
            # 思路：ToolNode._parse_input 从 state["messages"] 中最后一条 AIMessage
            #       提取 tool_calls。直接传原始 state 会执行 LLM 生成的全部工具，
            #       因此构造一个临时 state 副本，把最后一条 AIMessage 的 tool_calls
            #       替换为审批后的子集，再传给 super().ainvoke()。
            #
            # 优点：
            #   - 完全不修改原始 state，副本仅在本函数调用栈内生存
            #   - 复用 ToolNode 的全部能力（InjectedState/Store 注入、参数校验、
            #     错误处理、Command/Send 控制流、并发执行等）
            # 缺点：
            #   - 需要浅拷贝 messages 列表并复制最后一条消息对象，有少量开销
            # ============================================================
            messages = list(state["messages"])
            last_msg = messages[-1]
            messages[-1] = last_msg.model_copy(update={"tool_calls": tool_calls})
            temp_state = {**state, "messages": messages}
            results = await super().ainvoke(temp_state, config, **kwargs)

            # ==================传递整个state副本==========================================
            # messages = list(state["messages"])
            # messages[-1] = messages[-1].model_copy(update={"tool_calls": approved})
            # temp_state = {**state, "messages": messages}
            # results = await super().ainvoke(temp_state, config, **kwargs)

            writer(f"**[{type(self).__name__}]** 工具执行阶段完成，共产生 {len(results['messages'])} 条结果\n")
            return {"messages": results["messages"]}
        except Exception as e:
            err = f"工具执行失败：{e}"
            writer(f"**[{type(self).__name__}]** {err}\n")
            # 把错误信息作为 ToolMessage 返回，LLM 可据此生成补救回复
            return {"messages": [ToolMessage(content=err,)]}

    async def __call__(self, state):
        return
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
        writer(f"**[{type(self).__name__}]** 收到 {len(tool_calls)} 个经批准的工具调用\n")

        results = []
        for idx, tc in enumerate(tool_calls, 1):
            name = tc.get("name")
            args = tc.get("args", {}) or {}
            tc_id = tc.get("id")
            tool = self.tools.get(name)

            if tool is None:
                msg = f"工具 {name} 不存在，无法执行\n"
                writer(f"**[{type(self).__name__}]** {msg}\n")
                results.append(ToolMessage(content=msg, tool_call_id=tc_id))
                continue

            writer(f"**[{type(self).__name__}]** ({idx}/{len(tool_calls)}) 正在执行工具：{name}({format_json(args) if args else '无参'})\n")
            try:
                result = await tool.ainvoke(args)
                # result 可能是字符串、ToolMessage 或其它带 content 的对象
                if isinstance(result, str):
                    content = result
                elif hasattr(result, "content"):
                    content = result.content
                else:
                    content = str(result)
                results.append(ToolMessage(content=content, tool_call_id=tc_id,tool_name= name))
            except Exception as e:
                err = f"工具 {name} 执行失败：{e}"
                writer(f"**[{type(self).__name__}]** {err}\n")
                # 把错误信息作为 ToolMessage 返回，LLM 可据此生成补救回复
                results.append(ToolMessage(content=err, tool_call_id=tc_id,tool_name= name))

        writer(f"**[{type(self).__name__}]** 工具执行阶段完成，共产生 {len(results)} 条结果\n")
        return {"messages": results}

class ApproveToolNode:
    """
    用户确认节点。

    当 LLM 产生 tool_calls 时，本节点通过 interrupt 暂停图执行，
    等待用户审批。审批结果（approved）将决定后续路由走向。
    """

    NAME = "approve_tool"

    @staticmethod
    def parse_high_policy(desc):
        if "风险: high" in desc:
            return True
        return False
    def __init__(self, prompt_engine=None):
        """
        初始化 ConfirmNode。

        Args:
            prompt_engine: 提示词模板引擎实例。
        """
        self.prompt_engine = prompt_engine

    async def __call__(self, state):
        """
        执行用户确认逻辑（批量审批版）。

        收集 LLM 产生的所有 tool_calls，通过单次 interrupt 一次性提交给用户审批。
        用户返回每个工具的批准/拒绝状态后，据此筛选出被批准的工具。

        相比逐个 interrupt 的方案：
        - 节点只执行一次，避免 resume 时从头重执行导致的 writer 重复输出；
        - interrupt 只调用一次，不随工具数量增加而线性增长资源消耗。

        Args:
            state: 当前图状态，需包含 messages（最后一条为 AIMessage 且含 tool_calls）。

        Returns:
            dict: 包含以下键的状态更新片段：
                - approved: 是否至少有一个工具被批准。
                - tool_calls: 被批准的工具调用列表。
                - total_tool_calls: 所有原始工具调用列表。
                - approval_status: "all" / "partial" / "none" / "no_tools"。
        """
        #注意！！！中断恢复后会从这里开始执行
        writer = get_stream_writer()
        total_tool_calls = state["messages"][-1].tool_calls
        writer(f"**[{type(self).__name__}]** 待确认工具调用共 {len(total_tool_calls)} 个，等待用户审批...\n")

        # 构造待审批工具清单（附带展示用参数文本）
        pending = []
        for idx, tc in enumerate(total_tool_calls, 1):
            # 高风险需要用户审批 TODO 不知道怎么拿工具风险信息
            if not self.parse_high_policy(tc["name"]):
                continue
            pending.append({
                "index": idx,
                "name": tc["name"],
                "args": tc.get("args", {}) or {},
                "id": tc.get("id"),
                "tool": tc,
            })

        if not pending:
            # 全部无需审批，直接放行
            writer(f"**[{type(self).__name__}]** 无需审批的工具，全部放行\n")
            approved_tools = list(total_tool_calls)
        else:
            # 单次 interrupt 提交全部待审批工具
            result = interrupt({
                "type": "tool_confirm_batch",
                "tools": pending,
            })
            # result 预期格式：{"approved_indices": [1, 2, ...]}
            approved_set = set(result.get("approved_indices", []))
            approved_tools = []
            rejected_names = []
            approved_names = []
            for item in pending:
                if item["index"] in approved_set:
                    approved_names.append(item["name"])
                    approved_tools.append(item["tool"])
                else:
                    rejected_names.append(item["name"])
            # 一次性汇总输出，避免重放时逐条刷屏
            if approved_names:
                writer(f"**[{type(self).__name__}]** 用户批准执行：{', '.join(approved_names)}\n")
            if rejected_names:
                writer(f"**[{type(self).__name__}]** 用户拒绝执行：{', '.join(rejected_names)}\n")

        approval_status = (
            "partial" if 0 < len(approved_tools) < len(total_tool_calls)
            else "all" if len(approved_tools) == len(total_tool_calls)
            else "none"
        )
        writer(f"**[{type(self).__name__}]** 审批完成：批准 {len(approved_tools)}/{len(total_tool_calls)}，approval_status={approval_status}\n")
        return {
            "approved": len(approved_tools) > 0,
            "tool_calls": approved_tools,  # 只包含批准的工具
            "total_tool_calls": total_tool_calls,  # 所有工具（用于比较）
            "approval_status": approval_status
        }


class RetrieverNode:
    """
    RAG 检索节点。

    负责从向量数据库中检索相关文档，使用提示词模板格式化为上下文文本，
    并存入 state["context"]，供后续 LLM 节点拼接到消息头部使用。
    """

    NAME = "retrieval_node"

    def __init__(self, retriever,prompt_engine=None):
        """
        初始化 RetrieverNode。

        Args:
            retriever: LangChain Retriever 实例，用于从向量数据库检索文档。
            prompt_engine: 提示词模板引擎实例。
        """
        self.retriever = retriever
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
        writer(f"**[{type(self).__name__}]** 开始检索，问题预览：{query_preview}\n")
        results = await self.retriever.ainvoke(
            message.content
        )
        if results:
            context_text = "\n".join(doc.page_content for doc in results)
            writer(f"**[{type(self).__name__}]** 检索到 {len(results)} 条相关文档\n")

            if self.prompt_engine:
                try:
                    context_text = self.prompt_engine.render("rag/retrieval_results.txt", {
                        "context": context_text
                    })
                    writer(f"**[{type(self).__name__}]** 已使用提示词模板格式化检索结果\n")
                except Exception as e:
                    writer(f"**[{type(self).__name__}]** 模板渲染失败，使用默认格式：{e}\n")
                    context_text = f"以下是相关参考资料，请结合这些资料回答用户问题：\n{context_text}"
            else:
                context_text = f"以下是相关参考资料，请结合这些资料回答用户问题：\n{context_text}"

            return {"context": context_text}
        else:
            writer(f"**[{type(self).__name__}]** 未检索到相关文档\n")
            if self.prompt_engine:
                try:
                    context_text = self.prompt_engine.render("rag/no_results.txt")
                    return {"context": context_text}
                except Exception as e:
                    writer(f"**[{type(self).__name__}]** 无结果模板渲染失败：{e}\n")
            return {"context": ""}


