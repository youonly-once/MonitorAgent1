<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  toolName: string
  toolArgs: string
  rawText?: string
}>()

const emit = defineEmits<{
  approve: []
  reject: []
}>()

// 尝试格式化 JSON，失败则原样返回
const prettyArgs = computed(() => {
  try {
    return JSON.stringify(JSON.parse(props.toolArgs), null, 2)
  } catch {
    return props.toolArgs
  }
})

const busy = defineModel<boolean>('busy', { default: false })
</script>

<template>
  <div class="flex w-full animate-card-in justify-center">
    <div
      class="scanlines w-full max-w-[92%] rounded border border-signal-amber/60 bg-console-panel/90 px-4 py-3 shadow-[0_0_24px_rgba(255,176,0,0.08)] sm:max-w-[80%]"
    >
      <!-- 头部 -->
      <div class="mb-2 flex items-center justify-between">
        <div class="flex items-center gap-2">
          <span class="h-1.5 w-1.5 animate-breathe rounded-full bg-signal-warn" />
          <span class="font-mono text-[10px] tracking-[0.2em] text-signal-amber">
            TOOL CALL · APPROVAL REQUIRED
          </span>
        </div>
        <span class="font-mono text-[10px] text-console-muted">interrupt</span>
      </div>

      <!-- 工具名 -->
      <div class="mb-1.5 flex items-center gap-2">
        <span class="font-mono text-[10px] text-console-muted">name:</span>
        <code class="font-mono text-sm font-bold text-signal-amber">{{ toolName }}</code>
      </div>

      <!-- 参数 -->
      <div class="mb-3">
        <div class="mb-1 font-mono text-[10px] text-console-muted">args:</div>
        <pre class="overflow-x-auto rounded border border-console-border bg-console-bg/80 p-2.5 font-mono text-xs text-signal-cyan">{{ prettyArgs }}</pre>
      </div>

      <!-- 原始提示（可折叠） -->
      <details v-if="rawText" class="mb-3 text-console-muted">
        <summary class="cursor-pointer font-mono text-[10px] tracking-wider hover:text-signal-cyan">
          [raw prompt]
        </summary>
        <div class="mt-1 whitespace-pre-wrap break-words font-mono text-[10px]">{{ rawText }}</div>
      </details>

      <!-- 操作按钮 -->
      <div class="flex items-center gap-2">
        <button
          type="button"
          :disabled="busy"
          class="flex-1 border border-signal-ok/60 bg-signal-ok/10 px-3 py-1.5 font-mono text-xs tracking-wider text-signal-ok transition hover:bg-signal-ok/25 hover:shadow-[0_0_16px_rgba(123,216,143,0.3)] disabled:opacity-40"
          @click="emit('approve')"
        >
          [ APPROVE ]
        </button>
        <button
          type="button"
          :disabled="busy"
          class="flex-1 border border-signal-err/60 bg-signal-err/10 px-3 py-1.5 font-mono text-xs tracking-wider text-signal-err transition hover:bg-signal-err/25 hover:shadow-[0_0_16px_rgba(255,95,86,0.3)] disabled:opacity-40"
          @click="emit('reject')"
        >
          [ REJECT ]
        </button>
      </div>
    </div>
  </div>
</template>
