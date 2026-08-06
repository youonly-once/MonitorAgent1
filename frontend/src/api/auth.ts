// 认证相关 API
//
// 本模块继续使用原生 fetch（不引入 axios http 实例）：
// - 登录、刷新令牌接口本身不需要 Authorization 头
// - 刷新接口失败时若触发 401 拦截器会形成死循环，因此刻意绕过
// - URL 通过 apiUrl() 统一拼接（从 config.ts 导入，避免与 http.ts 形成循环依赖）

import { apiUrl } from './config'

export interface LoginRequest {
  username: string
  password: string
}

export interface TokenResponse {
  access_token: string
  refresh_token: string
  token_type: string
  expires_in: number
}

export interface UserResponse {
  id: string
  username: string
  role: string
  is_active: boolean
  created_at: string
}

export async function login(username: string, password: string): Promise<TokenResponse> {
  const resp = await fetch(apiUrl('/auth/login'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })
  if (!resp.ok) {
    const data = await resp.json().catch(() => ({}))
    throw new Error(data.detail || `登录失败（${resp.status}）`)
  }
  return resp.json()
}

export async function refreshToken(refreshToken: string): Promise<TokenResponse> {
  const resp = await fetch(apiUrl('/auth/refresh'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ refresh_token: refreshToken }),
  })
  if (!resp.ok) {
    throw new Error('刷新令牌失败')
  }
  return resp.json()
}

export async function getCurrentUser(token: string): Promise<UserResponse> {
  const resp = await fetch(apiUrl('/auth/me'), {
    method: 'GET',
    headers: {
      'Authorization': `Bearer ${token}`,
    },
  })
  if (!resp.ok) {
    throw new Error('获取用户信息失败')
  }
  return resp.json()
}

export async function logout(token: string): Promise<void> {
  const resp = await fetch(apiUrl('/auth/logout'), {
    method: 'POST',
    headers: {
      'Authorization': `Bearer ${token}`,
    },
  })
  if (!resp.ok) {
    // 登出接口失败不阻塞前端清理，只打印警告
    console.warn('登出接口调用失败，但本地状态已清除')
  }
}
