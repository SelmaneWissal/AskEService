import type { Source } from "@/lib/api"

export interface ChatMessage {
  id: string
  role: "user" | "assistant"
  content: string
  createdAt: string
  sources?: Source[]
  found?: boolean
  model?: string | null
  warning?: string | null
  error?: boolean
  requestId?: string | null
  latencyMs?: number | null
  feedback?: "thumbs_up" | "thumbs_down" | null
  feedbackComment?: string | null
}

export interface Conversation {
  id: string
  title: string
  createdAt: string
  updatedAt: string
  messages: ChatMessage[]
}
