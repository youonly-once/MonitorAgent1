"""
Event Agent 的路由模块。

提供条件边（conditional edges）所需的路由函数，根据当前状态决定图的走向。
支持提示词模板引擎，用于动态生成重试提示等消息。
"""

from typing import Iterable

from langchain_core.messages import (
    BaseMessage,
    SystemMessage,
    AIMessage,
    ToolMessage,
)
from langgraph.config import get_stream_writer
from langgraph.constants import END
from tiktoken import get_encoding

from .nodes import LlmNode, ConfirmNode, ToolExecutorNode, ContextCompactNode
from .state import EventState
from core.config.settings import LLMConfig


MAX_RETRY_COUNT = 3
_ENCODER = get_encoding("cl100k_base")


def _message_to_text(msg: BaseMessage) -> str:
    """
    将消息对象规整为可计数的字符串。

    兼容 content 为 str / list[dict] / None 的情况；tool_calls 用简短描述附加。

    Args:
        msg: LangChain BaseMessage 实例。

    Returns:
        str: 用于 token 计数的纯文本。
    """
    content = msg.content
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                parts.append(item.get("text", "") or "")
            else:
                parts.append(str(item))
        text = "".join(parts)
    elif content is None:
        text = ""
    else:
        text = str(content)

    tool_calls = getattr(msg, "tool_calls", None) or []
    if tool_calls:
        names = ",".join(tc.get("name", "?") for tc in tool_calls)
        text = f"{text}\n[tool_calls:{names}]"
    return text


def count_tokens(text: str | Iterable[BaseMessage]) -> int:
    """
    计算文本或消息列表的 token 数。

    Args:
        text: 待计算文本，或 BaseMessage 列表/可迭代对象。

    Returns:
        int: 编码后的 token 数。
    """
    if isinstance(text, str):
        return len(_ENCODER.encode(text))
    return sum(count_tokens(_message_to_text(m)) for m in text)


def create_tool_router(prompt_engine=None):
    """
    创建工具路由函数，支持提示词模板。

    Args:
        prompt_engine: 提示词模板引擎实例。

    Returns:
        function: 工具路由函数。
    """
    def tool_router(state):
        """
        LLM 节点后的条件路由。

        判断最后一条消息是否包含 tool_calls：
        - 若有，则路由到 "confirm" 节点等待用户审批；
        - 若无，则检测是否存在"工具失败后放弃"的情况：
          若最近一条 ToolMessage 为错误结果，且累计纠正次数未超过 MAX_RETRY_COUNT，
          则追加一条 SystemMessage 推动模型重新尝试，并路由回 "llm"；否则结束流程（END）。

        Args:
            state: 当前图状态，包含 messages 列表。

        Returns:
            str: "confirm"、"llm" 或 END。
        """
        writer = get_stream_writer()
        messages = state["messages"]
        message = messages[-1]
        if message.tool_calls:
            tool_names = [tc.get("name", "?") for tc in message.tool_calls]
            writer(f"[tool_router] 检测到 {len(message.tool_calls)} 个 tool_calls：{tool_names} → 路由到 confirm\n")
            return ConfirmNode.NAME

        last_tool_idx = None
        for i in range(len(messages) - 1, -1, -1):
            if isinstance(messages[i], ToolMessage):
                last_tool_idx = i
                break

        if last_tool_idx is not None:
            last_tool_msg = messages[last_tool_idx]
            is_error = (
                "执行失败" in last_tool_msg.content
                or "不存在" in last_tool_msg.content
            )
            nudge_count = sum(
                1 for m in messages
                if isinstance(m, SystemMessage) and "重新调用工具" in m.content
            )
            if is_error and nudge_count < MAX_RETRY_COUNT:
                if prompt_engine:
                    try:
                        content = prompt_engine.render("tool/retry.txt", {})
                    except Exception as e:
                        writer(f"[tool_router] 模板渲染失败，使用默认提示词：{e}\n")
                        content = "你刚才的工具调用失败了，但当前回复没有包含新的工具调用。" \
                                  "请要么用修正后的参数重新调用工具，要么向用户明确说明无法完成的原因，" \
                                  "不要只说\"换一种方式\"却不实际行动。"
                else:
                    content = "你刚才的工具调用失败了，但当前回复没有包含新的工具调用。" \
                              "请要么用修正后的参数重新调用工具，要么向用户明确说明无法完成的原因，" \
                              "不要只说\"换一种方式\"却不实际行动。"
                messages.append(SystemMessage(content=content))
                writer(f"[tool_router] 检测到工具失败后放弃，已发纠正提示 {nudge_count + 1}/{MAX_RETRY_COUNT} → 路由回 llm\n")
                return LlmNode.NAME
            elif is_error:
                writer(f"[tool_router] 工具失败但纠正次数已达上限 {MAX_RETRY_COUNT} → 结束流程\n")

        writer("[tool_router] 无 tool_calls 且无需重试 → 结束流程\n")
        return END

    return tool_router


