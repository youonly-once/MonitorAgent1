// 消息类型定义

export type MessageRole = 'user' | 'ai' | 'system' | 'tool'

export interface ChatMessage {
  id: string
  role: MessageRole
  content: string
  /** AI 消息是否仍在流式接收 */
  streaming?: boolean
  /** 是否为待确认的工具调用 */
  pendingApproval?: boolean
  /** 工具名称 */
  toolName?: string
  /** 工具参数（JSON 字符串） */
  toolArgs?: string
  /** 错误消息标记 */
  isError?: boolean
  /** 推理内容（Ollama reasoning 模式） */
  reasoning?: string
}

// SSE 连接状态
export type ConnStatus =
  | 'idle'              // 空闲
  | 'streaming'         // 正在流式接收
  | 'awaiting-approval' // 等待用户审批工具
  | 'error'             // 出错

/** 从中断内容里解析出工具名与参数 */
export interface ParsedInterrupt {
  toolName: string
  toolArgs: string
  rawText: string
}
