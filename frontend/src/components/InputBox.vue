<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'

const props = defineProps<{
  disabled?: boolean
  isStreaming?: boolean
}>()

const emit = defineEmits<{
  send: [text: string]
  stop: []
}>()

const text = ref('')
const textareaRef = ref<HTMLTextAreaElement | null>(null)

const canSend = computed(() => !props.disabled && text.value.trim().length > 0)

function submit() {
  if (!canSend.value) return
  const t = text.value.trim()
  text.value = ''
  emit('send', t)
}

function stop() {
  emit('stop')
}

function onKeydown(e: KeyboardEvent) {
  // Enter 发送，Shift+Enter 换行
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    submit()
  }
}

// 流式结束（disabled 从 true 变 false）后自动聚焦回输入框
watch(
  () => props.disabled,
  async (newVal, oldVal) => {
    // 只在从「禁用 → 可用」切换时聚焦
    if (oldVal && !newVal) {
      await nextTick()
      textareaRef.value?.focus()
    }
  },
)
</script>

<template>
  <div class="border-t border-console-border bg-console-panel/80 px-4 py-3 backdrop-blur">
    <div class="mx-auto max-w-[760px]">
      <div
        class="flex items-end gap-2 rounded border border-console-border bg-white px-3 py-2 transition focus-within:border-signal-amber/60 focus-within:shadow-[0_0_18px_rgba(217,119,6,0.12)]"
      >
        <!-- 终端提示符 -->
        <span class="select-none pb-1.5 font-mono text-sm text-signal-amber">&gt;</span>

        <textarea
          ref="textareaRef"
          v-model="text"
          rows="1"
          :disabled="disabled"
          placeholder="输入消息，Enter 发送，Shift+Enter 换行"
          class="max-h-40 min-h-[1.5rem] flex-1 resize-none bg-transparent py-1 font-mono text-sm text-black placeholder:text-console-muted/70 focus:outline-none disabled:opacity-50"
          @keydown="onKeydown"
        />

        <button
          v-if="isStreaming"
          type="button"
          class="border border-signal-err/60 bg-signal-err/10 px-4 py-1.5 font-mono text-xs tracking-wider text-signal-err transition hover:bg-signal-err/25 hover:shadow-[0_0_16px_rgba(220,38,38,0.25)]"
          @click="stop"
        >
          [ STOP ]
        </button>
        <button
          type="button"
          :disabled="!canSend"
          class="border border-signal-amber/60 bg-signal-amber/10 px-4 py-1.5 font-mono text-xs tracking-wider text-signal-amber transition hover:bg-signal-amber/25 hover:shadow-[0_0_16px_rgba(217,119,6,0.25)] disabled:cursor-not-allowed disabled:border-console-border disabled:bg-transparent disabled:text-console-muted"
          @click="submit"
        >
          [ SEND ]
        </button>
      </div>

      <div class="mt-1.5 flex items-center justify-between px-1 font-mono text-[10px] text-console-muted/70">
        <span>SOCKET: /agent/chat-stream</span>
        <span>{{ text.length }} chars</span>
      </div>
    </div>
  </div>
</template>
