"""
LLM 子图的图构建模块。

将提示词节点、上下文检查节点、压缩节点和 LLM 节点组装为子图，
实现"渲染提示词 → 检查 → 压缩 → 再检查"的循环压缩逻辑。

子图内部流程：
START -> prompt -> context_check -> [compress_router] -> compact_node / llm
compact_node -> context_check（循环压缩直到 token 不超阈值或无法再压缩）
llm -> END

提示词在入口处渲染一次写入 state["system_prompt"]，
context_check 与 llm 均从 state 读取，避免重复渲染。

子图通过共享字段（messages、model_name、context、usage、compressed_summary）
与主图 EventState 自动同步；内部字段（need_compress、token_count、system_prompt、response）不外泄。
"""

from langgraph.constants import START, END
from langgraph.graph import StateGraph

from app.utils.image_util import display_graph
from .nodes import ContextCheckNode, ContextCompactNode, PromptNode, LlmNode
from .router import compress_router
from .state import LLMSubState
from ..router import count_tokens


def create_llm_subgraph(prompt_engine, llms, settings, group_manager=None):
    """
    创建并编译 LLM 子图。

    Args:
        prompt_engine: 提示词模板引擎实例。
        llms: 多模型实例字典，键为模型标识，值为模型实例。
            分组路由模式下为基础模型（不绑工具），传统模式下为已绑定工具的模型。
        settings: 全局配置对象（用于解析压缩阈值、keep_last、AGENT_NAME 等）。
        group_manager: ToolGroupManager 实例（可选）。
            不为 None 时启用分组路由动态 bind_tools 模式。

    Returns:
        CompiledStateGraph: 编译后的子图实例，可直接作为主图的节点使用。
    """
    builder = StateGraph(LLMSubState)

    prompt_node = PromptNode(prompt_engine=prompt_engine, settings=settings)
    context_check_node = ContextCheckNode(
        count_tokens_fn=count_tokens,
        settings=settings,
    )
    compact_node = ContextCompactNode(
        llms=llms, prompt_engine=prompt_engine, settings=settings
    )
    # LlmNode 需要 settings 以读取 keep_last_messages，实现「摘要 + 最近 N 条」拼接
    # group_manager 不为 None 时启用分组路由动态 bind_tools
    llm_node = LlmNode(llms=llms, settings=settings, group_manager=group_manager)

    builder.add_node(PromptNode.NAME, prompt_node)
    builder.add_node(ContextCheckNode.NAME, context_check_node)
    builder.add_node(ContextCompactNode.NAME, compact_node)
    builder.add_node(LlmNode.NAME, llm_node)

    # 入口：先渲染系统提示词写入 state["system_prompt"]
    builder.add_edge(START, PromptNode.NAME)

    # 提示词渲染完成后进入上下文检查
    builder.add_edge(PromptNode.NAME, ContextCheckNode.NAME)

    # 检查后根据 need_compress 决定走压缩还是直接进入 LLM
    builder.add_conditional_edges(
        ContextCheckNode.NAME,
        compress_router,
        {
            ContextCompactNode.NAME: ContextCompactNode.NAME,
            LlmNode.NAME: LlmNode.NAME,
        }
    )

    # 压缩完成后回到检查节点（循环），无需重新渲染提示词
    builder.add_edge(ContextCompactNode.NAME, ContextCheckNode.NAME)

    # LLM 完成后结束子图
    builder.add_edge(LlmNode.NAME, END)
    compiled_state_graph = builder.compile()
    display_graph(compiled_state_graph, "llm_graph.png")
    return compiled_state_graph
