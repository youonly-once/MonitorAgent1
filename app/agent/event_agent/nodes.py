"""
Event Agent 的图节点实现模块。

包含 ConfirmNode（用户确认中断节点）、RetrieverNode（RAG 检索节点）、
ToolExecutorNode（工具执行节点）。

注意：LlmNode 与 ContextCompactNode 已迁移至 llm_graph 子图内部，
本模块仅保留主图所需的节点实现。所有节点均遵循 LangGraph 节点协议：
接收 state 字典，返回更新后的 state 片段。
"""
import asyncio
import logging
from typing import Any

from langchain_core.messages import HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.config import get_stream_writer
from langgraph.prebuilt import ToolNode
from langgraph.types import interrupt

from app.utils.json_util import format_json

logger = logging.getLogger(__name__)


def _build_rejected_tool_messages(total_tool_calls, approved_tool_calls):
    """
    为被用户拒绝的工具调用构造对应的 ToolMessage。

    保证 AIMessage.tool_calls 与 ToolMessage 一一对应（按 tool_call_id 配对），
    避免缺少工具响应导致模型 API 报错（如 OpenAI 的 'messages[].tool_calls ...
    expected to have tool responses' 错误）。

    Args:
        total_tool_calls: LLM 原始生成的全部工具调用列表。
        approved_tool_calls: 经用户批准的工具调用列表。

    Returns:
        list[ToolMessage]: 被拒绝工具调用对应的 ToolMessage 列表，content 描述拒绝原因。
    """
    approved_ids = {tc.get("id") for tc in approved_tool_calls if tc.get("id")}
    return [
        ToolMessage(
            content="用户已拒绝执行此工具调用，请改用文字回答或采用其它方式。",
            tool_call_id=tc["id"],
            name=tc.get("name", "unknown"),
        )
        for tc in total_tool_calls
        if tc.get("id") and tc.get("id") not in approved_ids
    ]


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

    async def streaming_tool_node(self,tool_calls: list):
        """自定义支持流式产出工具结果的节点"""
        writer = get_stream_writer()
        writer(f"**[{type(self).__name__}]** 收到 {len(tool_calls)} 个经批准的工具调用\n")

        # 构造所有工具的异步执行任务
        tasks = [
            self.execute_single_tool(idx,tc,len(tool_calls))
            for idx, tc in enumerate(tool_calls, 1)
        ]

        # 使用 as_completed，哪个工具先跑完就先 yield 哪个的结果
        for coro in asyncio.as_completed(tasks):
            result = await coro
            # 实时流式产出单个工具的执行结果
            yield result

    async def execute_single_tool(self,idx,tool_call: dict,total_count) -> ToolMessage:
        """执行单个工具调用的标准辅助函数"""
        writer = get_stream_writer()
        name = tool_call.get("name")
        args = tool_call.get("args", {}) or {}
        tool = self.tools.get(name)
        logger.info("工具执行: idx=%d/%d, name=%s, arg_keys=%s",
                     idx, total_count, name, list(args.keys()) if args else [])
        writer(
            f"**[{type(self).__name__}]** ({idx}/{total_count}) "
            f"正在执行工具({name})，参数：{format_json(args) if args else '无参'}\n")

        try:
            # 异步调用具体的工具
            observation = await tool.ainvoke(args)
            logger.info("工具执行完成: name=%s, result_len=%d", name, len(str(observation)))
            return ToolMessage(
                content=str(observation),
                tool_call_id=tool_call["id"],
                name=name,
                args=args,
            )
        except Exception as e:
            logger.exception("工具执行异常: name=%s, error=%s", name, str(e))
            # 工具执行异常：打 is_error 标记，便于下游或调试识别失败结果
            return ToolMessage(
                content=f"执行失败：{e}",
                tool_call_id=tool_call["id"],
                name=name,
                args=args,
                additional_kwargs={"is_error": True},
            )

    async def ainvoke(
            self, state: Any, config: RunnableConfig | None = None, **kwargs: Any
    ) -> Any:
        """
        执行被批准的工具调用，并为被拒绝的工具补充 ToolMessage。

        统一处理 all/partial/none 三种审批结果：
        - 先为被拒绝的工具调用补充 ToolMessage（保持 tool_call↔tool_message 配对完整）；
        - 执行被批准的工具（none 时为空，跳过执行）；
        - 全部拒绝（none）时追加 HumanMessage 提示模型改用文字回答。

        注意：原 router 函数中对 state["messages"] 的 in-place 修改在跨子图边界时
        会丢失（子图从 checkpoint 重新读取 state），因此所有 messages 修改必须在此
        节点返回值中完成，通过 add_messages 归约器正确写回 checkpoint。

        Args:
            state: 当前图状态，需包含 tool_calls（批准的）、total_tool_calls（全部）、
                approval_status 等字段。

        Returns:
            dict: {"messages": [ToolMessage, ...]}，包含执行结果和拒绝补充消息。
        """
        writer = get_stream_writer()
        tool_calls = state.get("tool_calls", []) or []
        total_tool_calls = state.get("total_tool_calls", []) or []
        approval_status = state.get("approval_status", "all")
        results = []

        logger.info("工具执行节点启动: approved=%d, total=%d, status=%s",
                     len(tool_calls), len(total_tool_calls), approval_status)

        # 1. 为被拒绝的工具调用补充 ToolMessage（原在 router 中通过 state.extend 修改，
        #    虽然主图内 in-place 修改能生效，但统一移到节点返回值更稳健）
        rejected_msgs = _build_rejected_tool_messages(total_tool_calls, tool_calls)
        if rejected_msgs:
            results.extend(rejected_msgs)
            writer(
                f"**[{type(self).__name__}]** 已为 {len(rejected_msgs)} 个被拒绝的工具补充 ToolMessage\n"
            )

        # 2. 执行被批准的工具
        if tool_calls:
            try:
                async for chunk in self.streaming_tool_node(tool_calls):
                    results.append(chunk)
                    writer(f"**[{type(self).__name__}]** 工具执行完成({chunk.name})，结果： {format_json(chunk.content)}\n")
                logger.info("工具执行完成: count=%d, tools=%s",
                            len(results),
                            [r.name for r in results if hasattr(r, 'name')])
            except Exception as e:
                err = f"工具执行失败：{e}"
                writer(f"**[{type(self).__name__}]** {err}\n")
                logger.exception("工具执行异常: error=%s", str(e))
                completed_ids = {r.tool_call_id for r in results if hasattr(r, "tool_call_id")}
                for tc in tool_calls:
                    tc_id = tc.get("id")
                    if tc_id and tc_id not in completed_ids:
                        results.append(ToolMessage(
                            content=err,
                            tool_call_id=tc_id,
                            name=tc.get("name", "unknown"),
                            additional_kwargs={"is_error": True},
                        ))

        # 3. 全部拒绝时追加 HumanMessage 提示模型改用文字回答
        if approval_status == "none":
            results.append(HumanMessage(
                content="用户拒绝了所有工具调用，请用文字回答用户的问题。如无其它工具可用，请给出解决思路。"
            ))
            writer("**[{type(self).__name__}]** 全部拒绝，已追加拒绝提示 HumanMessage\n")

        writer(f"**[{type(self).__name__}]** 工具执行阶段完成，共产生 {len(results)} 条结果\n")
        return {"messages": results}

    async def __call__(self, state):
        return

