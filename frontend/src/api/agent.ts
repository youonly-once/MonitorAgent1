// Agent API: SSE streaming chat + interrupt resume
// Backend mixed stream: text chunks, thread_created event, tool_interrupt event, [DONE]
// Manual parsing via fetch + ReadableStream, not EventSource.

import type { ToolInterruptData } from '@/types/message'
import type { Thread } from '@/api/threads'
import { authedFetch } from '@/api/client'
import { apiUrl, request } from '@/api/http'

const DONE_MARKER = 'data: [DONE]'
const THREAD_CREATED_PREFIX = 'event: thread_created'
const TOOL_INTERRUPT_PREFIX = 'event: tool_interrupt'
const REASONING_START = '[REASONING]'
const REASONING_END = '[/REASONING]'

export interface StreamCallbacks {
  onChunk?: (chunk: string) => void
  onReasoning?: (chunk: string) => void
  onThreadCreated?: (thread: Thread) => void
  onInterrupt?: (data: ToolInterruptData) => void
  onDone?: () => void
  onError?: (err: Error) => void
}

interface RunSseStreamOptions {
  url: string
  method?: string
  body?: any
  signal?: AbortSignal
  callbacks: StreamCallbacks
}

function extractThreadFromStream(text: string): { thread: Thread | null; remaining: string; prefixIdx: number } {
  const idx = text.indexOf(THREAD_CREATED_PREFIX)
  if (idx === -1) return { thread: null, remaining: text, prefixIdx: -1 }

  const afterEvent = text.slice(idx + THREAD_CREATED_PREFIX.length)
  const blockMatch = afterEvent.match(/^\s*data:\s*(.+?)\n\n/s)
  if (!blockMatch) return { thread: null, remaining: text, prefixIdx: idx }

  try {
    const thread = JSON.parse(blockMatch[1].trim()) as Thread
    const consumed = idx + THREAD_CREATED_PREFIX.length + blockMatch[0].length
    return { thread, remaining: text.slice(consumed), prefixIdx: idx }
  } catch {
    return { thread: null, remaining: text, prefixIdx: idx }
  }
}

function extractToolInterruptFromStream(text: string): { data: ToolInterruptData | null; remaining: string; prefixIdx: number } {
  const idx = text.indexOf(TOOL_INTERRUPT_PREFIX)
  if (idx === -1) return { data: null, remaining: text, prefixIdx: -1 }

  const afterEvent = text.slice(idx + TOOL_INTERRUPT_PREFIX.length)
  const blockMatch = afterEvent.match(/^\s*data:\s*(.+?)\n\n/s)
  if (!blockMatch) return { data: null, remaining: text, prefixIdx: idx }

  try {
    const data = JSON.parse(blockMatch[1].trim()) as ToolInterruptData
    const consumed = idx + TOOL_INTERRUPT_PREFIX.length + blockMatch[0].length
    return { data, remaining: text.slice(consumed), prefixIdx: idx }
  } catch {
    return { data: null, remaining: text, prefixIdx: idx }
  }
}

function findSafeCut(buffer: string): number {
  const dangerPrefixes = [
    THREAD_CREATED_PREFIX,
    TOOL_INTERRUPT_PREFIX,
    DONE_MARKER,
    'event:',
    'data:',
  ]

  let safeCut = buffer.length

  for (const prefix of dangerPrefixes) {
    for (let i = Math.max(0, buffer.length - prefix.length + 1); i < buffer.length; i++) {
      const slice = buffer.slice(i)
      if (prefix.startsWith(slice)) {
        if (i < safeCut) {
          safeCut = i
        }
        break
      }
    }
  }

  return safeCut
}

function stripReasoning(text: string): { clean: string; reasoning: string } {
  let clean = ''
  let reasoning = ''
  let rest = text

  while (true) {
    const startIdx = rest.indexOf(REASONING_START)
    if (startIdx === -1) {
      clean += rest
      break
    }
    clean += rest.slice(0, startIdx)
    const afterStart = rest.slice(startIdx + REASONING_START.length)
    const endIdx = afterStart.indexOf(REASONING_END)
    if (endIdx === -1) {
      break
    }
    reasoning += afterStart.slice(0, endIdx)
    rest = afterStart.slice(endIdx + REASONING_END.length)
  }

  return { clean, reasoning }
}

