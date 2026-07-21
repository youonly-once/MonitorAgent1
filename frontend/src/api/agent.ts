// Agent API 封装：SSE 流式对话 + 中断恢复
// 后端 FastAPI 返回混合流：
//   - 普通文本 chunk（裸文本，与历史兼容）
//   - "event: thread_created\ndata: {...}\n\n"（新会话首次创建时）
//   - "data: [DONE]\n\n" 结束标记
// 因此不用 EventSource，改用 fetch + ReadableStream 手动解析。

import type { ParsedInterrupt } from '@/types/message'
import type { Thread } from '@/api/threads'
import { getAccessToken } from '@/stores/auth'

const DONE_MARKER = 'data: [DONE]'
const THREAD_CREATED_PREFIX = 'event: thread_created'
const REASONING_START = '[REASONING]'
const REASONING_END = '[/REASONING]'

/** 可用模型信息 */
export interface AvailableModel {
  id: string
  name: string
  provider: string
  base_url: string | null
  temperature: number
  max_tokens: number
  streaming: boolean
}

/** 模型列表响应 */
export interface ModelsResponse {
  models: AvailableModel[]
  default_model: string
}

export interface StreamCallbacks {
  /** 收到一段文本 chunk（已剥离 [REASONING] 标签） */
  onChunk?: (text: string) => void
  /** 收到推理内容（[REASONING]...[/REASONING] 内部文本） */
  onReasoning?: (text: string) => void
  /** 收到中断提示文本（工具待确认） */
  onInterrupt?: (text: string) => void
  /** 流正常结束 */
  onDone?: () => void
  /** 出错 */
  onError?: (err: Error) => void
  /** 后端创建了新会话（ChatGPT 式惰性创建） */
  onThreadCreated?: (thread: Thread) => void
}

/**
 * 发起流式对话。
 * 调用 GET /agent/chat-stream?msg=...
 *
 * @param msg 用户消息
 * @param cb 回调
 * @param signal 可选的 AbortSignal
 * @param threadId 可选的会话 ID；不传表示新会话，后端创建后通过 onThreadCreated 回调
 * @param modelName 可选的模型名称；不传使用后端默认模型
 */
export async function streamChat(
  msg: string,
  cb: StreamCallbacks,
  signal?: AbortSignal,
  threadId?: string,
  modelName?: string,
): Promise<void> {
  const params = new URLSearchParams({ msg })
  if (threadId) params.set('thread_id', threadId)
  if (modelName) params.set('model_name', modelName)
  const url = `/agent/chat-stream?${params.toString()}`
  await runSseStream(url, cb, signal)
}

/**
 * 获取当前可用的模型列表。
 * 调用 GET /agent/models
 */
export async function fetchAvailableModels(): Promise<ModelsResponse> {
  const token = await getAccessToken()
  const headers: Record<string, string> = {}
  if (token) headers['Authorization'] = `Bearer ${token}`

  const resp = await fetch('/agent/models', { headers })
  if (!resp.ok) {
    throw new Error(`获取模型列表失败: HTTP ${resp.status}`)
  }
  return resp.json()
}

/**
 * 恢复中断流程。
 * 调用 GET /agent/resume?approved=true|false&thread_id=...
 */
export async function resumeChat(
  approved: boolean,
  cb: StreamCallbacks,
  signal?: AbortSignal,
  threadId?: string,
): Promise<void> {
  const params = new URLSearchParams({ approved: String(approved) })
  if (threadId) params.set('thread_id', threadId)
  const url = `/agent/resume?${params.toString()}`
  await runSseStream(url, cb, signal)
}

/**
 * 实际执行 SSE 流读取。
 *
 * 解析逻辑：
 * - 检测 "event: thread_created\ndata: {...}\n\n" 多行事件，解析后回调 onThreadCreated
 * - 检测 "data: [DONE]" 结束标记
 * - 其他内容作为普通 chunk 推送
 * - 流自然结束但未收到 [DONE] → 视为中断
 */
