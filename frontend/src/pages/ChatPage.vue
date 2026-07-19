<script setup lang="ts">
import { reactive, computed, ref } from 'vue'
import InputBox from '@/components/InputBox.vue'
import MessageList from '@/components/MessageList.vue'
import StatusBar from '@/components/StatusBar.vue'
import { parseInterrupt, resumeChat, streamChat } from '@/api/agent'
import { useAuth } from '@/stores/auth'
import type { ChatMessage, ConnStatus } from '@/types/message'

const { state } = useAuth()

const messages = ref<ChatMessage[]>([])
const status = ref<ConnStatus>('idle')

const threadId = computed(() => state.user?.id?.slice(0, 8) || '?')

let abortCtrl: AbortController | null = null

function genId(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
}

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
      onInterrupt: (rawText) => {
        // 流提前结束且未收到 [DONE] → 中断
        aiMsg.streaming = false
        // 把 AI 占位消息的空内容清掉，改为中断卡片
        const parsed = parseInterrupt(rawText || aiMsg.content)
        aiMsg.content = rawText || aiMsg.content
        aiMsg.pendingApproval = true
        aiMsg.toolName = parsed.toolName
        aiMsg.toolArgs = parsed.toolArgs
        status.value = 'awaiting-approval'
      },
      onDone: () => {
        aiMsg.streaming = false
        // 若没有实际内容，则移除占位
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
  )
}

/** 用户点击批准 / 拒绝 */
async function handleResume(approved: boolean) {
  // 找到最后一个 pendingApproval 的消息，标记为已处理
  const pending = [...messages.value].reverse().find((m) => m.pendingApproval)
  if (!pending) return

  const prevContent = pending.content
  pending.pendingApproval = false
  pending.content = prevContent + '\n\n' + (approved
    ? `✅ 已批准执行：${pending.toolName}`
    : `❌ 已拒绝执行：${pending.toolName}`)

  // 新建一条系统消息
  messages.value.push({
    id: genId(),
    role: 'system',
    content: approved ? '→ RESUMING WITH APPROVAL' : '→ RESUMING WITH REJECTION',
  })

  // 占位 AI 消息（reactive 包装，保证流式追加触发重绘）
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
  )
}
</script>

<template>
  <div class="flex h-full flex-col bg-console-bg">
    <StatusBar :status="status" :thread-id="threadId" />
    <MessageList
      :messages="messages"
      @approve="handleResume(true)"
      @reject="handleResume(false)"
    />
    <InputBox :disabled="status === 'streaming' || status === 'awaiting-approval'" @send="handleSend" />
  </div>
</template>
