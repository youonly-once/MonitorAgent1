// 全局认证状态管理
// 使用 Vue 3 reactive + localStorage，轻量无依赖

import { reactive, watch } from 'vue'
import { login as apiLogin, refreshToken as apiRefresh, getCurrentUser, logout as apiLogout } from '@/api/auth'
import type { UserResponse } from '@/api/auth'

const TOKEN_KEY = 'iot_agent_access_token'
const REFRESH_KEY = 'iot_agent_refresh_token'
const USER_KEY = 'iot_agent_user'
const CUSTOM_MODE_KEY = 'iot_agent_custom_mode'

interface AuthState {
  accessToken: string
  refreshToken: string
  user: UserResponse | null
  isAuthenticated: boolean
  loading: boolean
  customMode: boolean
}

const state = reactive<AuthState>({
  accessToken: localStorage.getItem(TOKEN_KEY) || '',
  refreshToken: localStorage.getItem(REFRESH_KEY) || '',
  user: (() => {
    const raw = localStorage.getItem(USER_KEY)
    return raw ? JSON.parse(raw) : null
  })(),
  isAuthenticated: !!localStorage.getItem(TOKEN_KEY),
  loading: false,
  customMode: (() => {
    const stored = localStorage.getItem(CUSTOM_MODE_KEY)
    if (stored !== null) return stored === 'true'
    const raw = localStorage.getItem(USER_KEY)
    if (raw) {
      try {
        const user: UserResponse = JSON.parse(raw)
        return user.role === 'admin'
      } catch {
        return false
      }
    }
    return false
  })(),
})

watch(
  () => state.accessToken,
  (val) => {
    if (val) localStorage.setItem(TOKEN_KEY, val)
    else localStorage.removeItem(TOKEN_KEY)
  },
)

watch(
  () => state.refreshToken,
  (val) => {
    if (val) localStorage.setItem(REFRESH_KEY, val)
    else localStorage.removeItem(REFRESH_KEY)
  },
)

watch(
  () => state.user,
  (val) => {
    if (val) localStorage.setItem(USER_KEY, JSON.stringify(val))
    else localStorage.removeItem(USER_KEY)
  },
  { deep: true },
)

watch(
  () => state.customMode,
  (val) => {
    localStorage.setItem(CUSTOM_MODE_KEY, String(val))
  },
)

/** 登录 */
export async function login(username: string, password: string) {
  state.loading = true
  try {
    const res = await apiLogin(username, password)
    state.accessToken = res.access_token
    state.refreshToken = res.refresh_token
    state.isAuthenticated = true
    // 获取用户信息
    const user = await getCurrentUser(res.access_token)
    state.user = user
    // 根据角色设置 customMode 默认值（localStorage 无存储时）
    const stored = localStorage.getItem(CUSTOM_MODE_KEY)
    if (stored === null) {
      state.customMode = user.role === 'admin'
    }
    return res
  } finally {
    state.loading = false
  }
}

/** 登出 */
export async function logout() {
  // 先调用后端登出接口（失败不阻塞本地清理）
  if (state.accessToken) {
    try {
      await apiLogout(state.accessToken)
    } catch {
      // 网络错误等，忽略
    }
  }
  state.accessToken = ''
  state.refreshToken = ''
  state.user = null
  state.isAuthenticated = false
  state.customMode = false
}

/** 刷新 access token */
export async function doRefreshToken(): Promise<boolean> {
  if (!state.refreshToken) return false
  try {
    const res = await apiRefresh(state.refreshToken)
    state.accessToken = res.access_token
    state.refreshToken = res.refresh_token
    return true
  } catch {
    logout()
    return false
  }
}

/** 获取当前 access token（自动刷新即将过期的 token） */
export async function getAccessToken(): Promise<string> {
  if (!state.accessToken) return ''
  return state.accessToken
}

/** 切换 customMode */
export function toggleCustomMode(): boolean {
  if (!state.user || state.user.role !== 'admin') {
    state.customMode = false
    return false
  }
  state.customMode = !state.customMode
  return state.customMode
}

export function useAuth() {
  return {
    state,
    login,
    logout,
    doRefreshToken,
    getAccessToken,
    toggleCustomMode,
  }
}
