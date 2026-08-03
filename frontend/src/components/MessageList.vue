<script setup lang="ts">
import { computed, nextTick, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import type { ChatMessage } from '@/types/message'
import MessageBubble from './MessageBubble.vue'
import ToolApprovalCard from './ToolApprovalCard.vue'

const props = defineProps<{
  messages: ChatMessage[]
  /** 是否正在加载历史消息 */
  loadingHistory?: boolean
}>()

const emit = defineEmits<{
  approve: [indices: number[]]
}>()

const scrollRef = ref<HTMLDivElement | null>(null)
const isAtBottom = ref(true)

const BOTTOM_THRESHOLD = 60

// 当前待审批的消息（取最后一条 pendingApproval）
const pendingMessage = computed<ChatMessage | undefined>(() =>
  [...props.messages].reverse().find((m) => m.pendingApproval),
)

function checkAtBottom() {
  const el = scrollRef.value
  if (!el) return true
  const distance = el.scrollHeight - el.scrollTop - el.clientHeight
  return distance < BOTTOM_THRESHOLD
}

function handleScroll() {
  isAtBottom.value = checkAtBottom()
}

onMounted(() => {
  const el = scrollRef.value
  if (el) {
    el.addEventListener('scroll', handleScroll, { passive: true })
    isAtBottom.value = checkAtBottom()
  }
})

onBeforeUnmount(() => {
  const el = scrollRef.value
  if (el) {
    el.removeEventListener('scroll', handleScroll)
  }
})

// 消息变化时自动滚到底部
// 条件：1. 没有 pendingApproval（避免干扰用户阅读审批内容）
//      2. 用户当前在底部（用户向上滚动看历史时，不强制拉回）
watch(
  () => props.messages.map((m) => `${m.id}:${m.content.length}:${m.reasoning?.length ?? 0}`).join('|'),
  async () => {
    if (pendingMessage.value) return
    if (!isAtBottom.value) return
    await nextTick()
    const el = scrollRef.value
    if (el) el.scrollTop = el.scrollHeight
  },
)
</script>

<template>
  <div ref="scrollRef" class="scanlines flex-1 min-w-0 overflow-y-auto px-4 py-5">
    <div class="mx-auto flex max-w-[760px] min-w-0 flex-col gap-4">
      <!-- 加载历史中 -->
      <div
        v-if="loadingHistory"
        class="mt-20 flex flex-col items-center gap-3 text-center"
      >
        <div class="h-10 w-10 animate-breathe rounded-full border border-signal-amber/40 bg-signal-amber/5" />
        <p class="font-mono text-xs tracking-[0.2em] text-console-muted">
          LOADING HISTORY...
        </p>
      </div>

      <!-- 空状态：ChatGPT 式欢迎页 -->
      <div
        v-else-if="messages.length === 0"
        class="mt-32 flex flex-col items-center gap-4 text-center"
      >
        <div class="flex h-14 w-14 items-center justify-center rounded-full border border-signal-amber/40 bg-signal-amber/5">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" class="h-7 w-7 text-signal-amber">
            <path d="M12 2L2 7l10 5 10-5-10-5z"/>
            <path d="M2 17l10 5 10-5"/>
            <path d="M2 12l10 5 10-5"/>
          </svg>
        </div>
        <h1 class="font-mono text-2xl font-semibold tracking-wide text-black">
          有什么可以帮你？
        </h1>
        <p class="font-mono text-xs tracking-[0.18em] text-console-muted">
          输入消息开始对话
        </p>
      </div>

      <template v-for="m in messages" :key="m.id">
        <!-- 待确认时：先显示已输出的消息内容，再显示确认卡片 -->
        <MessageBubble v-if="!m.pendingApproval || m.content" :message="m" />
      </template>

      <!-- 工具确认卡片：sticky 固定在视口底部，无需滚动即可操作 -->
      <ToolApprovalCard
        v-if="messages.some((m) => m.pendingApproval)"
        :tools="pendingMessage?.tools || []"
        class="sticky bottom-0 z-10"
        @approve="(indices) => emit('approve', indices)"
      />
    </div>
  </div>
</template>
