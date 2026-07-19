// 会话列表状态管理
// 使用 Vue 3 ref + 模块级单例，不引入 Pinia
import { ref } from 'vue'
import { listThreads, deleteThread, type Thread } from '@/api/threads'

// 模块级单例状态——整个应用共享同一份会话列表
const threads = ref<Thread[]>([])
const loading = ref(false)
const loaded = ref(false)  // 是否已加载过一次（避免重复请求）

/** 加载会话列表（仅首次或强制刷新时拉取） */
async function loadThreads(force = false): Promise<void> {
  if (loaded.value && !force) return
  loading.value = true
  try {
    threads.value = await listThreads()
    loaded.value = true
  } finally {
    loading.value = false
  }
}

/** 在列表顶部插入新会话（流式结束后调用） */
function prependThread(thread: Thread): void {
  // 避免重复
  if (threads.value.some((t) => t.id === thread.id)) return
  threads.value = [thread, ...threads.value]
}

/** 删除会话（前端先行，再调后端） */
async function removeThread(threadId: string): Promise<void> {
  await deleteThread(threadId)
  threads.value = threads.value.filter((t) => t.id !== threadId)
}

export function useThreads() {
  return {
    threads,
    loading,
    loaded,
    loadThreads,
    prependThread,
    removeThread,
  }
}
