<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import type { ChatMessage } from '@/types/message'
import MessageBubble from './MessageBubble.vue'
import ToolApprovalCard from './ToolApprovalCard.vue'

const props = defineProps<{
  messages: ChatMessage[]
}>()

const scrollRef = ref<HTMLDivElement | null>(null)

// 消息变化时自动滚到底部
watch(
  () => props.messages.map((m) => `${m.id}:${m.content.length}`).join('|'),
  async () => {
    await nextTick()
    const el = scrollRef.value
    if (el) el.scrollTop = el.scrollHeight
  },
)
</script>

<template>
  <div ref="scrollRef" class="scanlines flex-1 overflow-y-auto px-4 py-5">
    <div class="mx-auto flex max-w-[760px] flex-col gap-4">
      <!-- 空状态 -->
      <div
        v-if="messages.length === 0"
        class="mt-20 flex flex-col items-center gap-3 text-center"
      >
        <div class="h-12 w-12 animate-breathe rounded-full border border-signal-amber/40 bg-signal-amber/5" />
        <p class="font-mono text-xs tracking-[0.2em] text-console-muted">
          AGENT READY · INPUT A QUERY TO BEGIN
        </p>
      </div>

      <template v-for="m in messages" :key="m.id">
        <!-- 待确认时：先显示已输出的消息内容，再显示确认卡片 -->
        <MessageBubble v-if="!m.pendingApproval || m.content" :message="m" />
        <ToolApprovalCard
          v-if="m.pendingApproval"
          :tool-name="m.toolName || '未知工具'"
          :tool-args="m.toolArgs || ''"
          @approve="$emit('approve')"
          @reject="$emit('reject')"
        />
      </template>
    </div>
  </div>
</template>