class ApproveToolNode:
    """
    用户确认节点。

    当 LLM 产生 tool_calls 时，本节点通过 interrupt 暂停图执行，
    等待用户审批。审批结果（approved）将决定后续路由走向。
    """

    NAME = "approve_tool"

    @staticmethod
    def parse_high_policy(tool_name):
        """
        检查工具是否需要用户审批。

        当前实现：所有工具都需要用户审批（返回 True）。
        后续可扩展为根据工具元数据（如 risk_level）判断风险等级，
        低风险工具可自动放行，高风险工具需用户确认。

        Args:
            tool_name: 工具名称。

        Returns:
            bool: True 表示需要审批，False 表示可直接放行。
        """
        # 所有工具统一走用户审批流程
        # 后续可根据工具元数据中的 risk_level 字段实现差异化审批
        return tool_name.lower().endswith("risk") or tool_name.endswith("(高风险)")
    def __init__(self, prompt_engine=None, tools=None):
        """
        初始化 ConfirmNode。

        Args:
            prompt_engine: 提示词模板引擎实例。
            tools: 工具对象列表，用于获取工具描述信息。
        """
        self.prompt_engine = prompt_engine
        self._tool_map = {t.name: t for t in tools} if tools else {}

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
        logger.info("审批节点启动: 待审批工具=%d", len(total_tool_calls))
        writer(f"**[{type(self).__name__}]** 待确认工具调用共 {len(total_tool_calls)} 个，等待用户审批...\n")

        # 构造待审批工具清单（附带展示用参数文本）
        pending = []
        for idx, tc in enumerate(total_tool_calls, 1):
            # 高风险需要用户审批 TODO 不知道怎么拿工具风险信息
            if not self.parse_high_policy(tc["name"]):
                continue
            tool_obj = self._tool_map.get(tc["name"])
            pending.append({
                "index": idx,
                "name": tc["name"],
                "description": getattr(tool_obj, "description", "") or "",
                "args": tc.get("args", {}) or {},
                "id": tc.get("id"),
                "tool": tc,
            })

        if not pending:
            # 全部无需审批，直接放行
            logger.info("所有工具无需审批，直接放行")
            writer(f"**[{type(self).__name__}]** 无需审批的工具，全部放行\n")
            approved_tools = list(total_tool_calls)
        else:
            # 单次 interrupt 提交全部待审批工具
            logger.info("等待用户审批: pending_tools=%d", len(pending))
            result = interrupt({
                "type": "tool_confirm_batch",
                "tools": pending,
            })
            logger.info("用户审批返回: approved_indices=%s", result.get("approved_indices", []))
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
        logger.info("审批完成: approved=%d, total=%d, status=%s",
                     len(approved_tools), len(total_tool_calls), approval_status)
        writer(f"**[{type(self).__name__}]** 审批完成：批准 {len(approved_tools)}/{len(total_tool_calls)}，approval_status={approval_status}\n")
        return {
            "approved": len(approved_tools) > 0,
            "tool_calls": approved_tools,  # 只包含批准的工具
            "total_tool_calls": total_tool_calls,  # 所有工具（用于比较）
            "approval_status": approval_status
        }


