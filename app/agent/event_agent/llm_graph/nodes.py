"""
LLM 子图的节点实现模块。

包含 ContextCheckNode（上下文检查节点）、ContextCompactNode（上下文压缩节点）、
PromptNode（提示词渲染节点）以及 LlmNode（大模型推理节点）。

子图内部流程：
START -> context_check -> [compress_router] -> compact / prompt
compact -> context_check（循环压缩直到 token 不超阈值或无法再压缩）
prompt -> llm -> END
"""

from langchain_core.messages import (
    message_chunk_to_message,
    AIMessage,
    HumanMessage,
    SystemMessage,
    BaseMessage,
    RemoveMessage,
)
from langgraph.config import get_stream_writer

from core.config.settings import LLMConfig


class ContextCheckNode:
    """
    上下文检查节点。

    统计当前消息列表 + 系统提示词 + RAG 上下文 + 预估输出的总 token 数，
    判断是否需要触发上下文压缩。

    防止无限循环：当消息数不足以压缩（<= keep_last + 1）时，
    即使 token 超阈值也不再触发压缩，直接进入 LLM。
    """

    NAME = "context_check"

    def __init__(
        self,
        count_tokens_fn,
        prompt_engine=None,
        settings=None,
    ):
        """
        初始化 ContextCheckNode。

        Args:
            count_tokens_fn: token 计数函数，接受 str 或 Iterable[BaseMessage]。
            prompt_engine: 提示词模板引擎实例（用于渲染系统提示词并计入 token）。
            settings: 全局配置对象，用于解析每模型的 max_context / ratio / keep_last。
        """
        self.count_tokens_fn = count_tokens_fn
        self.prompt_engine = prompt_engine
        self.settings = settings

    def _resolve_threshold_params(self, state):
        """
        根据当前 state 中的 model_name 解析压缩阈值参数。

        解析顺序：
        1. state["model_name"] 对应的 LLMConfig；
        2. settings.llms["default_llm"] 指向的默认模型；
        3. settings.llms 字典中第一个 LLMConfig；
        4. 全部缺失时使用内置默认值。

        Returns:
            tuple: (max_ctx, max_out, threshold, keep_last)
        """
        llms_cfg = getattr(self.settings, "llms", {}) or {}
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
            return 128000, 4096, int(128000 * 0.85), 4

        max_ctx = int(getattr(chosen, "max_context_tokens", 128000) or 128000)
        max_out = int(getattr(chosen, "max_tokens", 4096) or 4096)
        ratio = float(getattr(chosen, "compact_threshold_ratio", 0.85) or 0.85)
        keep_last = int(getattr(chosen, "keep_last_messages", 4) or 4)
        # 触发阈值 = (max_ctx - max_out) * ratio，预留 max_out 给模型输出
        threshold = int((max_ctx - max_out) * ratio)
        return max_ctx, max_out, threshold, keep_last

    async def __call__(self, state):
        """
        统计 token 并判断是否需要压缩。

        总占用 = 系统提示词 + RAG 上下文 + 消息历史 + 预估输出。
        当总占用超过阈值且仍有足够消息可压缩时，设置 need_compress=True。

        Args:
            state: 当前子图状态。

        Returns:
            dict: 包含 token_count 和 need_compress 的状态更新。
        """
        writer = get_stream_writer()

        max_ctx, max_out, threshold, keep_last = self._resolve_threshold_params(state)

        system_prompt_tokens = 0
        context_tokens = 0
        messages_tokens = 0
        max_out = 0

        ####################上一次如果有输出使用量 这次只需加上最新的消息即可
        usage = state.get("usage") or {}
        prev_total_tokens = usage.get("total") or 0
        messages = state.get("messages", []) or []
        total = 0
        if prev_total_tokens>0 and messages:
            last_message = [messages[-1]]
            last_message_tokens = self.count_tokens_fn(last_message)
            total = prev_total_tokens + last_message_tokens
        else:
            #TODO 工具呢？
            # 统计消息历史 token
            messages_tokens = self.count_tokens_fn(messages)

            # 统计 RAG 上下文 token
            context_text = state.get("context") or ""
            context_tokens = self.count_tokens_fn(context_text) if context_text else 0

            # 统计系统提示词 token
            system_prompt_tokens = 0
            if self.prompt_engine is not None:
                try:
                    system_prompt = self.prompt_engine.render("system/main.txt", {
                        "agent_name": getattr(self.settings, "AGENT_NAME", "气象预警 Agent"),
                    })
                    system_prompt_tokens = self.count_tokens_fn(system_prompt)
                except Exception as e:
                    writer(f"[{type(self).__name__}] 系统提示词渲染失败，跳过计数：{e}\n")

            # 总占用 = 系统提示词 + 上下文 + 消息 + 预估输出
            total = system_prompt_tokens + context_tokens + messages_tokens + max_out

        # 防止无限循环：消息数不足以压缩时不再触发
        # keep_last + 1 是因为压缩后会产生 1 条摘要消息，至少需要 keep_last + 2 条才有压缩空间
        can_compress = len(messages) > keep_last + 1
        need_compress = total > threshold and can_compress

        writer(
            f"[{type(self).__name__}] system={system_prompt_tokens}, "
            f"context={context_tokens}, messages={messages_tokens}, "
            f"output预留={max_out}, 总计={total}, 阈值={threshold}, "
            f"消息数={len(messages)}, can_compress={can_compress}, "
            f"need_compress={need_compress}\n"
        )

        return {
            "token_count": total,
            "need_compress": need_compress,
        }
