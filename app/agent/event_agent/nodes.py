"""
Event Agent 的图节点实现模块。

包含 GroupSelectNode（工具分组选择节点）、ApproveToolNode（用户确认中断节点）、
RetrieverNode（RAG 检索节点）、ToolExecutorNode（工具执行节点）。

注意：LlmNode 与 ContextCompactNode 已迁移至 llm_graph 子图内部，
本模块仅保留主图所需的节点实现。所有节点均遵循 LangGraph 节点协议：
接收 state 字典，返回更新后的 state 片段。
"""
import asyncio
import logging
import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.config import get_stream_writer
from langgraph.prebuilt import ToolNode
from langgraph.types import interrupt

from app.utils.json_util import format_json
from app.utils.tool_group_manager import ToolGroupManager

_logger = logging.getLogger(__name__)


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


# 匹配 search_available_tools 返回格式: "- 工具名（分组：xxx）：描述"
_SEARCH_RESULT_PATTERN = re.compile(r"- (.+?) （分组：.+?）：")


def _extract_searched_tool_names(tool_messages: list) -> list[str]:
    """
    从 ToolExecutorNode 本轮产出的 ToolMessage 中提取 search_available_tools
    返回的工具名。

    匹配 search_tools.py 中格式化的 "- 工具名（分组：...）：描述" 文本。
    跳过执行失败（is_error=True）的结果。

    Args:
        tool_messages: 本轮工具执行产出的 ToolMessage 列表。

    Returns:
        list[str]: 提取到的工具名列表（去重，保持出现顺序）。
    """
    searched: list[str] = []
    seen: set[str] = set()
    for msg in tool_messages:
        if not isinstance(msg, ToolMessage):
            continue
        if getattr(msg, "name", "") != "search_available_tools":
            continue
        if getattr(msg, "additional_kwargs", {}).get("is_error", False):
            continue
        content = msg.content if isinstance(msg.content, str) else str(msg.content)
        for match in _SEARCH_RESULT_PATTERN.findall(content):
            name = match.strip()
            if name and name not in seen:
                seen.add(name)
                searched.append(name)
    return searched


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
        self.tools = self.tools_by_name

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
        _logger.info("工具执行：idx=%d/%d, name=%s, arg_keys=%s",
                     idx, total_count, name, list(args.keys()) if args else [])
        writer(
            f"**[{type(self).__name__}]** ({idx}/{total_count}) "
            f"正在执行工具（{name}），参数：{format_json(args) if args else '无参'}\n")

        # 防御性检查：工具不存在或无效时返回明确错误，避免 None.ainvoke 导致崩溃
        if tool is None:
            err_msg = f"工具 '{name}' 不存在于执行节点的工具列表中，无法执行。"
            _logger.error("工具不存在：name=%s, available_tools=%s", name, list(self.tools.keys()))
            writer(f"**[{type(self).__name__}]** {err_msg}\n")
            return ToolMessage(
                content=f"执行失败：{err_msg}",
                tool_call_id=tool_call.get("id", "unknown"),
                name=name or "unknown",
                args=args,
                additional_kwargs={"is_error": True},
            )

        if not hasattr(tool, "ainvoke") or not callable(tool.ainvoke):
            err_msg = f"工具 '{name}' 不支持异步调用（缺少 ainvoke 方法），无法执行。"
            _logger.error("工具无 ainvoke：name=%s, type=%s", name, type(tool).__name__)
            writer(f"**[{type(self).__name__}]** {err_msg}\n")
            return ToolMessage(
                content=f"执行失败：{err_msg}",
                tool_call_id=tool_call.get("id", "unknown"),
                name=name or "unknown",
                args=args,
                additional_kwargs={"is_error": True},
            )

        try:
            # 异步调用具体的工具
            observation = await tool.ainvoke(args)
            _logger.info("工具执行完成：name=%s, result_len=%d", name, len(str(observation)))
            return ToolMessage(
                content=str(observation),
                tool_call_id=tool_call["id"],
                name=name,
                args=args,
            )
        except Exception as e:
            _logger.exception("工具执行异常：name=%s, error=%s", name, str(e))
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
            dict: 包含 messages（ToolMessage 列表）以及可选的 extra_tool_names
                （当本轮执行了 search_available_tools 时，解析其返回结果提取工具名，
                 合并已有 extra_tool_names 写回 state，供 LlmNode 动态 bind）。
        """
        writer = get_stream_writer()
        tool_calls = state.get("tool_calls", []) or []
        total_tool_calls = state.get("total_tool_calls", []) or []
        approval_status = state.get("approval_status", "all")
        results = []

        _logger.info("工具执行节点启动：approved=%d, total=%d, status=%s",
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
                    writer(f"**[{type(self).__name__}]** 工具执行完成（{chunk.name}），结果： {format_json(chunk.content)}\n")
                _logger.info("工具执行完成：count=%d, tools=%s",
                            len(results),
                            [r.name for r in results if hasattr(r, 'name')])
            except Exception as e:
                err = f"工具执行失败：{e}"
                writer(f"**[{type(self).__name__}]** {err}\n")
                _logger.exception("工具执行异常：error=%s", str(e))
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

        # 4. 解析 search_available_tools 返回结果，提取工具名写入 state["extra_tool_names"]
        #    LlmNode 下一轮推理会读取此字段，将这些跨组工具动态加入 bind_tools 列表。
        update = {"messages": results}
        new_extra_names = _extract_searched_tool_names(results)
        if new_extra_names:
            existing = list(state.get("extra_tool_names", []) or [])
            seen = set(existing)
            for name in new_extra_names:
                if name not in seen:
                    existing.append(name)
                    seen.add(name)
            update["extra_tool_names"] = existing
            _logger.info("动态工具已写入 state: new=%s, total=%d", new_extra_names, len(existing))
            writer(
                f"**[{type(self).__name__}]** 搜索到 {len(new_extra_names)} 个跨组工具，"
                f"已写入 extra_tool_names：{new_extra_names}\n"
            )

        return update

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
        _logger.info("审批节点启动：待审批工具=%d", len(total_tool_calls))
        writer(f"**[{type(self).__name__}]** 待确认工具调用共 {len(total_tool_calls)} 个，等待用户审批……\n")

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
            _logger.info("所有工具无需审批，直接放行")
            writer(f"**[{type(self).__name__}]** 无需审批的工具，全部放行\n")
            approved_tools = list(total_tool_calls)
        else:
            # 单次 interrupt 提交全部待审批工具
            _logger.info("等待用户审批：pending_tools=%d", len(pending))
            result = interrupt({
                "type": "tool_confirm_batch",
                "tools": pending,
            })
            _logger.info("用户审批返回：approved_indices=%s", result.get("approved_indices", []))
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
        _logger.info("审批完成：approved=%d, total=%d, status=%s",
                     len(approved_tools), len(total_tool_calls), approval_status)
        writer(f"**[{type(self).__name__}]** 审批完成：批准 {len(approved_tools)}/{len(total_tool_calls)}\n")
        return {
            "approved": len(approved_tools) > 0,
            "tool_calls": approved_tools,  # 只包含批准的工具
            "total_tool_calls": total_tool_calls,  # 所有工具（用于比较）
            "approval_status": approval_status
        }


class GroupSelectNode:
    """
    工具分组选择节点。

    在 LLM 推理之前执行，根据用户意图选择合适的工具分组。
    首次对话时通过 LLM 意图分析选择分组，后续对话保留当前分组。

    模型选择与 LlmNode 一致：从 state["model_name"] 读取，从 llms 字典解析。

    Attributes:
        group_manager: 工具分组管理器实例。
        llms: 多模型实例字典，键为模型标识，值为模型实例。
        prompt_engine: 提示词模板引擎实例。
        settings: 全局配置对象。
    """

    NAME = "group_select"

    def __init__(self, group_manager: ToolGroupManager, llms=None, prompt_engine=None, settings=None):
        """
        初始化 GroupSelectNode。

        Args:
            group_manager: 工具分组管理器实例。
            llms: 多模型实例字典（可选），用于意图分析。
                不提供时降级为关键词匹配。
            prompt_engine: 提示词模板引擎实例，用于渲染分组选择提示词。
            settings: 全局配置对象。
        """
        self.group_manager = group_manager
        self.llms = llms or {}
        self.prompt_engine = prompt_engine
        self.settings = settings
        # 构建分组摘要缓存
        self._group_summary = group_manager.generate_group_summary() if group_manager else ""

    def _get_llm(self, state):
        """
        从 state["model_name"] 解析模型实例。

        与 LlmNode 保持一致的选择逻辑：
        - model_name 为空时使用 default_llm
        - model_name 存在时使用对应模型
        - 无可用模型时返回 None（降级为关键词匹配）

        Args:
            state: 当前图状态。

        Returns:
            BaseChatModel | None: 模型实例，无可用时返回 None。
        """
        if not self.llms:
            return None
        model_name = state.get("model_name")
        if model_name and model_name in self.llms:
            return self.llms[model_name]
        # 回退到默认模型
        default_name = self.llms.get("default_llm")
        if default_name:
            return self.llms.get(default_name)
        return None

    async def __call__(self, state) -> dict:
        """
        执行分组选择。

        策略：
        1. 未启用分组路由（group_manager 为 None）：直接跳过，返回空
        2. 始终对用户最新消息进行意图识别，将新识别的分组与已有分组合并去重
        3. 已有分组不会丢失，每次消息都会累积新匹配的分组

        Args:
            state: 当前图状态。

        Returns:
            dict: 包含 selected_groups 和 group_selection_phase 的状态更新。
                未启用分组路由时返回空 dict（不修改 state）。
        """
        # 未启用分组路由：直接跳过
        if self.group_manager is None:
            return {}
        if not state.get("use_tool", True):
            return {}

        writer = get_stream_writer()
        existing_groups = state.get("selected_groups", []) or []

        writer(f"**[{type(self).__name__}]** 分析用户意图……\n")
        _logger.info("分组选择：分析用户意图，已有分组=%s", existing_groups or "无")

        # 获取用户最新消息
        messages = state.get("messages", [])
        user_query = ""
        if messages:
            last_msg = messages[-1]
            user_query = getattr(last_msg, "content", "") or ""

        # 选择分组（从 state 解析模型，与 LlmNode 一致）
        new_groups = await self._select_groups(user_query, state)

        if not new_groups:
            new_groups = []
            _logger.info("分组选择：当前消息未匹配到新分组")

        # 合并去重：已有分组 + 新识别分组
        seen = set(existing_groups)
        merged_groups = list(existing_groups)
        for g in new_groups:
            if g not in seen:
                merged_groups.append(g)
                seen.add(g)

        if not merged_groups:
            _logger.info("分组选择：无任何分组，仅使用常用工具")
        else:
            _logger.info("分组选择：已有=%s, 新增=%s, 合并=%s", existing_groups, new_groups, merged_groups)

        # 计算可用工具数：选中分组工具 + 常驻工具
        group_tools = self.group_manager.get_tools_by_groups(merged_groups) if merged_groups else []
        tools_count = len(group_tools) + len(self.group_manager.always_on_tools)
        _logger.info("分组选择完成：groups=%s, group_tools=%d, always_on=%d", merged_groups, len(group_tools), len(self.group_manager.always_on_tools))

        if new_groups and existing_groups:
            writer(
                f"\n**[{type(self).__name__}]** 已有分组：{existing_groups}，"
                f"新增分组：{new_groups}，合并后：{merged_groups}，"
                f"共 {tools_count} 个工具可用（含常用工具）\n"
            )
        else:
            writer(
                f"\n**[{type(self).__name__}]** 已匹配分组：{merged_groups}，"
                f"共 {tools_count} 个工具可用（含常用工具）\n"
            )

        return {
            "selected_groups": merged_groups,
            "group_selection_phase": False,
        }

    async def _select_groups(self, user_query: str, state) -> list[str]:
        """
        根据用户查询选择合适的分组。

        优先使用 LLM 意图分析，不可用时降级为关键词匹配。

        Args:
            user_query: 用户查询文本。
            state: 当前图状态，用于解析模型实例。

        Returns:
            list[str]: 选中的分组名称列表。
        """
        llm = self._get_llm(state)
        if llm and self.prompt_engine:
            return await self._select_groups_by_llm(user_query, llm)
        return self._select_groups_by_keyword(user_query)

    async def _select_groups_by_llm(self, user_query: str, llm) -> list[str]:
        """
        使用 LLM 分析用户意图选择分组。

        Args:
            user_query: 用户查询文本。
            llm: 已解析的模型实例。

        Returns:
            list[str]: 选中的分组名称列表。
        """
        system_prompt = self.prompt_engine.render(
            "tool/group_select.txt",
            {"group_summary": self._group_summary},
        )

        try:
            # 使用 LLM 调用选择分组（不绑定工具，纯文本输出）
            response = await llm.ainvoke([
                SystemMessage(content=system_prompt),
                HumanMessage(content=f"用户查询：{user_query}\n\n请选择合适的分组："),
            ])
            if response.usage_metadata:
                metadata = response.usage_metadata
                _logger.info(
                    "LLM Token 用量：input=%d, output=%d, total=%d",
                    metadata.get('input_tokens', 0),
                    metadata.get('output_tokens', 0),
                    metadata.get('total_tokens', 0),
                )
                writer = get_stream_writer()
                writer(
                    f"\n**[{type(self).__name__}]** token消耗：输入={metadata.get('input_tokens', 0)}, "
                    f"输出={metadata.get('output_tokens', 0)}, "
                    f"总消耗={metadata.get('total_tokens', 0)}\n\n"
                )
            # 解析 LLM 输出为分组名称列表
            content = (response.content or "").strip()
            chosen = self._parse_group_names(content)
            if chosen:
                return chosen

        except Exception as e:
            _logger.warning("LLM 分组选择失败，降级为关键词匹配：%s", e)

        # 降级为关键词匹配
        return self._select_groups_by_keyword(user_query)

    def _select_groups_by_keyword(self, user_query: str) -> list[str]:
        """
        使用关键词匹配选择分组（降级方案）。

        遍历所有分组的工具名称和描述，检查用户查询中是否包含相关关键词。

        Args:
            user_query: 用户查询文本。

        Returns:
            list[str]: 匹配的分组名称列表。
        """
        query_lower = user_query.lower()
        matched_groups = set()

        for group_name, tools in self.group_manager.group_map.items():
            for tool in tools:
                name = getattr(tool, "name", "").lower()
                # 简单匹配：工具名中的关键词出现在查询中
                # 提取工具名中的关键词（去掉前缀和下划线）
                keywords = name.replace("_", " ").split()
                for kw in keywords:
                    if len(kw) > 2 and kw in query_lower:
                        matched_groups.add(group_name)
                        break
                if matched_groups and group_name in matched_groups:
                    break

        return list(matched_groups)

    def _parse_group_names(self, content: str) -> list[str]:
        """
        解析 LLM 输出为分组名称列表。

        支持格式：
        - 逗号分隔：weather,common
        - 换行分隔：weather\\ncommon
        - 序号格式：1. weather 2. common

        Args:
            content: LLM 输出的原始文本。

        Returns:
            list[str]: 有效的分组名称列表。
        """
        valid_groups = set(self.group_manager.group_names)
        # 清理序号、空格、换行
        cleaned = content.strip()
        # 替换序号格式
        cleaned = re.sub(r'\d+\.\s*', '', cleaned)
        # 按逗号或换行拆分
        parts = re.split(r'[,，\n]', cleaned)

        result = []
        for part in parts:
            name = part.strip()
            if name in valid_groups:
                result.append(name)

        return result


class RetrieverNode:
    """
    RAG 检索节点。

    负责从向量数据库中检索相关文档，使用提示词模板格式化为上下文文本，
    并存入 state["context"]，供后续 LLM 节点拼接到消息头部使用。

    支持可选的重排序（Rerank）服务：当 rerank_service 参数不为 None 时，
    采用 "检索 + 重排序" 两阶段流程提升检索精度。

    当 retriever 为 None 时（未启用 RAG 节点模式），直接跳过不执行检索。
    """

    NAME = "retrieval_node"

    def __init__(self, retriever, prompt_engine=None, rerank_service=None):
        """
        初始化 RetrieverNode。

        Args:
            retriever: LangChain Retriever 实例，用于从向量数据库检索文档。
                为 None 时跳过检索（RAG 工具模式）。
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

        当 retriever 为 None 时直接返回空 dict，不修改 state。
        当最新消息非用户消息时（工具执行循环）也跳过检索。

        Args:
            state: 当前图状态，需包含 messages 列表。

        Returns:
            dict: 包含 context 键的状态更新片段。
                未启用检索或工具循环中返回空 dict。
        """
        # 未启用 RAG 节点模式：直接跳过
        if self.retriever is None:
            return {}

        # 工具执行循环中不需要重复检索：
        # 仅当最新消息为用户消息时才执行检索，工具结果后的循环跳过
        messages = state.get("messages", []) or []
        if not messages or not isinstance(messages[-1], HumanMessage):
            return {}

        writer = get_stream_writer()
        message = messages[-1]
        content = message.content

        writer(f"**[{type(self).__name__}]** 开始检索\n")
        _logger.info("RAG 检索开始：query_len=%d", len(content))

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
            writer(f"**[{type(self).__name__}]** 初始检索 {len(results)} 条，应用重排序……\n")
            results = await self.rerank_service.arerank_documents(
                query=content,
                documents=results,
                top_n=5,
            )
            writer(f"**[{type(self).__name__}]** 重排序后保留 {len(results)} 条\n")

        if results:
            _logger.info("RAG 检索完成：results=%d", len(results))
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
            _logger.info("RAG 检索完成：无结果")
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


