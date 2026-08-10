// 消息类型定义

export type MessageRole = 'user' | 'ai' | 'system' | 'tool'

/** 待审批的单个工具信息 */
export interface PendingTool {
  /** 工具在批次中的索引（对应后端 interrupt 中 tools 数组的 index 字段） */
  index: number
  name: string
  /** 工具描述（中文），优先展示此字段 */
  description?: string
  args: Record<string, any>
}

export interface ChatMessage {
  id: string
  role: MessageRole
  content: string
  /** AI 消息是否仍在流式接收 */
  streaming?: boolean
  /** 是否为待确认的工具调用 */
  pendingApproval?: boolean
  /** 待审批的工具列表（批量审批） */
  tools?: PendingTool[]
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

/** 后端 interrupt 推送的批量工具数据 */
export interface ToolInterruptData {
  type: string
  tools: PendingTool[]
}
