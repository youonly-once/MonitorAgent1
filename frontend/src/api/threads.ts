// 会话相关 API
import { request } from '@/api/http'
import type { ChatMessage } from '@/types/message'

export interface Thread {
  id: string
  title: string
  created_at: string | null
  updated_at: string | null
}

/** 列出当前用户的所有会话 */
export async function listThreads(): Promise<Thread[]> {
  return request<Thread[]>({ url: '/agent/threads' })
}

/** 获取指定会话的历史消息 */
export async function getThreadMessages(threadId: string): Promise<ChatMessage[]> {
  const data = await request<Array<{ role: string; content: string }>>({
    url: `/agent/threads/${threadId}/messages`,
  })
  // 后端返回 [{role, content}]，前端补 id 字段
  return data.map((m, idx) => ({
    id: `${threadId}-${idx}`,
    role: m.role as ChatMessage['role'],
    content: m.content,
  }))
}

/** 删除指定会话 */
export async function deleteThread(threadId: string): Promise<void> {
  await request({ url: `/agent/threads/${threadId}`, method: 'DELETE' })
}
