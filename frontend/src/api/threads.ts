// 会话相关 API
import { authedFetch } from '@/api/client'
import type { ChatMessage } from '@/types/message'

export interface Thread {
  id: string
  title: string
  created_at: string | null
  updated_at: string | null
}

/** 列出当前用户的所有会话 */
export async function listThreads(): Promise<Thread[]> {
  const resp = await authedFetch('/agent/threads')
  return resp.json()
}

/** 获取指定会话的历史消息 */
export async function getThreadMessages(threadId: string): Promise<ChatMessage[]> {
  const resp = await authedFetch(`/agent/threads/${threadId}/messages`)
  const data = await resp.json()
  // 后端返回 [{role, content}]，前端补 id 字段
  return (data as Array<{ role: string; content: string }>).map((m, idx) => ({
    id: `${threadId}-${idx}`,
    role: m.role as ChatMessage['role'],
    content: m.content,
  }))
}

/** 删除指定会话 */
export async function deleteThread(threadId: string): Promise<void> {
  await authedFetch(`/agent/threads/${threadId}`, { method: 'DELETE' })
}
