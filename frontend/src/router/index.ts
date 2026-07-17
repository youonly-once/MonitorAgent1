import { createRouter, createWebHistory } from 'vue-router'
import ChatPage from '@/pages/ChatPage.vue'

// 单页应用：仅一个对话页
const routes = [
  {
    path: '/',
    name: 'chat',
    component: ChatPage,
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

export default router
