"""
    工具分组管理器模块。

    负责将 MCP 工具按服务器配置的 group 字段进行分组，
    提供分组摘要生成、按组获取工具、跨组搜索等能力。

    分组来源优先级：
    1. MCPServerConfig.group（YAML 中显式配置）
    2. 服务器标识名称（mcp_servers 字典的键，作为默认分组）

    RAG 工具和通用工具（common tools）不参与分组路由，
    作为常驻工具始终绑定给模型。
    """

import logging
from typing import Any

from langchain_core.tools import BaseTool, StructuredTool

_logger = logging.getLogger(__name__)

# 固定分组名称
RAG_GROUP = "knowledge"  # 仅用于标记，不参与分组路由
COMMON_GROUP = "common"  # 仅用于标记，不参与分组路由


class ToolGroupManager:
    """
    工具分组管理器。

    管理工具的分组映射，提供按组获取工具、生成分组摘要、
    跨组搜索工具等能力。支持动态更新工具列表。

    Attributes:
        _all_tools: 全量工具列表。
        _group_map: 分组名称到工具列表的映射（仅 MCP 工具）。
        _tool_to_group: 工具名称到分组名称的映射。
        _server_to_group: 服务器标识到分组名称的映射。
        _always_on_tools: 常驻工具列表（RAG + 通用），始终绑定给模型。
    """

    def __init__(
        self,
        all_tools: list[BaseTool],
        mcp_servers: dict[str, Any] | None = None,
        rag_tools: list[BaseTool] | None = None,
        common_tools: list[BaseTool] | None = None,
    ):
        """
        初始化工具分组管理器。

        Args:
            all_tools: 全量工具列表（MCP + RAG + common）。
            mcp_servers: MCP 服务器配置字典，键为服务器标识，值为 MCPServerConfig。
            rag_tools: RAG 检索工具列表（作为常驻工具，不参与分组）。
            common_tools: 通用工具列表（作为常驻工具，不参与分组）。
        """
        self._all_tools = list(all_tools)
        self._server_to_group: dict[str, str] = {}
        self._group_map: dict[str, list[BaseTool]] = {}
        self._tool_to_group: dict[str, str] = {}
        self._rag_tool_names: set[str] = set()
        self._common_tool_names: set[str] = set()
        self._always_on_tools: list[BaseTool] = []

        # 构建服务器→分组映射
        if mcp_servers:
            for server_name, server_config in mcp_servers.items():
                group_name = getattr(server_config, "group", None) or server_name
                self._server_to_group[server_name] = group_name

        # 记录 RAG/通用工具名称，并收集为常驻工具
        if rag_tools:
            self._rag_tool_names = {t.name for t in rag_tools}
            self._always_on_tools.extend(rag_tools)
        if common_tools:
            self._common_tool_names = {t.name for t in common_tools}
            self._always_on_tools.extend(common_tools)

        self._build_group_map()

        # 创建跨组搜索工具：
        # - 加入 _all_tools，使 get_tool_by_name 等全量查询能找到它
        # - 加入 _always_on_tools，作为常驻工具始终绑定给 LLM
        self._search_tool = self._create_search_tool()
        self._all_tools.append(self._search_tool)
        self._always_on_tools.append(self._search_tool)

    def _build_group_map(self) -> None:
        """
        根据工具名称和服务器分组配置构建分组映射。

        RAG 工具和通用工具不参与分组，跳过。
        """
        self._group_map.clear()
        self._tool_to_group.clear()

        for tool in self._all_tools:
            # 常驻工具不参与分组路由
            if tool.name in self._rag_tool_names or tool.name in self._common_tool_names:
                continue
            group_name = self._resolve_group(tool)
            if group_name not in self._group_map:
                self._group_map[group_name] = []
            self._group_map[group_name].append(tool)
            self._tool_to_group[tool.name] = group_name

        _logger.info(
            "工具分组完成：共 %d 个工具参与分组，%d 个常驻工具，%d 个分组：%s",
            len(self._all_tools) - len(self._always_on_tools),
            len(self._always_on_tools),
            len(self._group_map),
            {k: len(v) for k, v in self._group_map.items()},
        )

    def _resolve_group(self, tool: BaseTool) -> str:
        """
        解析工具所属分组。

        优先级：
        1. RAG 工具 → "knowledge"（常驻，不参与分组路由）
        2. 通用工具 → "common"（常驻，不参与分组路由）
        3. 从 tool.metadata["server_name"] 读取来源服务器 → 查 _server_to_group
        4. 兜底：使用 "other"

        Args:
            tool: 工具实例。

        Returns:
            str: 分组名称。
        """
        if tool.name in self._rag_tool_names:
            return RAG_GROUP
        if tool.name in self._common_tool_names:
            return COMMON_GROUP

        # 从 metadata 读取来源服务器名（lifespan 中注入）
        server_name = getattr(tool, "metadata", None) or {}
        server_name = server_name.get("server_name")
        if server_name and server_name in self._server_to_group:
            return self._server_to_group[server_name]

        return "other"

    @property
    def all_tools(self) -> list[BaseTool]:
        """获取全量工具列表。"""
        return self._all_tools

    @property
    def always_on_tools(self) -> list[BaseTool]:
        """获取常驻工具列表（RAG + 通用），始终绑定给模型，不参与分组路由。"""
        return self._always_on_tools

    @property
    def group_names(self) -> list[str]:
        """获取所有分组名称列表。"""
        return list(self._group_map.keys())

    @property
    def group_map(self) -> dict[str, list[BaseTool]]:
        """获取分组映射。"""
        return self._group_map

    def get_tools_by_group(self, group_name: str) -> list[BaseTool]:
        """
        获取指定分组的工具列表。

        Args:
            group_name: 分组名称。

        Returns:
            list[BaseTool]: 该分组下的工具列表，不存在时返回空列表。
        """
        return self._group_map.get(group_name, [])

    def get_tools_by_groups(self, group_names: list[str]) -> list[BaseTool]:
        """
        获取多个分组的工具列表（合并去重）。

        Args:
            group_names: 分组名称列表。

        Returns:
            list[BaseTool]: 合并后的工具列表。
        """
        seen = set()
        result = []
        for name in group_names:
            for tool in self._group_map.get(name, []):
                if tool.name not in seen:
                    seen.add(tool.name)
                    result.append(tool)
        return result

    def get_tool_by_name(self, tool_name: str) -> BaseTool | None:
        """
        按名称查找工具。

        Args:
            tool_name: 工具名称。

        Returns:
            BaseTool | None: 工具实例，不存在时返回 None。
        """
        for tool in self._all_tools:
            if tool.name == tool_name:
                return tool
        return None

    def get_group_of_tool(self, tool_name: str) -> str | None:
        """
        获取工具所属的分组名称。

        Args:
            tool_name: 工具名称。

        Returns:
            str | None: 分组名称，不存在时返回 None。
        """
        return self._tool_to_group.get(tool_name)

    def search_tools_by_keyword(self, keyword: str, limit: int = 10) -> list[dict]:
        """
        按关键词搜索工具（跨组搜索）。

        在工具名称和描述中进行关键词匹配，返回匹配的工具信息列表。
        用于 search_available_tools 工具的底层实现。

        Args:
            keyword: 搜索关键词。
            limit: 返回结果数量上限。

        Returns:
            list[dict]: 匹配的工具信息列表，每项包含 name、description、group。
        """
        keyword_lower = keyword.lower()
        results = []
        for tool in self._all_tools:
            name = getattr(tool, "name", "")
            desc = getattr(tool, "description", "") or ""
            if keyword_lower in name.lower() or keyword_lower in desc.lower():
                results.append({
                    "name": name,
                    "description": desc[:200],
                    "group": self._tool_to_group.get(name, "unknown"),
                })
                if len(results) >= limit:
                    break
        return results

    @property
    def search_tool(self) -> StructuredTool:
        """获取跨组搜索工具实例（分组路由模式下始终作为常驻工具存在）。"""
        return self._search_tool

    def _create_search_tool(self) -> StructuredTool:
        """
        创建跨组工具搜索工具（闭包绑定当前 manager 实例）。

        工具功能：根据关键词在所有分组的工具中搜索匹配的工具，
        返回工具名称、简短描述和所属分组。LLM 可据此发现跨组工具。

        Returns:
            StructuredTool: 可被 LLM 绑定调用的搜索工具。
        """
        manager = self  # 闭包捕获当前实例

        async def _search_available_tools(keyword: str, limit: int = 10) -> str:
            """
            搜索当前分组之外的可用工具。

            当你判断当前分组的工具无法满足用户需求时，使用此工具搜索其他分组的工具。
            搜索结果会返回工具名称、描述和所属分组。如果你发现更合适的工具，
            请告诉用户需要切换到对应分组，或在回复中说明哪些工具更适合处理此问题。

            Args:
                keyword: 搜索关键词，用于匹配工具名称和描述。
                limit: 返回结果数量上限，默认 10。

            Returns:
                str: 匹配的工具列表文本。
            """
            results = manager.search_tools_by_keyword(keyword, limit=limit)

            if not results:
                return f"未找到与 '{keyword}' 相关的工具。"

            formatted = []
            for r in results:
                formatted.append(
                    f"- {r['name']}（分组：{r['group']}）：{r['description'][:80]}"
                )
            header = f"搜索到 {len(results)} 个与 '{keyword}' 相关的工具：\n"
            return header + "\n".join(formatted)

        def _search_available_tools_sync(keyword: str, limit: int = 10) -> str:
            """同步版本（仅供兼容，不应在异步上下文中调用）。"""
            import asyncio
            loop = asyncio.get_event_loop()
            if loop.is_running():
                raise RuntimeError(
                    "不能在异步事件循环中调用同步版本，"
                    "请使用 ainvoke() 或确保使用异步执行路径"
                )
            return loop.run_until_complete(_search_available_tools(keyword, limit))

        return StructuredTool.from_function(
            func=_search_available_tools_sync,
            coroutine=_search_available_tools,
            name="search_available_tools",
            description=(
                "搜索当前分组之外的可用工具。当你判断当前分组的工具无法满足用户需求时，"
                "使用此工具按关键词搜索其他分组的工具，返回工具名称、描述和所属分组。"
                "发现更合适的工具后，你可以直接调用它们（系统会自动激活对应分组）。"
            ),
        )

    def generate_group_summary(self) -> str:
        """
        生成分组摘要文本，用于注入 system prompt 供 LLM 选择分组。

        格式示例：
            你有以下工具分组可用：
            1. weather （12个工具）：气象查询相关工具，包括天气查询、预警查询等
            2. knowledge （3个工具）：知识库检索工具
            3. common （7个工具）：通用工具，包括时间查询、编码转换等

        Returns:
            str: 格式化的分组摘要文本。
        """
        if not self._group_map:
            return "当前无可用工具分组。"

        lines = ["你有以下工具分组可用（选择分组后才能使用其中的工具）："]
        for idx, (group_name, tools) in enumerate(self._group_map.items(), 1):
            # 提取该组工具的简要描述
            tool_names = [t.name for t in tools]
            # 取第一个工具的描述前 80 字符作为分组摘要
            first_desc = ""
            if tools and getattr(tools[0], "description", ""):
                first_desc = tools[0].description[:80]
            lines.append(
                f"{idx}. {group_name} （{len(tools)}个工具）："
                f"{first_desc}..." if first_desc else
                f"{idx}. {group_name} （{len(tools)}个工具）"
            )
            # 列出工具名称
            names_str = ", ".join(tool_names[:8])
            if len(tool_names) > 8:
                names_str += f" 等{len(tool_names)}个"
            lines.append(f"   包含：{names_str}")

        return "\n".join(lines)

    def generate_group_tools_summary(self, group_name: str) -> str:
        """
        生成指定分组内工具的摘要描述（精简版，用于 bind_tools 前的提示）。

        Args:
            group_name: 分组名称。

        Returns:
            str: 分组内工具的摘要文本。
        """
        tools = self._group_map.get(group_name, [])
        if not tools:
            return f"分组 '{group_name}' 无可用工具。"

        lines = [f"当前已激活 '{group_name}' 分组的工具："]
        for tool in tools:
            desc = getattr(tool, "description", "") or ""
            # 只取描述的第一句话
            first_sentence = desc.split("。")[0]
            if len(first_sentence) > 100:
                first_sentence = first_sentence[:100] + "..."
            lines.append(f"- {tool.name}: {first_sentence}")

        return "\n".join(lines)

    def update_tools(self, all_tools: list[BaseTool]) -> None:
        """
        更新工具列表并重新构建分组映射（用于工具列表变更场景）。

        注意：search_tool 由 manager 内部创建，始终保留在 all_tools 和 always_on_tools 中，
        不受外部工具列表更新的影响。

        Args:
            all_tools: 新的全量工具列表（不含 search_tool）。
        """
        self._all_tools = list(all_tools)
        self._build_group_map()
        # 重新加入内部创建的 search_tool（始终存在于全量工具和常驻工具中）
        self._all_tools.append(self._search_tool)
