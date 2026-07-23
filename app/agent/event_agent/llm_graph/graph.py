"""
LLM 子图的图构建模块。

将上下文检查节点、压缩节点、提示词节点和 LLM 节点组装为子图，
实现"检查 → 压缩 → 再检查"的循环压缩逻辑。

子图内部流程：
START -> context_check -> [compress_router] -> compact_node / prompt
compact_node -> context_check（循环压缩直到 token 不超阈值或无法再压缩）
prompt -> llm -> END

子图通过共享字段（messages、model_name、context、usage）与主图 EventState 自动同步，
内部字段（need_compress、token_count、system_prompt、response）不外泄。
"""

from langgraph.constants import START, END
from langgraph.graph import StateGraph

from utils.image_util import display_graph
from .nodes import ContextCheckNode, ContextCompactNode, PromptNode, LlmNode
from .router import compress_router
from .state import LLMSubState
from ..router import count_tokens


def create_llm_subgraph(prompt_engine, llms, settings):
    """
    创建并编译 LLM 子图。

    Args:
        prompt_engine: 提示词模板引擎实例。
        llms: 多模型实例字典，键为模型标识，值为已绑定工具的模型实例。
        settings: 全局配置对象（用于解析压缩阈值和 AGENT_NAME）。

    Returns:
        CompiledStateGraph: 编译后的子图实例，可直接作为主图的节点使用。
    """
    builder = StateGraph(LLMSubState)

    context_check_node = ContextCheckNode(
        count_tokens_fn=count_tokens,
        prompt_engine=prompt_engine,
        settings=settings,
    )
    compact_node = ContextCompactNode(
        llms=llms, prompt_engine=prompt_engine, settings=settings
    )
    prompt_node = PromptNode(prompt_engine=prompt_engine, settings=settings)
    llm_node = LlmNode(llms=llms)

    builder.add_node(ContextCheckNode.NAME, context_check_node)
    builder.add_node(ContextCompactNode.NAME, compact_node)
    builder.add_node(PromptNode.NAME, prompt_node)
    builder.add_node(LlmNode.NAME, llm_node)

    # 入口：先检查 token 占用
    builder.add_edge(START, ContextCheckNode.NAME)

    # 检查后根据 need_compress 决定走压缩还是提示词
    builder.add_conditional_edges(
        ContextCheckNode.NAME,
        compress_router,
        {
            ContextCompactNode.NAME: ContextCompactNode.NAME,
            PromptNode.NAME: PromptNode.NAME,
        }
    )

    # 压缩完成后回到检查节点（循环）
    builder.add_edge(ContextCompactNode.NAME, ContextCheckNode.NAME)

    # 提示词渲染后进入 LLM
    builder.add_edge(PromptNode.NAME, LlmNode.NAME)

    # LLM 完成后结束子图
    builder.add_edge(LlmNode.NAME, END)
    compiled_state_graph = builder.compile()
    display_graph(compiled_state_graph, "llm_graph.png")
    return compiled_state_graph
