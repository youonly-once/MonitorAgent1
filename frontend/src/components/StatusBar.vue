<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import type { ConnStatus } from '@/types/message'
import { useAuth } from '@/stores/auth'

const props = defineProps<{
  status: ConnStatus
}>()

const route = useRoute()
const router = useRouter()
const { state, logout } = useAuth()

const dotColor = computed(() => {
  switch (props.status) {
    case 'streaming':
      return 'bg-signal-amber'
    case 'awaiting-approval':
      return 'bg-signal-warn'
    case 'error':
      return 'bg-signal-err'
    default:
      return 'bg-signal-ok'
  }
})

const statusText = computed(() => {
  switch (props.status) {
    case 'streaming':
      return 'STREAMING'
    case 'awaiting-approval':
      return 'AWAITING APPROVAL'
    case 'error':
      return 'ERROR'
    default:
      return 'AGENT ONLINE'
  }
})

async function handleLogout() {
  await logout()
  router.push('/login')
}

// 显示用 thread_id（从路由参数取，无则显示 '?'）
const threadLabel = computed(() => {
  const tid = route.params.threadId as string | undefined
  return tid ? tid.slice(0, 8) : '?'
})
</script>

<template>
  <header class="scanlines flex items-center justify-between border-b border-console-border bg-console-panel/60 px-4 py-2.5 backdrop-blur">
    <div class="flex items-center gap-3">
      <span
        class="inline-block h-2 w-2 rounded-full animate-breathe"
        :class="dotColor"
      />
      <span class="font-mono text-xs tracking-[0.18em] text-signal-amber">
        {{ statusText }}
      </span>
      <span class="hidden font-mono text-[10px] text-console-muted sm:inline">
        // IoT AGENT CONSOLE v1.0
      </span>
    </div>

    <div class="flex items-center gap-3 font-mono text-[10px] text-console-muted">
      <span class="hidden sm:inline">THREAD:</span>
      <span class="text-signal-cyan">{{ threadLabel }}</span>
      <span class="mx-1 text-console-border">|</span>
      <span class="hidden sm:inline text-signal-ok">{{ state.user?.username }}</span>
      <span class="hidden sm:inline text-console-muted">({{ state.user?.role }})</span>
      <button
        class="logout-btn"
        @click="handleLogout"
        title="退出登录"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/>
          <polyline points="16 17 21 12 16 7"/>
          <line x1="21" y1="12" x2="9" y2="12"/>
        </svg>
      </button>
    </div>
  </header>
</template>

<style scoped>
.logout-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  padding: 0;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 4px;
  color: #6b7280;
  cursor: pointer;
  transition: all 0.2s;
}

.logout-btn:hover {
  color: #f87171;
  border-color: rgba(248, 113, 113, 0.3);
  background: rgba(248, 113, 113, 0.1);
}

.logout-btn svg {
  width: 14px;
  height: 14px;
}
</style>
