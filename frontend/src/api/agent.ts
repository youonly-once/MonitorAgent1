// Agent API 封装：SSE 流式对话 + 中断恢复
// 后端 FastAPI 返回的是裸文本流（非标准 SSE），仅末尾有 "data: [DONE]\n\n" 标记，
// 因此不用 EventSource，改用 fetch + ReadableStream 手动解析。

import type { ParsedInterrupt } from '@/types/message'
import { getAccessToken } from '@/stores/auth'

const DONE_MARKER = 'data: [DONE]'

export interface StreamCallbacks {
  /** 收到一段文本 chunk */
  onChunk?: (text: string) => void
  /** 收到中断提示文本（工具待确认） */
  onInterrupt?: (text: string) => void
  /** 流正常结束 */
  onDone?: () => void
  /** 出错 */
  onError?: (err: Error) => void
}

/**
 * 发起流式对话。
 * 调用 GET /agent/chat-stream?msg=...
 * 后端会先逐块 yield LLM 内容，若发生 interrupt 则 yield 中断文本，
 * 最后 yield "data: [DONE]\n\n"。
 *
 * 解析策略：以 "data: [DONE]" 为结束哨兵；
 * 在出现哨兵前的所有内容都视为正常 chunk 累积。
 * 但中断文本与正常 chunk 在同一流里无法区分，依赖业务约定：
 * 后端在中断后会立即结束流（无 [DONE]），所以前端用"流提前结束且未收到 DONE"判定为中断。
 */
export async function streamChat(msg: string, cb: StreamCallbacks, signal?: AbortSignal): Promise<void> {
  const url = `/agent/chat-stream?msg=${encodeURIComponent(msg)}`
  await runSseStream(url, cb, signal)
}

/**
 * 恢复中断流程。
 * 调用 GET /agent/resume?approved=true|false
 */
export async function resumeChat(approved: boolean, cb: StreamCallbacks, signal?: AbortSignal): Promise<void> {
  const url = `/agent/resume?approved=${approved}`
  await runSseStream(url, cb, signal)
}

/**
 * 实际执行 SSE 流读取。
 *
 * 解析逻辑：
 * - 后端为 text/event-stream，但内容是裸文本（无 data: 前缀）
 * - 末尾会发送 "data: [DONE]\n\n" 作为结束标记
 * - 若因 interrupt 提前 return，则不会有 [DONE]，流会自然关闭
 * - 我们用 buffer 累积，逐字符判断是否命中 DONE_MARKER
 */
async function runSseStream(url: string, cb: StreamCallbacks, signal?: AbortSignal): Promise<void> {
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

    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })

      // 检测并剥离 [DONE] 标记
      const doneIdx = buffer.indexOf(DONE_MARKER)
      if (doneIdx !== -1) {
        const before = buffer.slice(0, doneIdx)
        if (before) {
          totalText += before
          cb.onChunk?.(before)
        }
        sawDone = true
        buffer = ''
        break
      }

      // 把 buffer 整体当作 chunk 推送（后端是裸文本流）
      if (buffer) {
        totalText += buffer
        cb.onChunk?.(buffer)
        buffer = ''
      }
    }

    // 冲刷残余
    if (buffer) {
      totalText += buffer
      cb.onChunk?.(buffer)
    }

    if (sawDone) {
      cb.onDone?.()
    } else {
      // 流自然结束但未收到 [DONE] → 视为中断
      // 中断时后端会把 interrupt 文本作为最后一段 yield 出来，已通过 onChunk 推送
      // 这里把累积的全文当作中断文本回调，便于上层渲染确认卡片
      cb.onInterrupt?.(totalText)
    }
  } catch (err) {
    if ((err as Error).name === 'AbortError') return
    cb.onError?.(err as Error)
  }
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