async function runSseStream(options: RunSseStreamOptions): Promise<void> {
  const { url, method = 'GET', body, signal, callbacks } = options

  const init: RequestInit = { method, signal }
  if (body !== undefined) {
    init.headers = { 'Content-Type': 'application/json' }
    init.body = JSON.stringify(body)
  }

  let resp: Response
  try {
    resp = await authedFetch(url, init)
  } catch (err) {
    callbacks.onError?.(err as Error)
    return
  }

  if (!resp.body) {
    callbacks.onError?.(new Error('响应体为空'))
    return
  }

  const reader = resp.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  let interrupted = false

  const flushText = (text: string) => {
    if (!text) return
    const { clean, reasoning } = stripReasoning(text)
    if (clean) callbacks.onChunk?.(clean)
    if (reasoning) callbacks.onReasoning?.(reasoning)
  }

  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true })

      let hasMore = true
      while (hasMore) {
        hasMore = false

        const threadResult = extractThreadFromStream(buffer)
        const interruptResult = extractToolInterruptFromStream(buffer)

        const hasThreadPrefix = threadResult.prefixIdx !== -1
        const hasInterruptPrefix = interruptResult.prefixIdx !== -1

        let earliestEventIdx = -1
        let isThreadEvent = false

        if (hasThreadPrefix && hasInterruptPrefix) {
          if (threadResult.prefixIdx < interruptResult.prefixIdx) {
            earliestEventIdx = threadResult.prefixIdx
            isThreadEvent = true
          } else {
            earliestEventIdx = interruptResult.prefixIdx
            isThreadEvent = false
          }
        } else if (hasThreadPrefix) {
          earliestEventIdx = threadResult.prefixIdx
          isThreadEvent = true
        } else if (hasInterruptPrefix) {
          earliestEventIdx = interruptResult.prefixIdx
          isThreadEvent = false
        }

        if (earliestEventIdx !== -1) {
          if (earliestEventIdx > 0) {
            flushText(buffer.slice(0, earliestEventIdx))
            buffer = buffer.slice(earliestEventIdx)
            hasMore = true
            continue
          }

          if (isThreadEvent) {
            if (threadResult.thread) {
              buffer = threadResult.remaining
              callbacks.onThreadCreated?.(threadResult.thread)
              hasMore = true
              continue
            }
          } else {
            if (interruptResult.data) {
              buffer = interruptResult.remaining
              interrupted = true
              callbacks.onInterrupt?.(interruptResult.data)
              return
            }
          }

          break
        }

        const doneIdx = buffer.indexOf(DONE_MARKER)
        if (doneIdx !== -1) {
          flushText(buffer.slice(0, doneIdx))
          buffer = buffer.slice(doneIdx + DONE_MARKER.length)
          callbacks.onDone?.()
          return
        }
      }

      const cutIdx = findSafeCut(buffer)
      if (cutIdx > 0) {
        flushText(buffer.slice(0, cutIdx))
        buffer = buffer.slice(cutIdx)
      }
    }

    if (!interrupted && buffer) {
      flushText(buffer)
    }

    if (!interrupted) {
      callbacks.onDone?.()
    }
  } catch (err) {
    if ((err as any).name === 'AbortError') return
    callbacks.onError?.(err as Error)
  } finally {
    reader.releaseLock()
  }
}

export async function streamChat(
  msg: string,
  cb: StreamCallbacks,
  signal?: AbortSignal,
  threadId?: string,
  modelName?: string,
  customMode?: boolean,
): Promise<void> {
  const body: any = { msg }
  if (threadId) body.thread_id = threadId
  if (modelName) body.model_name = modelName
  if (customMode !== undefined) body.custom_mode = customMode

  await runSseStream({
    url: apiUrl('/agent/chat-stream'),
    method: 'POST',
    body,
    signal,
    callbacks: cb,
  })
}

export async function resumeChat(
  approvedIndices: number[],
  cb: StreamCallbacks,
  signal?: AbortSignal,
  threadId?: string,
  customMode?: boolean,
): Promise<void> {
  if (!threadId) {
    cb.onError?.(new Error('恢复流程需要 thread_id'))
    return
  }

  const body: any = {
    thread_id: threadId,
    approved_indices: approvedIndices,
  }
  if (customMode !== undefined) body.custom_mode = customMode

  await runSseStream({
    url: apiUrl('/agent/resume'),
    method: 'POST',
    body,
    signal,
    callbacks: cb,
  })
}

export interface AvailableModel {
  id: string
  name: string
}

export interface ModelsResponse {
  models: AvailableModel[]
  default_model?: string
}

export async function stopChat(threadId: string): Promise<boolean> {
  const data = await request<{ success: boolean }>({
    url: '/agent/chat-stop',
    method: 'POST',
    data: { thread_id: threadId },
  })
  return data.success === true
}

export async function fetchAvailableModels(): Promise<ModelsResponse> {
  return request<ModelsResponse>({ url: '/agent/models' })
}