class RetrieverNode:
    """
    RAG 检索节点（备选路径）。

    负责从向量数据库中检索相关文档，使用提示词模板格式化为上下文文本，
    并存入 state["context"]，供后续 LLM 节点拼接到消息头部使用。

    支持可选的重排序（Rerank）服务：当 rerank_service 参数不为 None 时，
    采用 "检索 + 重排序" 两阶段流程提升检索精度。

    注意：当前默认使用工具模式（通过 create_rag_tool 创建 RAG 工具），
    本节点作为备选路径保留，可通过 use_rag_node=True 启用。
    """

    NAME = "retrieval_node"

    def __init__(self, retriever, prompt_engine=None, rerank_service=None):
        """
        初始化 RetrieverNode。

        Args:
            retriever: LangChain Retriever 实例，用于从向量数据库检索文档。
            prompt_engine: 提示词模板引擎实例。
            rerank_service: 重排序服务实例（可选），用于对检索结果进行二次排序。
        """
        self.retriever = retriever
        self.prompt_engine = prompt_engine
        self.rerank_service = rerank_service

    async def __call__(self, state):
        """
        执行 RAG 检索（可选重排序）。

        根据用户最新一条消息从向量数据库中检索相关文档，
        当 rerank_service 启用时，先获取更多候选文档再进行重排序。
        使用提示词模板格式化为上下文文本，存入 state["context"]。

        Args:
            state: 当前图状态，需包含 messages 列表。

        Returns:
            dict: 包含 context 和 messages 键的状态更新片段。
                - context: 格式化后的上下文字符串。
                - messages: 新增的 ToolMessage 列表（如有工具调用）。
        """
        writer = get_stream_writer()
        message = state["messages"][-1]
        content = message.content

        writer(f"**[{type(self).__name__}]** 开始检索\n")
        logger.info("RAG 检索开始: query_len=%d", len(content))

        # 启用重排序时获取更多候选文档
        if self.rerank_service:
            fetch_k = 20  # 重排序候选数量
            retriever_with_rerank = self.retriever
            if hasattr(self.retriever, 'search_kwargs'):
                self.retriever.search_kwargs["k"] = fetch_k
            results = await retriever_with_rerank.ainvoke(content)
            # 还原原始 k 值
            if hasattr(self.retriever, 'search_kwargs'):
                self.retriever.search_kwargs["k"] = 5
        else:
            results = await self.retriever.ainvoke(content)

        # 应用重排序
        if results and self.rerank_service:
            writer(f"**[{type(self).__name__}]** 初始检索 {len(results)} 条，应用重排序...\n")
            results = await self.rerank_service.arerank_documents(
                query=content,
                documents=results,
                top_n=5,
            )
            writer(f"**[{type(self).__name__}]** 重排序后保留 {len(results)} 条\n")

        if results:
            logger.info("RAG 检索完成: results=%d", len(results))
            context_text = "\n".join(doc.page_content for doc in results)
            writer(
                f"**[{type(self).__name__}]** 检索到 {len(results)} 条相关文档\n"
            )

            if self.prompt_engine:
                try:
                    context_text = self.prompt_engine.render(
                        "rag/retrieval_results.txt",
                        {"context": context_text},
                    )
                    writer(
                        f"**[{type(self).__name__}]** "
                        f"已使用提示词模板格式化检索结果\n"
                    )
                except Exception as e:
                    writer(
                        f"**[{type(self).__name__}]** "
                        f"模板渲染失败，使用默认格式：{e}\n"
                    )
                    context_text = (
                        "以下是相关参考资料，请结合这些资料回答用户问题：\n"
                        f"{context_text}"
                    )
            else:
                context_text = (
                    "以下是相关参考资料，请结合这些资料回答用户问题：\n"
                    f"{context_text}"
                )

            result = {"context": context_text}
            return result
        else:
            writer(f"**[{type(self).__name__}]** 未检索到相关文档\n")
            logger.info("RAG 检索完成: 无结果")
            if self.prompt_engine:
                try:
                    context_text = self.prompt_engine.render("rag/no_results.txt")
                    result = {"context": context_text}
                    return result
                except Exception as e:
                    writer(
                        f"**[{type(self).__name__}]** "
                        f"无结果模板渲染失败：{e}\n"
                    )
            result = {"context": ""}
            return result


