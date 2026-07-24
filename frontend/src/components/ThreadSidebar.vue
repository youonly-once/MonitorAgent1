<script setup lang="ts">
import { onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useThreads } from '@/composables/useThreads'

const emit = defineEmits<{
  (e: 'select'): void
}>()

const route = useRoute()
const router = useRouter()
const { threads, loading, loadThreads, removeThread } = useThreads()

onMounted(() => {
  loadThreads()
})

function isActive(id: string): boolean {
  return route.params.threadId === id
}

function newChat() {
  router.push('/chat')
  emit('select')
}

async function selectThread(id: string) {
  if (isActive(id)) return
  router.push(`/chat/${id}`)
  emit('select')
}

async function onDelete(id: string, e: Event) {
  e.stopPropagation()
  if (!confirm('确定删除该会话吗？此操作不可恢复。')) return
  try {
    await removeThread(id)
    // 若删除的是当前会话，跳回新会话页
    if (isActive(id)) router.push('/chat')
  } catch (err) {
    alert((err as Error).message)
  }
}
</script>

<template>
  <aside class="flex h-full w-60 flex-col border-r border-console-border bg-console-panel">
    <!-- 顶部：新建会话 -->
    <div class="border-b border-console-border p-3">
      <button
        type="button"
        class="flex w-full items-center justify-center gap-2 rounded border border-signal-amber/40 bg-signal-amber/5 px-3 py-2 font-mono text-xs tracking-wider text-signal-amber transition hover:bg-signal-amber/15"
        @click="newChat"
      >
        <span>+ 新会话</span>
      </button>
    </div>

    <!-- 会话列表 -->
    <div class="flex-1 overflow-y-auto px-2 py-2">
      <div v-if="loading && threads.length === 0" class="px-2 py-4 text-center font-mono text-[10px] text-console-muted">
        加载中...
      </div>

      <div
        v-else-if="threads.length === 0"
        class="px-2 py-4 text-center font-mono text-[10px] text-console-muted"
      >
        // 暂无会话
      </div>

      <ul v-else class="flex flex-col gap-1">
        <li
          v-for="t in threads"
          :key="t.id"
          class="group relative cursor-pointer rounded-l pl-3 py-2 transition"
          :class="isActive(t.id)
            ? 'bg-gray-100'
            : 'hover:bg-gray-50'"
          @click="selectThread(t.id)"
        >
          <!-- 选中时的左侧竖线指示 -->
          <span
            v-if="isActive(t.id)"
            class="absolute left-0 top-0 bottom-0 w-0.5 bg-signal-amber/60"
          />
          <div class="relative">
          <div class="truncate text-sm text-black">{{ t.title || '新会话' }}</div>
          <div class="mt-1 text-xs text-gray-400">
            {{ t.updated_at ? new Date(t.updated_at).toLocaleString('zh-CN', { hour12: false }) : '' }}
          </div>

          <!-- 删除按钮（hover 显示） -->
          <button
            type="button"
            class="absolute right-2 top-2 hidden h-5 w-5 items-center justify-center rounded text-console-muted hover:bg-signal-err/10 hover:text-signal-err group-hover:flex"
            title="删除会话"
            @click="onDelete(t.id, $event)"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" class="h-3 w-3">
              <polyline points="3 6 5 6 21 6"/>
              <path d="M19 6l-2 14a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2L5 6"/>
              <path d="M10 11v6"/>
              <path d="M14 11v6"/>
            </svg>
          </button>
          </div>
        </li>
      </ul>
    </div>
  </aside>
</template>
