import { createRouter, createWebHistory } from 'vue-router'
import ChatPage from '@/pages/ChatPage.vue'
import LoginPage from '@/pages/LoginPage.vue'
import { useAuth } from '@/stores/auth'

const routes = [
  {
    path: '/login',
    name: 'login',
    component: LoginPage,
    meta: { requiresAuth: false },
  },
  {
    path: '/',
    name: 'chat',
    component: ChatPage,
    meta: { requiresAuth: true },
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
    next({ name: 'chat' })
  } else {
    next()
  }
})

export default router
