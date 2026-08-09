<script setup lang="ts">
import { reactive, computed, ref, watch, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import InputBox from '@/components/InputBox.vue'
import MessageList from '@/components/MessageList.vue'
import StatusBar from '@/components/StatusBar.vue'
import { resumeChat, stopChat, streamChat } from '@/api/agent'
import { getThreadMessages } from '@/api/threads'
import { useThreads } from '@/composables/useThreads'
import { useModelSelect } from '@/composables/useModelSelect'
import { useAuth } from '@/stores/auth'
import type { ChatMessage, ConnStatus, ToolInterruptData } from '@/types/message'

const route = useRoute()
const router = useRouter()
const { state, toggleCustomMode } = useAuth()
const { prependThread } = useThreads()
const { selectedModel, availableModels, loadModels } = useModelSelect()

const messages = ref<ChatMessage[]>([])
const status = ref<ConnStatus>('idle')
const loadingHistory = ref(false)
const modelMenuOpen = ref(false)

/** 当前选中模型的显示名称 */
const selectedModelName = computed(() => {
  if (!selectedModel.value) return 'Model'
  const model = availableModels.value.find((m) => m.id === selectedModel.value)
  return model ? model.name : selectedModel.value
})

/** 是否为管理员用户 */
const isAdmin = computed(() => state.user?.role === 'admin')

/** custom 模式当前状态（供 UI 绑定） */
const customMode = computed(() => state.customMode)

function selectModel(id: string) {
  selectedModel.value = id
  modelMenuOpen.value = false
}

function handleToggleCustomMode() {
  toggleCustomMode()
}

// 当前会话 ID（从路由参数取）
const threadId = computed(() => route.params.threadId as string | undefined)

let abortCtrl: AbortController | null = null

/**
 * 内部路由切换标志位。
 *
 * 当 onThreadCreated 回调用 router.replace 把新会话的 URL 从 /chat 替换为
 * /chat/{threadId} 时，会触发 route.params.threadId 的 watcher。若不加以区分，
 * watcher 会执行 abortCtrl.abort() 中断正在进行的流，并调用 loadHistory 清空
 * 当前消息列表——导致流式响应（尤其是工具审核中断）无法完整读取。
 *
 * 该标志位在 onThreadCreated 中置为 true，watcher 检测到后跳过 abort/loadHistory
 * 并重置为 false，仅用于同步 URL 与当前会话状态。
 */
let internalThreadSwitch = false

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
  loadModels()
  if (threadId.value) {
    loadHistory(threadId.value)
  }
})

// 监听路由参数变化（侧边栏切换会话时）
watch(
  () => route.params.threadId,
  (newTid, oldTid) => {
    if (newTid === oldTid) return

    // 内部路由切换（onThreadCreated 触发的 router.replace）：仅同步 URL，
    // 不中断当前流、不清空消息。流式响应仍在进行中，由 streamChat 的回调自行处理。
    if (internalThreadSwitch) {
      internalThreadSwitch = false
      return
    }

    // 用户主动切换会话：取消正在进行的流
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

/** 中止当前正在进行的流 */
function abortCurrentStream() {
  if (abortCtrl) {
    abortCtrl.abort()
    abortCtrl = null
    const streamingMsg = [...messages.value].reverse().find((m) => m.role === 'ai' && m.streaming)
    if (streamingMsg) {
      streamingMsg.streaming = false
    }
  }
}

/** 发送一条新消息 */
async function handleSend(text: string) {
  // 如果当前正在流式输出，先中止旧流（允许任务执行中再发消息）
  abortCurrentStream()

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
      onReasoning: (reasoning) => {
        aiMsg.reasoning = (aiMsg.reasoning || '') + reasoning
      },
      onThreadCreated: (thread) => {
        // 新会话首次创建后：替换 URL（不留浏览历史）+ 通知 sidebar
        // 设置标志位，让 route.params.threadId 的 watcher 跳过 abort/loadHistory，
        // 避免中断当前正在进行的流式响应
        internalThreadSwitch = true
        router.replace({ name: 'chat-thread', params: { threadId: thread.id } })
        prependThread(thread)
      },
      onInterrupt: (data: ToolInterruptData) => {
        aiMsg.streaming = false
        aiMsg.pendingApproval = true
        aiMsg.tools = data.tools
        status.value = 'awaiting-approval'
        abortCtrl = null
      },
      onDone: () => {
        aiMsg.streaming = false
        if (!aiMsg.content) {
          const idx = messages.value.indexOf(aiMsg)
          if (idx !== -1) messages.value.splice(idx, 1)
        }
        status.value = 'idle'
        abortCtrl = null
      },
      onError: (err) => {
        aiMsg.streaming = false
        aiMsg.isError = true
        aiMsg.content = `连接失败：${err.message}`
        status.value = 'error'
        abortCtrl = null
      },
    },
    abortCtrl.signal,
    threadId.value,
    selectedModel.value || undefined,
    customMode.value,
  )
}

/** 用户点击停止按钮 */
async function handleStop() {
  // 先通知后端取消任务，让服务端主动 cancel
  if (threadId.value) {
    try {
      await stopChat(threadId.value)
    } catch (err) {
      console.error('停止任务失败：', err)
    }
  }

  // 再断开前端 SSE 连接并清理本地状态
  abortCurrentStream()
  status.value = 'idle'
}

