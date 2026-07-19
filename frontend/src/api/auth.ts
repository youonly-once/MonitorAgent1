// 认证相关 API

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
  const resp = await fetch('/auth/login', {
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
  const resp = await fetch('/auth/refresh', {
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
  const resp = await fetch('/auth/me', {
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
  const resp = await fetch('/auth/logout', {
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
