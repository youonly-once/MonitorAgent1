"""
MCP 容器模块。

负责管理 MultiServerMCPClient 的创建与 MCP 工具列表的全局缓存。
由于 get_tools() 为异步方法，工具列表在应用 lifespan 中初始化后
通过 set_mcp_tools() 写入全局缓存，供后续同步 provider 读取。

支持动态登录获取 token：若 MCP 服务器配置了 login_url，则在初始化
阶段先调用登录接口获取 token，并写入该服务器的 headers 中。
"""

import logging

import httpx
from dependency_injector import containers, providers
from langchain_mcp_adapters.client import MultiServerMCPClient

from app.utils.mcp_auth import login_and_get_token

_logger = logging.getLogger(__name__)

# 缓存已初始化的 tools，避免在事件循环运行时再次调用异步方法
_mcp_tools_cache = None


def _make_httpx_client_factory(verify: bool):
    """
    构造 httpx.AsyncClient 工厂，用于 MCP 连接的 SSL 证书控制。

    当 verify=False 时，跳过 SSL 证书校验，适用于使用自签名证书的
    内网 MCP 服务。

    Args:
        verify: 是否校验 SSL 证书。

    Returns:
        Callable: 符合 McpHttpClientFactory 协议的工厂函数。
    """
    def factory(
        headers: dict[str, str] | None = None,
        timeout: httpx.Timeout | None = None,
        auth: httpx.Auth | None = None,
    ) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            headers=headers,
            timeout=timeout,
            auth=auth,
            verify=verify,
        )

    return factory


def create_mcp_client(settings):
    """
    根据配置创建 MultiServerMCPClient 实例。

    遍历 settings.mcp_servers 中的所有服务器配置，
    自动构建 MultiServerMCPClient 所需的参数字典，
    不再硬编码服务器名称。

    当服务器配置 verify_ssl=False 时，注入自定义 httpx_client_factory
    以跳过 SSL 证书校验（适用于自签名证书的内网服务）。

    Args:
        settings: 应用配置对象，需包含 mcp_servers 字典。

    Returns:
        MultiServerMCPClient: 已配置好的 MCP 多服务客户端。
    """
    servers = {}
    for name, server in settings.mcp_servers.items():
        if not server.enable:
            continue
        entry: dict = {
            "url": server.url,
            "transport": server.transport,
            "headers": dict(server.headers),
        }
        if not server.verify_ssl:
            entry["httpx_client_factory"] = _make_httpx_client_factory(verify=False)
            _logger.info(
                "MCP 服务器 '%s' 已关闭 SSL 证书校验（verify_ssl=False）", name
            )
        servers[name] = entry
    return MultiServerMCPClient(servers)


async def initialize_mcp_auth(settings) -> None:
    """
    为配置了登录信息的 MCP 服务器动态获取 token 并写入 headers。

    遍历 settings.mcp_servers，对配置了 login_url、login_username、
    login_password 的服务器，调用登录接口获取 JWT token，并将 token
    写入该服务器的 headers 中（header 名称由 login_token_header 指定）。

    当多个服务器的认证参数（login_url、username、password、aes_key、
    token_header）完全相同时，只登录一次，复用同一 token。

    Args:
        settings: 应用配置对象，含 mcp_servers 字典。
    """
    # 认证参数 → token 缓存，避免相同认证参数重复登录
    auth_cache: dict[tuple, str] = {}

    for name, server in settings.mcp_servers.items():
        if not server.login_url or not server.enable:
            continue
        if not server.login_username or not server.login_password:
            _logger.warning(
                "MCP 服务器 '%s' 配置了 login_url 但缺少用户名或密码，跳过登录",
                name,
            )
            continue

        # 以认证参数为缓存键
        auth_key = (
            server.login_url,
            server.login_username,
            server.login_password,
            server.login_aes_key,
            server.login_token_header,
            server.verify_ssl,
        )

        if auth_key in auth_cache:
            token = auth_cache[auth_key]
            server.headers[server.login_token_header] = token
            _logger.info("MCP 服务器 '%s' 复用已有 token（认证参数相同）", name)
            continue

        _logger.info("正在为 MCP 服务器 '%s' 执行登录获取 token...", name)
        try:
            token = await login_and_get_token(
                login_url=server.login_url,
                username=server.login_username,
                password=server.login_password,
                aes_key=server.login_aes_key,
                token_header=server.login_token_header,
                verify=server.verify_ssl,
            )
            auth_cache[auth_key] = token
            server.headers[server.login_token_header] = token
            _logger.info("MCP 服务器 '%s' 登录成功，token 已写入 headers", name)
        except Exception as e:
            _logger.error("MCP 服务器 '%s' 登录失败：%s", name, e)
            raise


def set_mcp_tools(tools):
    """
    将异步获取到的 MCP 工具列表缓存到全局变量。

    Args:
        tools: 通过 await client.get_tools() 获取到的工具对象列表。
    """
    global _mcp_tools_cache
    _mcp_tools_cache = tools


def create_tools(client: MultiServerMCPClient):
    """
    返回已缓存的 MCP 工具列表。

    注意：本函数不实际调用 client.get_tools()，仅读取 lifespan 阶段
    通过 set_mcp_tools() 写入的缓存。若缓存为空则抛出 RuntimeError。

    Args:
        client: MCP 客户端实例（当前未实际使用，仅满足 provider 签名）。

    Returns:
        list: 缓存的工具对象列表。

    Raises:
        RuntimeError: 当 MCP tools 尚未初始化时抛出。
    """
    global _mcp_tools_cache
    if _mcp_tools_cache is None:
        raise RuntimeError(
            "MCP tools 尚未初始化。请在应用 lifespan 中先调用 await client.get_tools() 并使用 set_mcp_tools() 缓存。"
        )
    return _mcp_tools_cache


class McpContainer(containers.DeclarativeContainer):
    """
    MCP 子容器。

    Attributes:
        settings: 外部注入的配置依赖。
        mcp_client: MultiServerMCPClient 单例。
        mcp_tools: 缓存后的 MCP 工具列表 provider。
    """

    settings = providers.Dependency()
    # MCP Client（单例）
    mcp_client = providers.Singleton(
        create_mcp_client,
        settings=settings
    )

    mcp_tools = providers.Callable(
        create_tools, mcp_client
    )