/** 用户点击批准 / 拒绝 */
async function handleResume(approvedIndices: number[]) {
  const pending = [...messages.value].reverse().find((m) => m.pendingApproval)
  if (!pending) return
  if (!threadId.value) {
    console.error('恢复流程需要 thread_id')
    return
  }

  // 恢复流程前同样先中止任何正在进行的流
  abortCurrentStream()

  const prevContent = pending.content
  pending.pendingApproval = false
  const toolNames = (pending.tools || [])
    .filter((t) => approvedIndices.includes(t.index))
    .map((t) => t.name)
  const rejectedCount = (pending.tools || []).length - approvedIndices.length
  let statusText = ''
  if (approvedIndices.length > 0 && rejectedCount > 0) {
    statusText = `✅ 已批准 ${approvedIndices.length} 个：${toolNames.join(', ')}\n❌ 已拒绝 ${rejectedCount} 个`
  } else if (approvedIndices.length > 0) {
    statusText = `✅ 已批准全部 ${approvedIndices.length} 个：${toolNames.join(', ')}`
  } else {
    statusText = `❌ 已拒绝全部 ${(pending.tools || []).length} 个工具`
  }
  pending.content = prevContent + '\n\n' + statusText

  messages.value.push({
    id: genId(),
    role: 'system',
    content: approvedIndices.length > 0
      ? `→ RESUMING WITH ${approvedIndices.length} APPROVED`
      : '→ RESUMING WITH REJECTION',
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
    approvedIndices,
    {
      onChunk: (chunk) => {
        aiMsg.content += chunk
      },
      onReasoning: (reasoning) => {
        aiMsg.reasoning = (aiMsg.reasoning || '') + reasoning
      },
      onInterrupt: (data: ToolInterruptData) => {
        aiMsg.streaming = false
        aiMsg.pendingApproval = true
        aiMsg.tools = data.tools
        status.value = 'awaiting-approval'
        abortCtrl = null
      },
      onDone: () => {
        aiMsg.streaming = false
        if (!aiMsg.content) {
          const idx = messages.value.indexOf(aiMsg)
          if (idx !== -1) messages.value.splice(idx, 1)
        }
        status.value = 'idle'
        abortCtrl = null
      },
      onError: (err) => {
        aiMsg.streaming = false
        aiMsg.isError = true
        aiMsg.content = `恢复失败：${err.message}`
        status.value = 'error'
        abortCtrl = null
      },
    },
    abortCtrl.signal,
    threadId.value,
    customMode.value,
  )
}
</script>

<template>
  <div class="flex h-full min-w-0 flex-col min-h-0 bg-console-bg">
    <StatusBar :status="status" />

    <!-- 工具栏：模型选择器 + Custom 模式开关 -->
    <div class="flex items-center gap-4 px-5 pt-3">
      <!-- 模型选择器：悬浮、自适应宽度、带动画下拉 -->
      <div v-if="availableModels.length > 0" class="relative z-20 w-fit">
        <button
          type="button"
          class="inline-flex items-center gap-1.5 rounded-full border border-transparent bg-console-panel/60 px-3.5 py-1.5 font-mono text-sm text-black transition hover:bg-console-panel hover:text-black focus:outline-none"
          @click="modelMenuOpen = !modelMenuOpen"
        >
          <span>{{ selectedModelName }}</span>
          <svg
            class="h-4 w-4 text-gray-400 transition-transform duration-200"
            :class="{ 'rotate-180': modelMenuOpen }"
            fill="none"
            stroke="currentColor"
            stroke-width="2"
            viewBox="0 0 24 24"
          >
            <path stroke-linecap="round" stroke-linejoin="round" d="M19 9l-7 7-7-7" />
          </svg>
        </button>

        <transition
          enter-active-class="transition ease-out duration-150"
          enter-from-class="opacity-0 translate-y-1 scale-95"
          enter-to-class="opacity-100 translate-y-0 scale-100"
          leave-active-class="transition ease-in duration-100"
          leave-from-class="opacity-100 translate-y-0 scale-100"
          leave-to-class="opacity-0 translate-y-1 scale-95"
        >
          <div
            v-if="modelMenuOpen"
            class="absolute left-0 top-full mt-1 w-40 origin-top-left rounded-lg border border-console-border bg-white py-1 shadow-lg"
          >
            <button
              v-for="m in availableModels"
              :key="m.id"
              type="button"
              class="flex w-full items-center px-3 py-2 font-mono text-sm text-black transition hover:bg-gray-50"
              :class="{ 'bg-signal-amber/10 text-signal-amber': selectedModel === m.id }"
              @click="selectModel(m.id)"
            >
              {{ m.id }}
            </button>
          </div>
        </transition>
      </div>

      <!-- Custom 模式开关（仅管理员可见） -->
      <div v-if="isAdmin" class="flex items-center gap-2 font-mono text-xs">
        <span class="text-console-muted">CUSTOM</span>
        <button
          type="button"
          class="relative inline-flex h-5 w-9 items-center rounded-full transition-colors"
          :class="customMode ? 'bg-signal-amber' : 'bg-gray-300'"
          @click="handleToggleCustomMode"
          :title="customMode ? 'Custom 模式已开启' : 'Custom 模式已关闭'"
        >
          <span
            class="inline-block h-3.5 w-3.5 transform rounded-full bg-white shadow transition-transform"
            :class="customMode ? 'translate-x-4.5' : 'translate-x-0.5'"
          />
        </button>
      </div>
    </div>

    <MessageList
      :messages="messages"
      :loading-history="loadingHistory"
      @approve="handleResume"
    />
    <InputBox
      :disabled="status === 'awaiting-approval' || loadingHistory"
      :is-streaming="status === 'streaming'"
      @send="handleSend"
      @stop="handleStop"
    />
  </div>
</template>