async function runSseStream(url: string, cb: StreamCallbacks, signal?: AbortSignal): Promise<void> {
  const processChunk = createChunkParser(cb)

  try {
    const token = await getAccessToken()
    const headers: Record<string, string> = {}
    if (token) {
      headers['Authorization'] = `Bearer ${token}`
    }

    const resp = await fetch(url, {
      method: 'GET',
      headers,
      signal,
    })

    if (resp.status === 401) {
      cb.onError?.(new Error('未登录或登录已过期，请重新登录'))
      return
    }
    if (!resp.ok || !resp.body) {
      throw new Error(`HTTP ${resp.status}`)
    }

    const reader = resp.body.getReader()
    const decoder = new TextDecoder('utf-8')
    let buffer = ''
    let sawDone = false
    let totalText = ''

    // 创建跨 chunk 的推理解析器（维护 pendingReasoning 状态）
    const processChunk = createChunkParser(cb)

    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })

      // 先处理 thread_created 事件（可能跨多个 chunk 到达，需在缓冲内查找完整事件块）
      // 完整事件块格式： "event: thread_created\ndata: {json}\n\n"
      while (true) {
        const evIdx = buffer.indexOf(THREAD_CREATED_PREFIX)
        if (evIdx === -1) break
        // 找到事件结束的空行 "\n\n"
        const endIdx = buffer.indexOf('\n\n', evIdx)
        if (endIdx === -1) break  // 事件还没读完，等下一轮

        const eventBlock = buffer.slice(evIdx, endIdx + 2)
        // 解析 data 行
        const dataLineMatch = eventBlock.match(/^data: (.+)$/m)
        if (dataLineMatch) {
          try {
            const thread = JSON.parse(dataLineMatch[1]) as Thread
            cb.onThreadCreated?.(thread)
          } catch {
            // JSON 解析失败，忽略
          }
        }
        // 从缓冲移除事件块（包括它之前的内容）
        // 注意：事件块前可能有普通文本 chunk 还没冲刷，先冲刷
        const before = buffer.slice(0, evIdx)
        if (before) {
          totalText += before
          const cleanBefore = processChunk(before)
          if (cleanBefore) cb.onChunk?.(cleanBefore)
        }
        buffer = buffer.slice(endIdx + 2)
      }

      // 检测并剥离 [DONE] 标记
      const doneIdx = buffer.indexOf(DONE_MARKER)
      if (doneIdx !== -1) {
        const before = buffer.slice(0, doneIdx)
        if (before) {
          totalText += before
          const cleanBefore = processChunk(before)
          if (cleanBefore) cb.onChunk?.(cleanBefore)
        }
        sawDone = true
        buffer = ''
        break
      }

      // 把 buffer 整体当作 chunk 推送
      // 注意：保留 buffer 末尾的潜在不完整事件前缀，避免误推送
      // 简单策略：若 buffer 末尾含有 "event:" 的部分前缀，保留之
      const safeCut = findSafeCut(buffer)
      if (safeCut > 0) {
        const chunk = buffer.slice(0, safeCut)
        totalText += chunk
        const cleanChunk = processChunk(chunk)
        if (cleanChunk) cb.onChunk?.(cleanChunk)
        buffer = buffer.slice(safeCut)
      }
    }

    // 冲刷残余（非事件）
    if (buffer && !buffer.startsWith(THREAD_CREATED_PREFIX)) {
      totalText += buffer
      const cleanTail = processChunk(buffer)
      if (cleanTail) cb.onChunk?.(cleanTail)
    }

    if (sawDone) {
      cb.onDone?.()
    } else {
      // 中断时也要剥离 [REASONING] 标签，避免弹窗显示原始标签
      const cleanInterrupt = processChunk(totalText)
      cb.onInterrupt?.(cleanInterrupt)
    }
  } catch (err) {
    if ((err as Error).name === 'AbortError') return
    cb.onError?.(err as Error)
  }
}

/**
 * 创建跨 chunk 的推理内容解析器。
 *
 * 状态机：
 * - 正常状态：搜索 [REASONING] 开始标签
 * - pending 状态：已遇到 [REASONING] 但未遇到 [/REASONING]，累积内容到 pendingReasoning
 *
 * 跨 chunk 场景示例：
 *   chunk1: "[REASONING]推理中..."  → pendingReasoning = "推理中..."
 *   chunk2: "...继续推理[/REASONING]" → pendingReasoning += "...继续推理"，触发 onReasoning
 */
function createChunkParser(cb: StreamCallbacks) {
  let pendingReasoning = ''

  return function processChunk(text: string): string {
    let remaining = text
    let output = ''

    while (remaining.length > 0) {
      if (pendingReasoning) {
        // 正在等待 [/REASONING]
        const endIdx = remaining.indexOf(REASONING_END)
        if (endIdx === -1) {
          // 仍未闭合，继续累积
          pendingReasoning += remaining
          break
        }
        // 找到结束标签，闭合推理段
        pendingReasoning += remaining.slice(0, endIdx)
        cb.onReasoning?.(pendingReasoning)
        pendingReasoning = ''
        remaining = remaining.slice(endIdx + REASONING_END.length)
        continue
      }

      const startIdx = remaining.indexOf(REASONING_START)
      if (startIdx === -1) {
        output += remaining
        break
      }

      // 推理标签前的普通内容
      if (startIdx > 0) {
        output += remaining.slice(0, startIdx)
      }

      // 跳过开始标签
      const afterStart = remaining.slice(startIdx + REASONING_START.length)
      const endIdx = afterStart.indexOf(REASONING_END)

      if (endIdx === -1) {
        // 推理段未闭合，进入 pending 状态
        pendingReasoning = afterStart
        break
      }

      // 完整的推理段（单 chunk 内闭合）
      cb.onReasoning?.(afterStart.slice(0, endIdx))
      remaining = afterStart.slice(endIdx + REASONING_END.length)
    }

    return output
  }
}

/**
 * 找到 buffer 中可以安全冲刷的位置。
 * 保留末尾可能是 "event:" 前缀的部分，避免截断事件块。
 */
function findSafeCut(buffer: string): number {
  // 检查 buffer 末尾是否含有 "event:"、"data: [DONE]" 或 "[/REASONING]" 的部分前缀，
  // 避免截断事件块、结束标记或推理结束标签导致解析失败。
  const prefixes = ['event:', 'data: [DONE]', REASONING_END]
  for (const prefix of prefixes) {
    for (let i = 1; i < prefix.length; i++) {
      const tail = prefix.slice(0, i)
      if (buffer.endsWith(tail)) {
        return buffer.length - i
      }
    }
  }
  return buffer.length
}

/**
 * 从中断文本里解析工具名与参数。
 * 后端格式（nodes.py ConfirmNode）：
 *   "请确认是否执行工具：toolName({'k': 'v'})"
 */
export function parseInterrupt(text: string): ParsedInterrupt {
  const m = text.match(/请确认是否执行工具：(.+?)\(([\s\S]*)\)\s*$/)
  if (m) {
    return {
      toolName: m[1].trim(),
      toolArgs: m[2].trim(),
      rawText: text,
    }
  }
  return {
    toolName: '未知工具',
    toolArgs: text,
    rawText: text,
  }
}
