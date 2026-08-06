// SSE 流式请求专用的认证 fetch 封装
//
// 为何单独存在：
// - axios 在浏览器端对 ReadableStream 的处理不便，SSE 流式响应（chat-stream/resume）
//   需要手动解析 chunk，因此仍用原生 fetch
// - 但 401 处理逻辑与 http.ts 拦截器共享：通过调用 handle401() 复用同一套刷新锁和登录提示
//   避免并发 401 触发多次刷新或多个弹窗

import { handle401, RequestError } from '@/api/http'

/**
 * 发送带认证的 HTTP 请求（SSE 流式接口专用）。
 *
 * 特性：
 * - 自动附加 Bearer Token
 * - 遇到 401 时调用共享的 handle401()（与 axios 拦截器共用刷新锁，避免并发刷新）
 * - 刷新成功后自动用新 token 重试原请求
 *
 * @param url 请求地址（应由 apiUrl() 拼接完整前缀）
 * @param init fetch 配置
 * @returns Response 对象
 * @throws RequestError 请求失败时抛出
 */
export async function authedFetch(url: string, init?: RequestInit): Promise<Response> {
  const token = localStorage.getItem('iot_agent_access_token') || ''
  const headers: Record<string, string> = {
    ...(init?.headers as Record<string, string>),
  }
  if (token) headers['Authorization'] = `Bearer ${token}`

  let resp = await fetch(url, { ...init, headers })

  // 处理 401：调用共享的 handle401（与 axios 拦截器共用刷新锁）
  if (resp.status === 401) {
    const data = await resp.json().catch(() => ({}))
    try {
      const newToken = await handle401(resp.status, data)
      // 刷新成功：用新 token 重试原请求（SSE 流式请求在拿到 401 响应时还未读 body，重试安全）
      headers['Authorization'] = `Bearer ${newToken}`
      resp = await fetch(url, { ...init, headers })
    } catch (err) {
      // handle401 抛出的 RequestError 直接透传
      throw err instanceof RequestError ? err : new RequestError(401, '未登录或登录已过期')
    }
  }

  if (!resp.ok) {
    const data = await resp.json().catch(() => ({}))
    const detail = data?.detail
    const message =
      (detail && typeof detail === 'object' && detail.message) ||
      (typeof detail === 'string' && detail) ||
      `HTTP ${resp.status}`
    const code =
      (detail && typeof detail === 'object' && detail.code) || `HTTP_${resp.status}`
    throw new RequestError(resp.status, message, code)
  }

  return resp
}
