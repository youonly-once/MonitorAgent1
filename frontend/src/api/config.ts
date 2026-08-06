/**
 * API 请求路径前缀配置。
 *
 * 子路径部署（如 https://host/iotagent/）时，所有后端请求需带此前缀；
 * 宿主机 nginx 会通过 rewrite 剥离该前缀后再转发给容器内服务。
 *
 * 本地开发（vite dev）未设置 VITE_API_BASE 时为空字符串，
 * 由 vite.config.ts 的 server.proxy 直接代理 /agent、/auth 到后端。
 */
export const API_BASE = import.meta.env.VITE_API_BASE || ''

/**
 * 拼接完整 URL：将相对路径（如 '/agent/threads'）拼接 API_BASE 前缀。
 *
 * 所有 API 调用（axios 实例 baseURL、原生 fetch、SSE 流式）统一使用此前缀拼接函数，
 * 保证子路径部署时前缀一致。
 *
 * @param path 相对路径，如 '/agent/chat-stream'（建议以 / 开头）
 * @returns 完整 URL，已拼接 API_BASE 前缀
 */
export function apiUrl(path: string): string {
  return `${API_BASE}${path.startsWith('/') ? path : '/' + path}`
}
