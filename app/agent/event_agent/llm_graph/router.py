"""
LLM 子图的路由模块。

提供子图内部条件边所需的路由函数。
"""

from .nodes import ContextCompactNode, LlmNode


def compress_router(state):
    """
    上下文压缩路由。

    在 context_check 节点之后执行，根据 state["need_compress"] 决定走向：
    - True  -> compact_node（执行压缩后循环回 context_check）
    - False -> llm（提示词已在入口渲染完毕，直接进入推理）

    Args:
        state: 当前子图状态，需包含 need_compress。

    Returns:
        str: ContextCompactNode.NAME 或 LlmNode.NAME。
    """
    if state.get("need_compress"):
        return ContextCompactNode.NAME
    return LlmNode.NAME