def create_confirm_router(prompt_engine=None):
    """
    创建确认路由函数，支持提示词模板。

    Args:
        prompt_engine: 提示词模板引擎实例。

    Returns:
        function: 确认路由函数。
    """
    def confirm_router(state):
        """
        确认节点后的条件路由。

        根据用户审批状态决定后续走向：
        - "all" / "partial" 且存在 tool_calls -> "tool" 节点执行工具；
        - "no_tools" -> "llm" 节点，提示未检测到工具调用；
        - "none" -> "llm" 节点，提示用户拒绝并改用文字回答；
        - 其他 -> END（兜底）。

        Args:
            state: 当前图状态，包含 approval_status、tool_calls、messages 等。

        Returns:
            str: "tool"、"llm" 或 END。
        """
        writer = get_stream_writer()
        approval_status = state.get("approval_status", "none")
        tool_calls = state.get("tool_calls", [])
        writer(f"[confirm_router] approval_status={approval_status}, 已批准工具数={len(tool_calls)}\n")
        if approval_status in ["all", "partial"] and tool_calls:
            writer(f"[confirm_router] → 路由到 tool 执行 {len(tool_calls)} 个工具\n")
            return ToolExecutorNode.NAME
        elif approval_status == "no_tools":
            state["messages"].append(AIMessage(content="没有检测到工具调用，尝试其它方法"))
            writer("[confirm_router] → 路由回 llm（无工具调用）\n")
            return LlmNode.NAME
        elif approval_status == "none":
            state["messages"].append(
                AIMessage(content="用户拒绝了所有工具调用，请用文字回答用户的问题")
            )
            writer("[confirm_router] → 路由回 llm（用户全部拒绝）\n")
            return LlmNode.NAME
        else:
            writer("[confirm_router] → 兜底结束流程\n")
            return END

    return confirm_router


def _resolve_compact_threshold(
    state: EventState,
    settings,
) -> tuple[int, int, int, float, int]:
    """
    根据当前 state 解析压缩阈值参数。

    解析顺序：
    1. state["model_name"] 对应的 LLMConfig（如存在且为 LLMConfig）；
    2. settings.llms["default_llm"] 指向的默认模型（其 value 可能是 LLMConfig，
       也可能是字符串别名，需要再次查 llms 字典）；
    3. settings.llms 字典中第一个 LLMConfig；
    4. 全部缺失时使用内置默认值。

    Args:
        state: 当前图状态，需包含 model_name（可选）。
        settings: 全局配置对象，需提供 llms 字典。

    Returns:
        tuple: (max_context_tokens, max_output_tokens, threshold, ratio, keep_last)
    """
    llms_cfg = getattr(settings, "llms", {}) or {}
    # 解析 default_llm：可能是 LLMConfig 实例（少见），更常见是字符串别名
    # （如 yaml 中 `default_llm: qwen3.5:9b`）。两种情况都保留，由后续分支统一处理。
    default_llm = None
    if isinstance(llms_cfg, dict):
        default_llm = llms_cfg.get("default_llm")

    chosen = None
    if isinstance(llms_cfg, dict):
        model_name = state.get("model_name")
        if model_name and model_name in llms_cfg and isinstance(llms_cfg[model_name], LLMConfig):
            chosen = llms_cfg[model_name]
        elif default_llm and default_llm in llms_cfg and isinstance(llms_cfg[default_llm], LLMConfig):
            chosen = llms_cfg[default_llm]
        else:
            for v in llms_cfg.values():
                if isinstance(v, LLMConfig):
                    chosen = v
                    break

    if chosen is None:
        # 兜底默认值
        return 128000, 4096, int(128000 * 0.85), 0.85, 4

    max_ctx = int(getattr(chosen, "max_context_tokens", 128000) or 128000)
    max_out = int(getattr(chosen, "max_tokens", 4096) or 4096)
    ratio = float(getattr(chosen, "compact_threshold_ratio", 0.85) or 0.85)
    keep_last = int(getattr(chosen, "keep_last_messages", 4) or 4)
    # 触发阈值 = (max_ctx - max_out) * ratio，预留 max_out 给模型输出
    threshold = int((max_ctx - max_out) * ratio)
    return max_ctx, max_out, threshold, ratio, keep_last


