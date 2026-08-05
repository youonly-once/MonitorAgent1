import { createRouter, createWebHistory } from 'vue-router'
import type { RouteRecordRaw } from 'vue-router'
import ChatLayout from '@/pages/ChatLayout.vue'
import ChatPage from '@/pages/ChatPage.vue'
import LoginPage from '@/pages/LoginPage.vue'
import { useAuth } from '@/stores/auth'

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'login',
    component: LoginPage,
    meta: { requiresAuth: false },
  },
  {
    path: '/chat',
    component: ChatLayout,
    meta: { requiresAuth: true },
    children: [
      {
        path: '',
        name: 'chat-new',
        component: ChatPage,
      },
      {
        path: ':threadId',
        name: 'chat-thread',
        component: ChatPage,
      },
    ],
  },
  // 兼容旧路径：根路径重定向到 /chat
  {
    path: '/',
    redirect: '/chat',
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach((to, _from, next) => {
  const { state } = useAuth()
  const requiresAuth = to.meta.requiresAuth !== false

  if (requiresAuth && !state.isAuthenticated) {
    next({ name: 'login' })
  } else if (to.name === 'login' && state.isAuthenticated) {
    next({ name: 'chat-new' })
  } else {
    next()
  }
})

export default router
