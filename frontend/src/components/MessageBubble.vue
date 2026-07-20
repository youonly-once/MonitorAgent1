<script setup lang="ts">
import { computed } from 'vue'
import type { ChatMessage } from '@/types/message'
import { renderMarkdown } from '@/utils/markdown'

const props = defineProps<{
  message: ChatMessage
}>()

const isUser = computed(() => props.message.role === 'user')
const isAi = computed(() => props.message.role === 'ai')
const isSystem = computed(() => props.message.role === 'system')

const wrapperClass = computed(() => {
  // 系统消息居中
  if (isSystem.value) return 'justify-center'
  // AI 和用户消息共享同一个容器宽度，气泡在容器内左/右对齐
  return ''
})

const bubbleClass = computed(() => {
  if (isUser.value) {
    return 'border-signal-cyan/50 bg-white text-signal-cyan'
  }
  if (isSystem.value) {
    return 'border-console-border bg-console-panel/60 text-console-muted text-xs'
  }
  if (props.message.isError) {
    return 'border-signal-err/50 bg-signal-err/10 text-signal-err'
  }
  return 'bg-console-bg text-black'
})

const roleLabel = computed(() => {
  if (isUser.value) return 'USER'
  if (isAi.value) return 'AGENT'
  if (isSystem.value) return 'SYS'
  return 'TOOL'
})

const renderedHtml = computed(() => {
  if (!isAi.value || !props.message.content) return ''
  return renderMarkdown(props.message.content, props.message.streaming)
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
      class="flex w-[92%] flex-col gap-1"
      :class="isUser ? 'items-end' : 'items-start'"
    >
      <span class="font-mono text-[10px] tracking-[0.18em] text-console-muted"
            :class="isUser ? 'self-end' : 'self-start'">
        {{ roleLabel }}
      </span>
      <div
        class="max-w-full break-words px-3.5 py-2 text-sm leading-snug"
        :class="[
          bubbleClass,
          isAi ? 'markdown-body' : 'whitespace-pre-wrap rounded border',
        ]"
      >
        <template v-if="isAi && message.content">
          <div v-html="renderedHtml" />
        </template>
        <template v-else>
          <span>{{ message.content }}</span>
        </template>
        <span
          v-if="message.streaming"
          class="terminal-cursor"
        />
      </div>
    </div>
  </div>
</template>

<style scoped>
/* Markdown 渲染样式 —— 浅色主题 */
.markdown-body :deep(h1),
.markdown-body :deep(h2),
.markdown-body :deep(h3),
.markdown-body :deep(h4),
.markdown-body :deep(h5),
.markdown-body :deep(h6) {
  margin: 0.75em 0 0.5em;
  font-weight: 600;
  line-height: 1.3;
  color: #0e7490;
  font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace;
  border-left: 3px solid #0891b2;
  padding-left: 0.6em;
}

.markdown-body :deep(h1) { font-size: 1.25rem; }
.markdown-body :deep(h2) { font-size: 1.1rem; }
.markdown-body :deep(h3) { font-size: 1rem; }
.markdown-body :deep(h4),
.markdown-body :deep(h5),
.markdown-body :deep(h6) { font-size: 0.95rem; color: #155e75; }

.markdown-body :deep(p) {
  margin: 0;
  line-height: 1.6;
}

.markdown-body :deep(p + p) {
  margin-top: 0.5em;
}

.markdown-body :deep(a) {
  color: #0e7490;
  text-decoration: underline;
  text-underline-offset: 3px;
  text-decoration-color: rgba(8, 145, 178, 0.4);
  transition: all 0.2s;
}

.markdown-body :deep(a:hover) {
  color: #155e75;
  text-decoration-color: #0891b2;
}

.markdown-body :deep(strong) {
  color: #b45309;
  font-weight: 600;
}

.markdown-body :deep(em) {
  color: #0e7490;
  font-style: italic;
}

.markdown-body :deep(code) {
  font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.85em;
  background: #fef3c7;
  color: #92400e;
  padding: 0.15em 0.4em;
  border-radius: 4px;
  border: 1px solid #fde68a;
}

.markdown-body :deep(pre) {
  margin: 0.75em 0;
  padding: 0.85em 1em;
  background: #f8fafc;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  overflow-x: auto;
  font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.85rem;
  line-height: 1.55;
}

.markdown-body :deep(pre code) {
  background: transparent;
  border: none;
  padding: 0;
  color: #0f766e;
  font-size: inherit;
}

.markdown-body :deep(blockquote) {
  margin: 0.6em 0;
  padding: 0.4em 1em;
  border-left: 3px solid #0891b2;
  background: #f0f9ff;
  color: #475569;
  font-style: italic;
  border-radius: 0 4px 4px 0;
}

.markdown-body :deep(ul),
.markdown-body :deep(ol) {
  margin: 0.5em 0;
  padding-left: 1.5em;
  line-height: 1.5;
}

.markdown-body :deep(ul) {
  list-style: none;
  padding-left: 1em;
}

.markdown-body :deep(ul > li) {
  position: relative;
  padding-left: 1.2em;
}

.markdown-body :deep(ul > li::before) {
  content: '▸';
  position: absolute;
  left: 0;
  color: #0891b2;
  font-size: 0.9em;
}

.markdown-body :deep(ol > li) {
  list-style: decimal;
}

.markdown-body :deep(hr) {
  margin: 1em 0;
  border: none;
  border-top: 1px dashed #cbd5e1;
}

.markdown-body :deep(table) {
  width: 100%;
  margin: 0.75em 0;
  border-collapse: collapse;
  font-size: 0.9em;
  font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace;
}

.markdown-body :deep(th),
.markdown-body :deep(td) {
  border: 1px solid #e5e7eb;
  padding: 0.4em 0.7em;
  text-align: left;
}

.markdown-body :deep(th) {
  background: #f0f9ff;
  color: #0e7490;
  font-weight: 600;
}

.markdown-body :deep(tr:nth-child(even) td) {
  background: #f9fafb;
}

.markdown-body :deep(img) {
  max-width: 100%;
  border-radius: 4px;
  border: 1px solid #e5e7eb;
}

.markdown-body :deep(details) {
  margin: 0.5em 0;
  padding: 0.5em 0.8em;
  border: 1px solid #e5e7eb;
  border-radius: 4px;
  background: #f9fafb;
}

.markdown-body :deep(summary) {
  cursor: pointer;
  color: #0e7490;
  font-weight: 500;
}
</style>
