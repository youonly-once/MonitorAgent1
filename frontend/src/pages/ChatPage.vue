<script setup lang="ts">
import { reactive, computed, ref, watch, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import InputBox from '@/components/InputBox.vue'
import MessageList from '@/components/MessageList.vue'
import StatusBar from '@/components/StatusBar.vue'
import { parseInterrupt, resumeChat, streamChat } from '@/api/agent'
import { getThreadMessages } from '@/api/threads'
import { useThreads } from '@/composables/useThreads'
import { useAuth } from '@/stores/auth'
import type { ChatMessage, ConnStatus } from '@/types/message'

const route = useRoute()
const router = useRouter()
const { state } = useAuth()
const { prependThread } = useThreads()

const messages = ref<ChatMessage[]>([])
const status = ref<ConnStatus>('idle')
const loadingHistory = ref(false)

// 当前会话 ID（从路由参数取）
const threadId = computed(() => route.params.threadId as string | undefined)

let abortCtrl: AbortController | null = null

function genId(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
}

/** 路由变化时加载历史会话消息 */
async function loadHistory(tid: string) {
  loadingHistory.value = true
  status.value = 'idle'
  messages.value = []
  abortCtrl = null
  try {
    const history = await getThreadMessages(tid)
    messages.value = history
  } catch (err) {
    console.error('加载历史消息失败：', err)
  } finally {
    loadingHistory.value = false
  }
}

onMounted(() => {
  if (threadId.value) {
    loadHistory(threadId.value)
  }
})

// 监听路由参数变化（侧边栏切换会话时）
watch(
  () => route.params.threadId,
  (newTid, oldTid) => {
    if (newTid === oldTid) return
    // 取消正在进行的流
    if (abortCtrl) {
      abortCtrl.abort()
      abortCtrl = null
    }
    if (newTid) {
      loadHistory(newTid as string)
    } else {
      // 进入新会话页：清空消息
      messages.value = []
      status.value = 'idle'
    }
  },
)

/** 发送一条新消息 */
async function handleSend(text: string) {
  // 用户消息
  messages.value.push({
    id: genId(),
    role: 'user',
    content: text,
  })

  // 占位 AI 消息，流式追加
  // 必须用 reactive 包装：push 进响应式数组后，闭包里持有的仍是响应式代理，
  // 这样 aiMsg.content += chunk 才会触发 set trap → 界面逐字重绘
  const aiMsg = reactive<ChatMessage>({
    id: genId(),
    role: 'ai',
    content: '',
    streaming: true,
  })
  messages.value.push(aiMsg)

  status.value = 'streaming'
  abortCtrl = new AbortController()

  await streamChat(
    text,
    {
      onChunk: (chunk) => {
        aiMsg.content += chunk
      },
      onThreadCreated: (thread) => {
        // 新会话首次创建后：替换 URL（不留浏览历史）+ 通知 sidebar
        router.replace({ name: 'chat-thread', params: { threadId: thread.id } })
        prependThread(thread)
      },
      onInterrupt: (rawText) => {
        aiMsg.streaming = false
        const parsed = parseInterrupt(rawText || aiMsg.content)
        aiMsg.content = rawText || aiMsg.content
        aiMsg.pendingApproval = true
        aiMsg.toolName = parsed.toolName
        aiMsg.toolArgs = parsed.toolArgs
        status.value = 'awaiting-approval'
      },
      onDone: () => {
        aiMsg.streaming = false
        if (!aiMsg.content) {
          const idx = messages.value.indexOf(aiMsg)
          if (idx !== -1) messages.value.splice(idx, 1)
        }
        status.value = 'idle'
      },
      onError: (err) => {
        aiMsg.streaming = false
        aiMsg.isError = true
        aiMsg.content = `连接失败：${err.message}`
        status.value = 'error'
      },
    },
    abortCtrl.signal,
    threadId.value,
  )
}

/** 用户点击批准 / 拒绝 */
async function handleResume(approved: boolean) {
  const pending = [...messages.value].reverse().find((m) => m.pendingApproval)
  if (!pending) return
  if (!threadId.value) {
    console.error('恢复流程需要 thread_id')
    return
  }

  const prevContent = pending.content
  pending.pendingApproval = false
  pending.content = prevContent + '\n\n' + (approved
    ? `✅ 已批准执行：${pending.toolName}`
    : `❌ 已拒绝执行：${pending.toolName}`)

  messages.value.push({
    id: genId(),
    role: 'system',
    content: approved ? '→ RESUMING WITH APPROVAL' : '→ RESUMING WITH REJECTION',
  })

  const aiMsg = reactive<ChatMessage>({
    id: genId(),
    role: 'ai',
    content: '',
    streaming: true,
  })
  messages.value.push(aiMsg)

  status.value = 'streaming'
  abortCtrl = new AbortController()

  await resumeChat(
    approved,
    {
      onChunk: (chunk) => {
        aiMsg.content += chunk
      },
      onInterrupt: (rawText) => {
        aiMsg.streaming = false
        const parsed = parseInterrupt(rawText || aiMsg.content)
        aiMsg.content = rawText || aiMsg.content
        aiMsg.pendingApproval = true
        aiMsg.toolName = parsed.toolName
        aiMsg.toolArgs = parsed.toolArgs
        status.value = 'awaiting-approval'
      },
      onDone: () => {
        aiMsg.streaming = false
        if (!aiMsg.content) {
          const idx = messages.value.indexOf(aiMsg)
          if (idx !== -1) messages.value.splice(idx, 1)
        }
        status.value = 'idle'
      },
      onError: (err) => {
        aiMsg.streaming = false
        aiMsg.isError = true
        aiMsg.content = `恢复失败：${err.message}`
        status.value = 'error'
      },
    },
    abortCtrl.signal,
    threadId.value,
  )
}
</script>

<template>
  <div class="flex h-full flex-col bg-console-bg">
    <StatusBar :status="status" />
    <MessageList
      :messages="messages"
      :loading-history="loadingHistory"
      @approve="handleResume(true)"
      @reject="handleResume(false)"
    />
    <InputBox :disabled="status === 'streaming' || status === 'awaiting-approval' || loadingHistory" @send="handleSend" />
  </div>
</template>