def create_context_compact_router(prompt_engine=None, settings=None):
    """
    创建上下文压缩路由函数。

    路由位置：retrieval_node 之后、llm 节点之前。
    判断逻辑：
    - 优先使用上一轮模型返回的 usage.input_tokens 作为基准；
    - 若 usage 不可用，回退到 cl100k_base 编码估算；
    - 加上本轮新增内容的增量（新增消息 + RAG context）；
    - 再加上预估输出 token（max_tokens）；
    - 若总占用超过配置的 (max_context - max_output) * ratio，
      则路由到 compact_node 进行历史摘要压缩；
    - 否则直接进入 LLM。

    Args:
        prompt_engine: 提示词模板引擎实例。
        settings: 应用配置对象（用于读取每个模型的最大上下文与阈值）。

    Returns:
        function: 上下文压缩路由函数。
    """
    def context_compact_router(state: EventState) -> str:
        """
        上下文压缩路由。

        Args:
            state: 当前图状态，需包含 messages、context（可选）、model_name（可选）、
                usage（可选，上一轮模型返回的 token 使用情况）。

        Returns:
            str: ContextCompactNode.NAME 或 LlmNode.NAME。
        """
        writer = get_stream_writer()

        # 解析阈值参数
        max_ctx, max_out, threshold, ratio, keep_last = _resolve_compact_threshold(
            state, settings
        )

        # 1. 统计系统提示词
        system_prompt_tokens = 0
        if prompt_engine is not None:
            try:
                system_prompt = prompt_engine.render("system/main.txt", {
                    "agent_name": "IoT Agent",
                })
                system_prompt_tokens = count_tokens(system_prompt)
            except Exception as e:
                writer(f"[context_compact_router] 加载系统提示词失败，忽略：{e}\n")
                system_prompt_tokens = 0

        # 2. 统计 RAG 检索上下文
        context_text = state.get("context") or ""
        context_tokens = count_tokens(context_text)

        # 3. 统计消息历史
        messages = state.get("messages", []) or []
        messages_tokens = count_tokens(messages)

        # 4. 优先使用上一轮模型返回的 usage.input_tokens 作为基准
        usage = state.get("usage") or {}
        prev_input_tokens = usage.get("input_tokens") or 0

        used = system_prompt_tokens + context_tokens + messages_tokens

        # 估算策略：
        # - 若有上一轮 usage，用 prev_input_tokens + 本轮增量
        # - 若无 usage，回退到纯 cl100k_base 估算
        if prev_input_tokens > 0:
            # 上一轮 input_tokens 已包含系统提示词 + 历史消息 + 之前的 context
            # 本轮增量 = 新增消息 + 新 context（context 每次都是新检索的，全量算）
            new_tokens = context_tokens
            if messages:
                new_tokens += count_tokens([messages[-1]])
            estimated = prev_input_tokens + new_tokens + max_out
            writer(
                f"[context_compact_router] 使用上一轮 usage 估算：prev_input={prev_input_tokens}, "
                f"本轮新增={new_tokens}, 输出预留={max_out}, 总计={estimated}\n"
            )
        else:
            estimated = used + max_out
            writer(
                f"[context_compact_router] 无上一轮 usage，使用 cl100k_base 估算："
                f"system={system_prompt_tokens}, context={context_tokens}, "
                f"messages={messages_tokens}, 合计={used}, 输出预留={max_out}, 总计={estimated}\n"
            )

        writer(
            f"[context_compact_router] 模型上下文={max_ctx}, 输出预留={max_out}, "
            f"触发阈值={threshold} (ratio={ratio})\n"
        )

        if estimated > threshold:
            writer(
                f"[context_compact_router] 预估总占用 {estimated} > 阈值 {threshold}，"
                f"触发上下文压缩 → 路由到 {ContextCompactNode.NAME}\n"
            )
            return ContextCompactNode.NAME

        writer(
            f"[context_compact_router] 预估总占用 {estimated} <= 阈值 {threshold}，"
            f"无需压缩 → 路由到 {LlmNode.NAME}\n"
        )
        return LlmNode.NAME

    return context_compact_router

