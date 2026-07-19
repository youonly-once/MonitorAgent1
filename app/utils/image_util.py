"""
图可视化工具模块。

用于将编译后的 LangGraph 状态图导出为 PNG 图片并本地展示，
便于调试和文档编写。
"""

import os

from IPython.display import Image,display
from langgraph.graph.state import CompiledStateGraph


def display_graph(graph:CompiledStateGraph):
    """
    将 LangGraph 编译后的状态图渲染为 Mermaid PNG 并打开本地查看。

    注意：本函数依赖 graph.get_graph().draw_mermaid_png 能力，
    且会调用 os.startfile 打开系统默认的图片查看器，因此仅在
    本地开发环境（尤其是 Windows + Jupyter）下适用。

    Args:
        graph: 编译后的状态图实例。
    """
    display(Image(graph.get_graph().draw_mermaid_png(output_file_path="graph.png")))
    os.startfile("graph.png")