class ContextCompactNode:
    """
    上下文压缩节点。

    当 context_compact_router 判断历史消息 + 上下文已超过模型上下文窗口的
    阈值时触发。本节点使用与 LLM 相同的模型对较早的消息进行摘要压缩，
    将保留的最近若干条消息原样保留，更早的消息被替换为单条摘要 AIMessage。

    设计要点：
    - 保留最近 keep_last 条消息原样，避免丢失最新上下文；
    - SystemMessage / HumanMessage / AIMessage / ToolMessage 都会纳入摘要范围；
    - 摘要指令通过 prompt_engine 加载 "system/compact.txt"；
    - 摘要输出通过 RemoveMessage 删除原始历史，再插入一条新的 HumanMessage
      （角色为 "user" 配合内容前缀 "以下是更早对话的摘要"），避免 LangGraph
      add_messages 在压缩后继续追加新消息时序号错位；
    - 压缩过程不向用户暴露 prompt，但会把摘要文本以流式方式 yield 出来，
      便于调试与前端做"上下文已压缩"提示。
    """

    NAME = "compact_node"

    def __init__(self, llms=None, prompt_engine=None, settings=None):
        """
        初始化 ContextCompactNode。

        Args:
            llms: 多模型实例字典，键为模型标识，值为已绑定工具的模型实例。
                使用与 LlmNode 相同的模型以保证摘要质量。
            prompt_engine: 提示词模板引擎实例。
            settings: 全局配置对象（用于读取每个模型的 keep_last_messages、
                max_context_tokens 等参数）。
        """
        self.llms = llms or {}
        self.prompt_engine = prompt_engine
        self.settings = settings

    def _resolve_model_name(self, state) -> str:
        """
        解析当前会话使用的模型名称。

        Args:
            state: 当前图状态。

        Returns:
            str: 模型标识。
        """
        name = state.get("model_name")
        if name and name in self.llms:
            return name
        default_llm = self.llms.get("default_llm")
        if isinstance(default_llm, str):
            return default_llm
        # 兜底：返回字典中第一个非字符串 key
        for k in self.llms.keys():
            if not isinstance(self.llms[k], str):
                return k
        return next(iter(self.llms.keys()))

    def _resolve_keep_last(self, model_name: str) -> int:
        """
        解析压缩时需要保留的最近消息条数。

        优先从 settings.llms[model_name].keep_last_messages 读取，
        缺省为 4。

        Args:
            model_name: 模型标识。

        Returns:
            int: 保留的最近消息条数。
        """
        try:
            cfg_map = getattr(self.settings, "llms", {}) or {}
            cfg = cfg_map.get(model_name) if isinstance(cfg_map, dict) else None
            if cfg is not None and not isinstance(cfg, str):
                return int(getattr(cfg, "keep_last_messages", 4) or 4)
        except Exception:
            pass
        return 4

    def _format_history(self, messages) -> str:
        """
        把历史消息格式化为可读文本，便于模型摘要。

        Args:
            messages: 待摘要的消息列表。

        Returns:
            str: 拼接后的对话历史文本。
        """
        lines = []
        for m in messages:
            role = m.type if hasattr(m, "type") else "unknown"
            content = m.content
            if isinstance(content, list):
                content = "".join(
                    item.get("text", "") if isinstance(item, dict) else str(item)
                    for item in content
                )
            elif content is None:
                content = ""
            else:
                content = str(content)
            if not content and not getattr(m, "tool_calls", None):
                continue
            line = f"[{role}] {content}"
            if getattr(m, "tool_calls", None):
                line += f" | tool_calls={m.tool_calls}"
            lines.append(line)
        return "\n".join(lines)

    async def __call__(self, state):
        """
        执行上下文压缩。

        流程：
        1. 从 state["messages"] 中分离"待压缩的早期消息"与"保留的最近消息"；
        2. 加载 system/compact.txt 提示词，让模型对早期消息生成摘要；
        3. 删除早期消息，插入一条 HumanMessage（内容为摘要 + 分隔符），
           用于在后续轮次携带历史信息；
        4. 压缩完成后直接路由回 LLM 节点（由 graph 的连边保证）。

        Args:
            state: 当前图状态，需包含 messages、model_name（可选）。

        Returns:
            dict: 包含 messages 键的状态更新片段，值为 RemoveMessage 与新消息的混合列表。
        """
        writer = get_stream_writer()

        messages: list[BaseMessage] = list(state.get("messages", []) or [])


        model_name = self._resolve_model_name(state)
        keep_last = self._resolve_keep_last(model_name)
        llm = self.llms.get(model_name)

        # 至少要留 keep_last 条
        if len(messages) <= keep_last:
            writer(
                f"[{type(self).__name__}] 当前消息数 {len(messages)} <= "
                f"保留阈值 {keep_last}，无需压缩\n"
            )
            return {}

        to_compact = messages[:-keep_last] if keep_last > 0 else messages
        kept = messages[-keep_last:] if keep_last > 0 else []

        history_text = self._format_history(to_compact)
        if not history_text:
            writer(
                f"[{type(self).__name__}] 待压缩历史为空，跳过压缩\n"
            )
            return {}

        writer(
            f"[{type(self).__name__}] 准备压缩 {len(to_compact)} 条历史消息，"
            f"保留最近 {len(kept)} 条，使用模型 {model_name}\n"
        )

        # 构造摘要 prompt
        if self.prompt_engine is not None:
            try:
                compact_system = self.prompt_engine.render(
                    "system/compact.txt",
                    {"target_tokens": 1024},
                )
            except Exception as e:
                writer(f"[{type(self).__name__}] 加载摘要模板失败，使用默认：{e}\n")
                compact_system = (
                    "请把以下对话历史压缩为简洁的事实摘要，保留关键信息，"
                    "删除寒暄和重复表达，输出纯文本，不要使用 Markdown 标题。"
                )
        else:
            compact_system = (
                "请把以下对话历史压缩为简洁的事实摘要，保留关键信息，"
                "删除寒暄和重复表达，输出纯文本，不要使用 Markdown 标题。"
            )

        summary_messages = [
            SystemMessage(content=compact_system),
            HumanMessage(
                content=(
                    f"以下是一段多轮对话历史（{len(to_compact)} 条消息），"
                    f"请按要求压缩：\n\n{history_text}"
                )
            ),
        ]

        summary_text = ""
        try:
            # 压缩场景强制非流式，避免 LLM 节点流式输出与压缩混在一起
            accumulated = None
            async for chunk in llm.astream(summary_messages):
                if accumulated is None:
                    accumulated = chunk
                else:
                    accumulated += chunk
            final: AIMessage = message_chunk_to_message(accumulated)
            summary_text = (final.content or "").strip()
        except Exception as e:
            writer(
                f"[{type(self).__name__}] 摘要生成失败：{e}，降级为截断\n"
            )
            return self._fallback_truncate(messages, keep_last)

        if not summary_text:
            writer(
                f"[{type(self).__name__}] 摘要结果为空，降级为截断\n"
            )
            return self._fallback_truncate(messages, keep_last)

        writer(
            f"[{type(self).__name__}] 摘要生成完成，长度={len(summary_text)} 字符"
            f"（约 {len(summary_text) // 2} tokens 估算）\n"
        )

        # 组装新的 messages：先 RemoveMessage 删除早期，再插入摘要 + 保留消息
        # 注意：RemoveMessage 必须带 id，且 add_messages 归约器会以 id 去重
        updates: list[BaseMessage] = []
        for m in to_compact:
            mid = getattr(m, "id", None)
            if mid is not None:
                updates.append(RemoveMessage(id=mid))
            # 没有 id 的消息无法通过 RemoveMessage 删除，跳过

        summary_message = HumanMessage(
            content=(
                "以下是更早对话的摘要（用于在上下文窗口不足时保留历史信息）：\n"
                f"{summary_text}"
            )
        )
        updates.append(summary_message)

        writer(
            f"[{type(self).__name__}] 上下文压缩完成：删除 {len(to_compact)} 条，"
            f"保留 {len(kept)} 条，追加 1 条摘要消息\n"
        )

        return {"messages": updates}

    @staticmethod
    def _fallback_truncate(messages: list[BaseMessage], keep_last: int) -> dict:
        """
        摘要失败时的兜底策略：仅保留最近 keep_last 条消息。

        Args:
            messages: 当前全部消息。
            keep_last: 保留的最近消息条数。

        Returns:
            dict: 包含 messages 键的状态更新片段。
        """
        if keep_last <= 0 or len(messages) <= keep_last:
            return {}
        to_remove = messages[:-keep_last]
        updates: list[BaseMessage] = []
        for m in to_remove:
            mid = getattr(m, "id", None)
            if mid is not None:
                updates.append(RemoveMessage(id=mid))
        return {"messages": updates}


