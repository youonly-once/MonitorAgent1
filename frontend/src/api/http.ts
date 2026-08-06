// Axios HTTP 实例：统一管理 baseURL、Token 注入与 401 自动刷新
//
// 设计要点：
// - baseURL 取自 VITE_API_BASE，子路径部署（/iotagent）和本地开发（空串）都自动适配
// - 请求拦截器自动附加 Bearer Token，调用方无需手写 Authorization 头
// - 响应拦截器统一处理 401（TOKEN_EXPIRED 触发 token 刷新 + 重试，其余弹窗提示登录）
// - refreshTokenAndWait() 是共享的刷新入口：http.ts 拦截器与 client.ts 的 authedFetch 都调用它，
//   通过 refreshPromise 单例锁避免并发刷新（多个 401 请求只会触发一次刷新，共享同一结果）
// - SSE 流式接口不适用 axios（浏览器端 ReadableStream 处理不便），仍走 client.ts 的 authedFetch
// - 登录/刷新接口（auth.ts）继续用原生 fetch，避免 401 拦截器形成死循环

import axios, {
  type AxiosInstance,
  type AxiosRequestConfig,
  type AxiosError,
} from 'axios'
import { doRefreshToken, logout } from '@/stores/auth'
import { API_BASE, apiUrl } from './config'

// 重新导出 apiUrl，便于调用方从 http.ts 统一导入
export { apiUrl }

/** 后端标准错误格式 */
export interface ApiError {
  code: string
  message: string
}

/** 请求错误（与 client.ts 保持一致，便于调用方统一捕获） */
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

/** 登录确认弹窗防重入标记 */
let loginConfirmShown = false

/**
 * 弹出登录确认对话框（刷新失败或非 TOKEN_EXPIRED 的 401 时触发）。
 * 同一时刻只弹一次，避免并发 401 触发多个弹窗。
 */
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

/** 从 axios 错误或 fetch Response 中提取后端错误信息（detail.code / detail.message 兼容） */
function extractErrorInfo(status: number, data: any): { code: string; message: string } {
  const detail = data?.detail
  if (detail && typeof detail === 'object') {
    return {
      code: detail.code || `HTTP_${status}`,
      message: detail.message || '未登录或登录已过期',
    }
  }
  if (typeof detail === 'string') {
    return { code: `HTTP_${status}`, message: detail }
  }
  return { code: `HTTP_${status}`, message: `HTTP ${status}` }
}

// 刷新锁：refreshPromise 非空表示有刷新正在进行，所有并发请求共享同一个 promise
let refreshPromise: Promise<string | null> | null = null

/**
 * 刷新 access token 并等待结果（共享单例锁）。
 *
 * 多个 401 请求并发时，只会触发一次真正的刷新调用，所有请求共享同一个 Promise：
 * - 首个调用者发起 doRefreshToken()，后续调用者直接 await 同一个 promise
 * - 刷新完成后 refreshPromise 清空，允许下次过期再次刷新
 *
 * @returns 新 access token（刷新成功）或 null（刷新失败）
 */
export function refreshTokenAndWait(): Promise<string | null> {
  if (refreshPromise) return refreshPromise
  refreshPromise = (async () => {
    try {
      const ok = await doRefreshToken()
      if (ok) {
        return localStorage.getItem('iot_agent_access_token') || ''
      }
      return null
    } finally {
      refreshPromise = null
    }
  })()
  return refreshPromise
}

/**
 * 处理 401 错误的通用流程：刷新 token 或提示登录。
 *
 * - TOKEN_EXPIRED：尝试刷新，成功返回新 token，失败抛出 RequestError
 * - 其他 401：弹窗提示登录，用户确认后跳转登录页
 *
 * @param status HTTP 状态码（应为 401）
 * @param data 后端响应体
 * @returns 新 token（仅 TOKEN_EXPIRED 刷新成功时返回）
 * @throws RequestError 刷新失败或非 TOKEN_EXPIRED 时抛出
 */
export async function handle401(status: number, data: any): Promise<string> {
  const { code, message } = extractErrorInfo(status, data)

  // 非 TOKEN_EXPIRED：直接提示登录，不尝试刷新
  if (code !== 'TOKEN_EXPIRED') {
    const shouldLogin = await showLoginConfirm(message)
    if (shouldLogin) {
      logout()
      window.location.href = `${API_BASE}/login`
    }
    throw new RequestError(status, message, code)
  }

  // TOKEN_EXPIRED：尝试刷新
  const newToken = await refreshTokenAndWait()
  if (newToken) return newToken

  // 刷新失败：提示用户重新登录
  const shouldLogin = await showLoginConfirm(message)
  if (shouldLogin) {
    logout()
    window.location.href = `${API_BASE}/login`
  }
  throw new RequestError(status, message, code)
}

// 全局 axios 实例：baseURL 自动拼接，超时 5 分钟（长对话 SSE 由 authedFetch 处理，此处超时仅约束普通接口）
export const http: AxiosInstance = axios.create({
  baseURL: API_BASE,
  timeout: 300000,
  headers: { 'Content-Type': 'application/json' },
})

// 请求拦截器：自动附加 Bearer Token
http.interceptors.request.use((config) => {
  const token = localStorage.getItem('iot_agent_access_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// 响应拦截器：统一处理 401（TOKEN_EXPIRED 自动刷新 + 重试，其余弹窗提示登录）
http.interceptors.response.use(
  (resp) => resp,
  async (error: AxiosError) => {
    const originalRequest = error.config as (AxiosError['config'] & { _retry?: boolean }) | undefined

    // 非 401 或无原始请求配置或已重试过：直接转换为 RequestError 抛出
    if (error.response?.status !== 401 || !originalRequest || originalRequest._retry) {
      return Promise.reject(toRequestError(error))
    }

    originalRequest._retry = true
    try {
      const newToken = await handle401(error.response.status, error.response.data)
      originalRequest.headers!.Authorization = `Bearer ${newToken}`
      return http(originalRequest)
    } catch (err) {
      return Promise.reject(err instanceof RequestError ? err : toRequestError(error))
    }
  },
)

/** 将 AxiosError 转换为 RequestError，保持统一的错误形态 */
function toRequestError(error: AxiosError): RequestError {
  if (error.response) {
    const { code, message } = extractErrorInfo(error.response.status, error.response.data)
    return new RequestError(error.response.status, message, code)
  }
  // 网络错误 / 超时
  return new RequestError(0, error.message || '网络请求失败')
}

/**
 * 统一请求方法：自动处理 baseURL、Token、401 刷新，并直接返回解析后的数据。
 *
 * @param config axios 请求配置（url 相对于 baseURL，如 '/agent/threads'）
 * @returns 后端返回的响应体数据（已自动 JSON 解析）
 * @throws RequestError 请求失败时抛出
 */
export async function request<T = any>(config: AxiosRequestConfig): Promise<T> {
  try {
    const resp = await http.request<T>(config)
    return resp.data
  } catch (err) {
    // 拦截器已将可恢复的 401 处理完毕；这里捕获的是最终失败
    if (err instanceof RequestError) throw err
    throw toRequestError(err as AxiosError)
  }
}
