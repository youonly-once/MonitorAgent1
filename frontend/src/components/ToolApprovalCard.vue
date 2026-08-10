<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { PendingTool } from '@/types/message'

const props = defineProps<{
  tools: PendingTool[]
}>()

const emit = defineEmits<{
  approve: [indices: number[]]
}>()

const selectedIndices = ref<Set<number>>(new Set())

watch(
  () => props.tools,
  (tools) => {
    selectedIndices.value = new Set(tools.map((t) => t.index))
  },
  { immediate: true },
)

const allSelected = computed(() => {
  return props.tools.length > 0 && props.tools.every((t) => selectedIndices.value.has(t.index))
})

function toggleAll() {
  if (allSelected.value) {
    selectedIndices.value = new Set()
  } else {
    selectedIndices.value = new Set(props.tools.map((t) => t.index))
  }
}

function toggleTool(index: number) {
  const next = new Set(selectedIndices.value)
  if (next.has(index)) {
    next.delete(index)
  } else {
    next.add(index)
  }
  selectedIndices.value = next
}

function prettyArgs(args: Record<string, any>): string {
  try {
    return JSON.stringify(args, null, 2)
  } catch {
    return String(args)
  }
}

const busy = defineModel<boolean>('busy', { default: false })

function handleApprove() {
  emit('approve', Array.from(selectedIndices.value))
}

function handleReject() {
  emit('approve', [])
}
</script>

<template>
  <div class="flex w-full animate-card-in justify-center">
    <div
      class="scanlines w-full max-w-[92%] rounded border border-signal-amber/60 bg-console-panel/95 px-4 py-3 shadow-[0_0_24px_rgba(217,119,6,0.1)] sm:max-w-[80%]"
    >
      <!-- 头部 -->
      <div class="mb-2 flex items-center justify-between">
        <div class="flex items-center gap-2">
          <span class="h-1.5 w-1.5 animate-breathe rounded-full bg-signal-warn" />
          <span class="font-mono text-[10px] tracking-[0.2em] text-signal-amber">
            工具调用 · 需要确认
          </span>
        </div>
        <span class="font-mono text-[10px] text-console-muted">已中断</span>
      </div>

      <!-- 全选/全不选 -->
      <div class="mb-2 flex items-center justify-between">
        <span class="font-mono text-[10px] text-console-muted">
          {{ tools.length }} 个工具待确认
        </span>
        <button
          type="button"
          class="font-mono text-[10px] tracking-wider text-signal-cyan transition hover:text-signal-cyan/80"
          @click="toggleAll"
        >
          [ {{ allSelected ? '取消全选' : '全选' }} ]
        </button>
      </div>

      <!-- 工具列表 -->
      <div class="mb-3 flex flex-col gap-2 max-h-64 overflow-y-auto">
        <div
          v-for="tool in tools"
          :key="tool.index"
          class="rounded border border-console-border bg-gray-50/50 p-2"
          :class="{ 'border-signal-ok/40 bg-signal-ok/5': selectedIndices.has(tool.index) }"
        >
          <div class="flex items-start gap-2">
            <input
              type="checkbox"
              :checked="selectedIndices.has(tool.index)"
              class="mt-0.5 h-3.5 w-3.5 accent-signal-ok cursor-pointer"
              @change="toggleTool(tool.index)"
            />
            <div class="flex-1 min-w-0">
              <div class="mb-1 flex items-center gap-2">
                <span class="font-mono text-[10px] text-console-muted">#{{ tool.index }}</span>
                <code v-if="tool.name" class="truncate text-sm font-bold text-signal-amber">{{ tool.name }}</code>
                <code v-else class="font-mono text-sm font-bold text-signal-amber truncate">{{ tool.description }}</code>
              </div>
              <div v-if="tool.description" class="mb-1">
                <span class="font-mono text-[10px] text-console-muted">{{ tool.description }}</span>
              </div>
              <details>
                <summary class="cursor-pointer font-mono text-[10px] tracking-wider text-console-muted hover:text-signal-cyan">
                  [参数]
                </summary>
                <pre class="mt-1 overflow-x-auto rounded border border-console-border bg-gray-50 p-2 font-mono text-xs text-signal-cyan">{{ prettyArgs(tool.args) }}</pre>
              </details>
            </div>
          </div>
        </div>
      </div>

      <!-- 操作按钮 -->
      <div class="flex items-center gap-2">
        <button
          type="button"
          :disabled="busy || selectedIndices.size === 0"
          class="flex-1 border border-signal-ok/60 bg-signal-ok/10 px-3 py-1.5 font-mono text-xs tracking-wider text-signal-ok transition hover:bg-signal-ok/20 hover:shadow-[0_0_16px_rgba(22,163,74,0.25)] disabled:opacity-40"
          @click="handleApprove"
        >
          [ 确认执行 {{ selectedIndices.size > 0 ? `(${selectedIndices.size})` : '' }} ]
        </button>
        <button
          type="button"
          :disabled="busy"
          class="flex-1 border border-signal-err/60 bg-signal-err/10 px-3 py-1.5 font-mono text-xs tracking-wider text-signal-err transition hover:bg-signal-err/20 hover:shadow-[0_0_16px_rgba(220,38,38,0.25)] disabled:opacity-40"
          @click="handleReject"
        >
          [ 全部拒绝 ]
        </button>
      </div>
    </div>
  </div>
</template>