class PromptNode:
    """
    提示词渲染节点。

    从 state["prompt_key"] 读取模板标识，渲染系统提示词并存入 state["system_prompt"]。
    若 prompt_key 未设置，默认使用 "system/main.txt"。
    """

    NAME = "prompt"

    def __init__(self, prompt_engine, settings=None):
        """
        初始化 PromptNode。

        Args:
            prompt_engine: 提示词模板引擎实例。
            settings: 全局配置对象（用于读取 AGENT_NAME）。
        """
        self.engine = prompt_engine
        self.settings = settings

    async def __call__(self, state):
        """
        渲染系统提示词。

        Args:
            state: 当前子图状态，可选包含 prompt_key 和 model_name。

        Returns:
            dict: 包含 system_prompt 键的状态更新。
        """
        prompt_key = state.get("prompt_key") or "system/main.txt"
        agent_name = getattr(self.settings, "AGENT_NAME", "IoT Agent") if self.settings else "IoT Agent"

        prompt = self.engine.render(prompt_key, {
            "agent_name": agent_name,
        })

        return {"system_prompt": prompt}


class LlmNode:
    """
    大模型推理节点（子图版）。

    使用 state["system_prompt"]（由 PromptNode 渲染）和 state["context"]（RAG 上下文）
    组装系统消息，与 state["messages"] 拼接后调用 LLM 进行流式推理。

    与主图 LlmNode 的区别：
    - 系统提示词从 state["system_prompt"] 读取，而非自行渲染；
    - 额外返回 response 字段供子图内部使用。

    支持多模型动态选择：根据 state["model_name"] 从 llms 字典中获取对应实例。
    """

    NAME = "llm"

    def __init__(self, llms=None):
        """
        初始化 LlmNode。

        Args:
            llms: 多模型实例字典，键为模型标识，值为已绑定工具的模型实例。
        """
        self.llms = llms or {}

    def _get_llm(self, model_name):
        """
        根据模型名称获取对应的模型实例。

        Args:
            model_name: 模型标识，为 None 时返回默认模型。

        Returns:
            BaseChatModel: 已绑定工具的模型实例。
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
            state: 当前子图状态，需包含 system_prompt、messages。
                可选包含 context（RAG 上下文）、model_name。

        Returns:
            dict: 包含 messages、response、usage 键的状态更新。
        """
        writer = get_stream_writer()

        model_name = state.get("model_name")
        llm = self._get_llm(model_name)
        msg_count = len(state["messages"])

        writer(
            f"\n[{type(self).__name__}] 进入 LLM 节点，当前消息数：{msg_count}，"
            f"模型：{model_name or 'default'}\n"
        )

        # 组装系统消息：系统提示词 + RAG 上下文
        system_messages = []

        system_prompt = state.get("system_prompt") or ""
        if system_prompt:
            system_messages.append(SystemMessage(
                content=system_prompt,
                additional_kwargs={"message_type": "main_prompt"}
            ))

        context = state.get("context") or ""
        if context:
            system_messages.append(SystemMessage(
                content=context,
                additional_kwargs={"message_type": "rag_context"}
            ))

        messages = system_messages + state["messages"]

        accumulated = None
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

        final_message: AIMessage = message_chunk_to_message(accumulated)

        if final_message.tool_calls:
            tool_names = [tc.get("name", "?") for tc in final_message.tool_calls]
            writer(
                f"\n\n[{type(self).__name__}] 推理完成，产生 {len(final_message.tool_calls)} "
                f"个工具调用：{tool_names}\n\n"
            )
        else:
            writer(f"\n\n[{type(self).__name__}] 推理完成，未触发工具调用。\n")

        if final_message.usage_metadata:
            metadata = final_message.usage_metadata
            writer(
                f"[{type(self).__name__}] input={metadata.get('input_tokens', 0)}, "
                f"output={metadata.get('output_tokens', 0)}, "
                f"total={metadata.get('total_tokens', 0)}\n\n"
            )
        #TODO 这里返回后 主图里做了reducer，主图的消息依然是没有压缩的吧？
        return {
            "messages": [final_message],
            "response": final_message,
            "usage": final_message.usage_metadata,
        }