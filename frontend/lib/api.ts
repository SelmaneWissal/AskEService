import { t, type Language } from "@/lib/i18n"

export interface HealthResponse {
  status: string
  environment: string
  gemini_configured: boolean
  chroma_index_exists: boolean
}

export interface Source {
  title: string
  url: string
  chunk_id?: string | null
  score?: number | null
}

export interface HistoryMessage {
  role: "user" | "assistant"
  content: string
}

export interface AskRequest {
  question: string
  top_k?: number
  history?: HistoryMessage[]
}

export interface AskResponse {
  answer: string
  sources: Source[]
  found: boolean
  model?: string | null
  warning?: string | null
  request_id?: string | null
  latency_ms?: number | null
}

export interface FeedbackRequest {
  request_id: string
  rating: "thumbs_up" | "thumbs_down"
  comment?: string | null
  question?: string | null
  answer?: string | null
}

export async function sendFeedback(payload: FeedbackRequest): Promise<void> {
  try {
    await fetch(`${API_BASE_URL}/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })
  } catch {
    // Ignore feedback errors silently
  }
}

export async function updateFeedbackComment(payload: {
  request_id: string
  comment: string
}): Promise<void> {
  try {
    await fetch(`${API_BASE_URL}/feedback`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })
  } catch {
    // Ignore feedback errors silently
  }
}

export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api/v1"
).replace(/\/$/, "")

export async function checkHealth(): Promise<HealthResponse> {
  const response = await fetch(`${API_BASE_URL}/health`, {
    cache: "no-store",
  })

  if (!response.ok) {
    throw new Error(`Backend health check failed with status ${response.status}`)
  }

  return response.json() as Promise<HealthResponse>
}

export async function askQuestion(
  request: AskRequest,
  signal: AbortSignal,
  language: Language,
): Promise<AskResponse> {
  let response: Response

  try {
    response = await fetch(`${API_BASE_URL}/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request),
      signal,
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error
    }

    throw new Error(
      t(language, "networkError").replace("{url}", API_BASE_URL),
    )
  }

  if (response.status === 502) {
    throw new Error(t(language, "llmError"))
  }

  if (response.status === 503) {
    throw new Error(t(language, "serviceUnavailable"))
  }

  if (!response.ok) {
    throw new Error(
      t(language, "genericApiError").replace("{status}", String(response.status)),
    )
  }

  return response.json() as Promise<AskResponse>
}
