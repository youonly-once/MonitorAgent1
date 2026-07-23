// 统一 API 请求客户端
// 自动处理认证、Token 刷新、401 错误拦截

import { doRefreshToken, logout } from '@/stores/auth'

/** 后端标准错误格式 */
export interface ApiError {
  code: string
  message: string
}

/** 自定义请求错误 */
export class RequestError extends Error {
  status: number
  code?: string

  constructor(status: number, message: string, code?: string) {
    super(message)
    this.status = status
    this.code = code
    this.name = 'RequestError'
  }
}

let isRefreshing = false
let refreshSubscribers: Array<(token: string) => void> = []
let loginConfirmShown = false

/** 通知所有等待的订阅者新 token 已就绪 */
function onRefreshed(token: string) {
  refreshSubscribers.forEach((cb) => cb(token))
  refreshSubscribers = []
}

/** 弹出登录确认对话框 */
function showLoginConfirm(message: string): Promise<boolean> {
  return new Promise((resolve) => {
    if (loginConfirmShown) {
      resolve(false)
      return
    }
    loginConfirmShown = true
    const confirmed = window.confirm(`${message}\n\n是否前往登录页面？`)
    loginConfirmShown = false
    resolve(confirmed)
  })
}

/**
 * 发送带认证的 HTTP 请求。
 *
 * 特性：
 * - 自动附加 Bearer Token
 * - 遇到 401 (TOKEN_EXPIRED) 时自动尝试刷新 token
 * - 刷新失败或无法刷新时弹出确认框，让用户选择是否重新登录
 * - 刷新期间并发请求会排队等待
 *
 * @param url 请求地址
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

  const resp = await fetch(url, { ...init, headers })

  // 处理 401：尝试自动刷新 token
  if (resp.status === 401) {
    const data = await resp.json().catch(() => ({}))
    const errorCode = data.detail?.code || ''
    const errorMessage = data.detail?.message || '未登录或登录已过期'

    // 只有 TOKEN_EXPIRED 才尝试自动刷新
    if (errorCode === 'TOKEN_EXPIRED') {
      if (isRefreshing) {
        // 等待刷新完成
        return new Promise((resolve, reject) => {
          refreshSubscribers.push((newToken) => {
            authedFetch(url, init).then(resolve).catch(reject)
          })
        })
      }

      isRefreshing = true
      try {
        const ok = await doRefreshToken()
        if (ok) {
          const newToken = localStorage.getItem('iot_agent_access_token') || ''
          onRefreshed(newToken)
          // 用新 token 重试原请求
          return authedFetch(url, init)
        }
      } finally {
        isRefreshing = false
      }
    }

    // 刷新失败或非 TOKEN_EXPIRED 的 401：提示用户重新登录
    const shouldLogin = await showLoginConfirm(errorMessage)
    if (shouldLogin) {
      logout()
      window.location.href = '/login'
    }
    throw new RequestError(401, errorMessage, errorCode)
  }

  if (!resp.ok) {
    const data = await resp.json().catch(() => ({}))
    const message = data.detail?.message || data.detail || `HTTP ${resp.status}`
    const code = data.detail?.code || `HTTP_${resp.status}`
    throw new RequestError(resp.status, message, code)
  }

  return resp
}
