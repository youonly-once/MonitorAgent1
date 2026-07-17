<script setup lang="ts">
import { computed } from 'vue'
import type { ChatMessage } from '@/types/message'

const props = defineProps<{
  message: ChatMessage
}>()

const isUser = computed(() => props.message.role === 'user')
const isAi = computed(() => props.message.role === 'ai')
const isSystem = computed(() => props.message.role === 'system')

const wrapperClass = computed(() => {
  if (isUser.value) return 'justify-end'
  if (isSystem.value) return 'justify-center'
  return 'justify-start'
})

const bubbleClass = computed(() => {
  if (isUser.value) {
    return 'border-signal-cyan/50 bg-signal-cyan/10 text-signal-cyan'
  }
  if (isSystem.value) {
    return 'border-console-border bg-console-panel/60 text-console-muted text-xs'
  }
  if (props.message.isError) {
    return 'border-signal-err/50 bg-signal-err/10 text-signal-err'
  }
  return 'border-signal-amber/40 bg-console-panel text-gray-100'
})

const roleLabel = computed(() => {
  if (isUser.value) return 'USER'
  if (isAi.value) return 'AGENT'
  if (isSystem.value) return 'SYS'
  return 'TOOL'
})
</script>

<template>
  <div class="flex w-full animate-card-in" :class="wrapperClass">
    <!-- 居中胶囊：系统消息 -->
    <div
      v-if="isSystem"
      class="inline-block rounded-full border px-3 py-1 font-mono text-[10px] tracking-wider"
      :class="bubbleClass"
    >
      {{ message.content }}
    </div>

    <!-- 用户 / AI 气泡 -->
    <div
      v-else
      class="flex max-w-[88%] flex-col gap-1 sm:max-w-[76%]"
      :class="isUser ? 'items-end' : 'items-start'"
    >
      <span class="font-mono text-[10px] tracking-[0.18em] text-console-muted">
        {{ roleLabel }}
      </span>
      <div
        class="whitespace-pre-wrap break-words rounded border px-3.5 py-2.5 text-sm leading-relaxed"
        :class="bubbleClass"
      >
        <span>{{ message.content }}</span>
        <span
          v-if="message.streaming"
          class="terminal-cursor"
        />
      </div>
    </div>
  </div>
</template>
