<script setup lang="ts">
import { computed } from 'vue'
import type { ConnStatus } from '@/types/message'

const props = defineProps<{
  status: ConnStatus
  threadId: string
}>()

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
      <span class="text-signal-cyan">{{ threadId }}</span>
    </div>
  </header>
</template>
