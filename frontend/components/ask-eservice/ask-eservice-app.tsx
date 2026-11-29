"use client"

import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react"
import Image from "next/image"
import useSWR from "swr"
import {
  ArrowUp,
  Languages,
  Menu,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Settings2,
  ShieldCheck,
  Square,
  Sun,
  Trash2,
  X,
} from "lucide-react"
import { AssistantLoadingMessage, ChatMessageView } from "@/components/ask-eservice/chat-message"
import { ChatSidebar, type BackendStatus } from "@/components/ask-eservice/chat-sidebar"
import { WelcomeScreen } from "@/components/ask-eservice/welcome-screen"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import {
  API_BASE_URL,
  askQuestion,
  checkHealth,
  sendFeedback,
  updateFeedbackComment,
  type HealthResponse,
} from "@/lib/api"
import type { ChatMessage, Conversation } from "@/lib/chat-types"
import { t, type Language, type Theme } from "@/lib/i18n"

const CONVERSATIONS_STORAGE_KEY = "askeservice.conversations.v1"
const ACTIVE_CHAT_STORAGE_KEY = "askeservice.active-conversation.v1"
const TOP_K_STORAGE_KEY = "askeservice.top-k.v1"
const LANGUAGE_STORAGE_KEY = "askeservice.language.v1"
const THEME_STORAGE_KEY = "askeservice.theme.v1"

function createId() {
  return crypto.randomUUID()
}

function isGreetingOrGeneric(text: string): boolean {
  const clean = text
    .trim()
    .toLowerCase()
    .replace(/[.!?…,:;\-_/\\()]+/g, " ")
    .trim()
  const greetings = new Set([
    "salam",
    "salut",
    "bonjour",
    "bonsoir",
    "coucou",
    "hello",
    "hi",
    "hii",
    "hiii",
    "hey",
    "kidayr",
    "labas",
    "chokran",
    "merci",
    "thanks",
    "ok",
    "d accord",
    "daccord",
    "svp",
    "مرحبا",
    "أهلا",
    "اهلا",
    "سلام",
    "السلام عليكم",
    "صباح الخير",
    "مساء الخير",
    "شكرا",
    "nouvelle conversation",
    "new conversation",
    "new chat",
  ])
  return greetings.has(clean) || clean.length <= 2
}

function titleFromQuestion(question: string): string {
  let clean = question.trim().replace(/\s+/g, " ")

  // Retirer les salutations et préambules d'en-tête (ex: "Bonjour, où sont les cours ?" -> "Où sont les cours ?")
  clean = clean
    .replace(
      /^(?:bonjour|bonsoir|salut|hello|hi|hey|salam(?:\s+al[ae]yk(?:oum|om)?)?|s'il\s*vous\s*pla[iî]t|svp|merci|dites[- ]moi|je\s*(?:voudrais|veux)\s*savoir)\s*[,:;-]?\s*/i,
      "",
    )
    .trim()

  if (!clean) {
    clean = question.trim()
  }

  // Mettre la première lettre en majuscule
  clean = clean.charAt(0).toUpperCase() + clean.slice(1)

  // Tronquage intelligent sans couper un mot en plein milieu (max 48 caractères)
  if (clean.length > 48) {
    const cut = clean.slice(0, 45)
    const lastSpace = cut.lastIndexOf(" ")
    if (lastSpace > 24) {
      return `${cut.slice(0, lastSpace).trimEnd()}…`
    }
    return `${cut.trimEnd()}…`
  }

  return clean
}

function isConversation(value: unknown): value is Conversation {
  if (!value || typeof value !== "object") return false
  const candidate = value as Partial<Conversation>
  return (
    typeof candidate.id === "string" &&
    typeof candidate.title === "string" &&
    typeof candidate.createdAt === "string" &&
    typeof candidate.updatedAt === "string" &&
    Array.isArray(candidate.messages) &&
    candidate.messages.every(
      (message) =>
        !!message &&
        typeof message.id === "string" &&
        (message.role === "user" || message.role === "assistant") &&
        typeof message.content === "string" &&
        typeof message.createdAt === "string",
    )
  )
}

export function AskEServiceApp() {
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null)
  const [topK, setTopK] = useState(4)
  const [language, setLanguage] = useState<Language>("fr")
  const [theme, setTheme] = useState<Theme>("light")
  const [input, setInput] = useState("")
  const [composerError, setComposerError] = useState("")
  const [isSidebarOpen, setIsSidebarOpen] = useState(false)
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false)
  const [isStorageReady, setIsStorageReady] = useState(false)
  const [generatingChatId, setGeneratingChatId] = useState<string | null>(null)
  const [isSettingsOpen, setIsSettingsOpen] = useState(false)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const settingsDialogRef = useRef<HTMLDialogElement>(null)
  const requestControllerRef = useRef<AbortController | null>(null)

  const { data: health, error: healthError } = useSWR<HealthResponse>(
    "askeservice-backend-health",
    checkHealth,
    {
      refreshInterval: 30_000,
      revalidateOnFocus: true,
      shouldRetryOnError: true,
      errorRetryCount: 1,
    },
  )

  const backendStatus: BackendStatus = health
    ? ["ok", "healthy", "up"].includes(health.status.toLocaleLowerCase("fr-FR"))
      ? "healthy"
      : "unreachable"
    : healthError
      ? "unreachable"
      : "checking"

  useEffect(() => {
    try {
      const rawConversations = localStorage.getItem(CONVERSATIONS_STORAGE_KEY)
      const parsedConversations: unknown = rawConversations
        ? JSON.parse(rawConversations)
        : []
      const restored = Array.isArray(parsedConversations)
        ? parsedConversations.filter(isConversation)
        : []
      const storedActiveId = localStorage.getItem(ACTIVE_CHAT_STORAGE_KEY)
      const storedTopK = Number(localStorage.getItem(TOP_K_STORAGE_KEY))
      const storedLanguage = localStorage.getItem(LANGUAGE_STORAGE_KEY)
      const storedTheme = localStorage.getItem(THEME_STORAGE_KEY)

      setConversations(restored)
      setActiveConversationId(
        restored.some((conversation) => conversation.id === storedActiveId)
          ? storedActiveId
          : restored[0]?.id ?? null,
      )
      if (Number.isInteger(storedTopK) && storedTopK >= 1 && storedTopK <= 10) {
        setTopK(storedTopK)
      }
      if (storedLanguage === "fr" || storedLanguage === "en") {
        setLanguage(storedLanguage)
      }
      if (storedTheme === "light" || storedTheme === "dark") {
        setTheme(storedTheme)
      }
    } catch {
      setConversations([])
      setActiveConversationId(null)
    } finally {
      setIsStorageReady(true)
    }
  }, [])

  useEffect(() => {
    if (!isStorageReady) return

    try {
      localStorage.setItem(CONVERSATIONS_STORAGE_KEY, JSON.stringify(conversations))
      if (activeConversationId) {
        localStorage.setItem(ACTIVE_CHAT_STORAGE_KEY, activeConversationId)
      } else {
        localStorage.removeItem(ACTIVE_CHAT_STORAGE_KEY)
      }
      localStorage.setItem(TOP_K_STORAGE_KEY, String(topK))
      localStorage.setItem(LANGUAGE_STORAGE_KEY, language)
      localStorage.setItem(THEME_STORAGE_KEY, theme)
    } catch {
      setComposerError(t(language, "storageError"))
    }
  }, [activeConversationId, conversations, isStorageReady, language, theme, topK])

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark")
    document.documentElement.style.colorScheme = theme
    document.documentElement.lang = language
    document.title = t(language, "pageTitle")
    document
      .querySelector('meta[name="description"]')
      ?.setAttribute("content", t(language, "pageDescription"))
  }, [language, theme])

  useEffect(() => {
    const textarea = textareaRef.current
    if (!textarea) return
    textarea.style.height = "0px"
    textarea.style.height = `${Math.min(textarea.scrollHeight, 180)}px`
  }, [input])

  useEffect(() => {
    if (isSettingsOpen) settingsDialogRef.current?.showModal()
    else if (settingsDialogRef.current?.open) settingsDialogRef.current.close()
  }, [isSettingsOpen])

  const activeConversation = conversations.find(
    (conversation) => conversation.id === activeConversationId,
  )
  const requestIsRunning = generatingChatId !== null
  const showLoadingMessage = generatingChatId === activeConversationId

  function toggleSidebar() {
    if (window.matchMedia("(min-width: 768px)").matches) {
      setIsSidebarCollapsed((collapsed) => !collapsed)
    } else {
      setIsSidebarOpen((open) => !open)
    }
  }

  function createConversation() {
    const now = new Date().toISOString()
    const conversation: Conversation = {
      id: createId(),
      title: t(language, "newConversation"),
      createdAt: now,
      updatedAt: now,
      messages: [],
    }
    setConversations((current) => [conversation, ...current])
    setActiveConversationId(conversation.id)
    setInput("")
    setComposerError("")
  }

  function renameConversation(id: string, title: string) {
    setConversations((current) =>
      current.map((conversation) =>
        conversation.id === id ? { ...conversation, title } : conversation,
      ),
    )
  }

  function deleteConversation(id: string) {
    const conversation = conversations.find((item) => item.id === id)
    if (!conversation) return
    const confirmed = window.confirm(
      t(language, "deleteConversationConfirmation").replace("{title}", conversation.title),
    )
    if (!confirmed) return

    if (generatingChatId === id) requestControllerRef.current?.abort()
    const remaining = conversations.filter((item) => item.id !== id)
    setConversations(remaining)
    if (activeConversationId === id) {
      setActiveConversationId(remaining[0]?.id ?? null)
    }
  }

  function clearHistory() {
    if (conversations.length === 0) return
    if (!window.confirm(t(language, "clearHistoryConfirmation"))) return
    requestControllerRef.current?.abort()
    setConversations([])
    setActiveConversationId(null)
    setGeneratingChatId(null)
    setComposerError("")
  }

  async function sendQuestion(rawQuestion: string) {
    const question = rawQuestion.trim()
    if (!question) return
    if (question.length < 3 || question.length > 1000) {
      setComposerError(t(language, "questionLengthError"))
      return
    }
    if (requestControllerRef.current) return

    setComposerError("")
    const targetId = activeConversationId ?? createId()
    const now = new Date().toISOString()
    const userMessage: ChatMessage = {
      id: createId(),
      role: "user",
      content: question,
      createdAt: now,
    }

    const currentChat = conversations.find((conversation) => conversation.id === targetId)
    const history = (currentChat?.messages ?? [])
      .filter((message) => !message.error && message.content)
      .slice(-6)
      .map((message) => ({ role: message.role, content: message.content }))

    setConversations((current) => {
      const existing = current.find((conversation) => conversation.id === targetId)
      const base: Conversation = existing ?? {
        id: targetId,
        title: t(language, "newConversation"),
        createdAt: now,
        updatedAt: now,
        messages: [],
      }
      const candidateTitle = titleFromQuestion(question)
      const hasMeaningfulTitle =
        base.messages.some((message) => message.role === "user") &&
        !isGreetingOrGeneric(base.title)

      const title =
        hasMeaningfulTitle
          ? base.title
          : isGreetingOrGeneric(candidateTitle) && base.messages.some((message) => message.role === "user")
            ? base.title
            : candidateTitle
      const updated: Conversation = {
        ...base,
        title,
        updatedAt: now,
        messages: [...base.messages, userMessage],
      }
      return [updated, ...current.filter((conversation) => conversation.id !== targetId)]
    })
    setActiveConversationId(targetId)
    setInput("")

    const controller = new AbortController()
    requestControllerRef.current = controller
    setGeneratingChatId(targetId)

    try {
      const response = await askQuestion(
        { question, top_k: topK, history },
        controller.signal,
        language,
      )
      const assistantMessage: ChatMessage = {
        id: createId(),
        role: "assistant",
        content: response.answer,
        createdAt: new Date().toISOString(),
        sources: Array.isArray(response.sources) ? response.sources : [],
        found: response.found,
        model: response.model,
        warning: response.warning,
        requestId: response.request_id,
        latencyMs: response.latency_ms,
      }
      setConversations((current) =>
        current.map((conversation) =>
          conversation.id === targetId
            ? {
                ...conversation,
                updatedAt: assistantMessage.createdAt,
                messages: [...conversation.messages, assistantMessage],
              }
            : conversation,
        ),
      )
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") return
      const assistantMessage: ChatMessage = {
        id: createId(),
        role: "assistant",
        content:
          error instanceof Error
            ? error.message
            : t(language, "networkError").replace("{url}", API_BASE_URL),
        createdAt: new Date().toISOString(),
        error: true,
      }
      setConversations((current) =>
        current.map((conversation) =>
          conversation.id === targetId
            ? {
                ...conversation,
                updatedAt: assistantMessage.createdAt,
                messages: [...conversation.messages, assistantMessage],
              }
            : conversation,
        ),
      )
    } finally {
      if (requestControllerRef.current === controller) {
        requestControllerRef.current = null
        setGeneratingChatId(null)
      }
    }
  }

  function submitQuestion(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault()
    void sendQuestion(input)
  }

  function handleComposerKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (
      event.key !== "Enter" ||
      event.shiftKey ||
      event.nativeEvent.isComposing ||
      event.keyCode === 229
    ) {
      return
    }
    event.preventDefault()
    void sendQuestion(input)
  }

  function stopGeneration() {
    requestControllerRef.current?.abort()
    requestControllerRef.current = null
    setGeneratingChatId(null)
  }

  function handleFeedback(
    messageId: string,
    rating: "thumbs_up" | "thumbs_down",
    comment?: string,
  ) {
    setConversations((current) =>
      current.map((chat) => {
        if (chat.id !== activeConversationId) return chat
        return {
          ...chat,
          messages: chat.messages.map((m) =>
            m.id === messageId
              ? { ...m, feedback: rating, feedbackComment: comment ?? m.feedbackComment }
              : m,
          ),
        }
      }),
    )
    const targetChat = conversations.find((c) => c.id === activeConversationId)
    const msg = targetChat?.messages.find((m) => m.id === messageId)
    if (msg?.requestId) {
      if (comment) {
        void updateFeedbackComment({ request_id: msg.requestId, comment })
      } else {
        void sendFeedback({
          request_id: msg.requestId,
          rating,
          answer: msg.content.slice(0, 1000),
        })
      }
    }
  }

  const messages = activeConversation?.messages ?? []

  return (
    <div className="flex h-dvh min-h-0 overflow-hidden bg-background text-foreground">
      <ChatSidebar
        conversations={conversations}
        activeConversationId={activeConversationId}
        isOpen={isSidebarOpen}
        isCollapsed={isSidebarCollapsed}
        backendStatus={backendStatus}
        language={language}
        onClose={() => setIsSidebarOpen(false)}
        onToggleSidebar={toggleSidebar}
        onNewConversation={createConversation}
        onSelectConversation={setActiveConversationId}
        onRenameConversation={renameConversation}
        onDeleteConversation={deleteConversation}
        onOpenSettings={() => setIsSettingsOpen(true)}
      />

      {isSidebarOpen && (
        <button
          type="button"
          aria-label={t(language, "closeSidebar")}
          onClick={() => setIsSidebarOpen(false)}
          className="fixed inset-0 z-30 bg-black/35 backdrop-blur-[1px] md:hidden"
        />
      )}

      <main className="relative flex min-w-0 flex-1 flex-col">
        <header className="z-10 flex h-[68px] shrink-0 items-center justify-between border-b border-border bg-background/85 px-3 backdrop-blur-xl sm:px-5">
          <div className="flex min-w-0 items-center gap-2.5">
            <Button
              type="button"
              variant="ghost"
              size="icon"
              onClick={toggleSidebar}
              aria-label={t(language, "toggleSidebar")}
              aria-controls="conversation-sidebar"
              title={t(language, "toggleSidebar")}
              className="shrink-0 text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <span className="md:hidden">{isSidebarOpen ? <X /> : <Menu />}</span>
              <span className="hidden md:inline">
                {isSidebarCollapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
              </span>
            </Button>
            <span className="hidden h-5 w-px bg-border sm:block" />
            <div className="flex min-w-0 items-center gap-2.5">
              <div className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-white p-0.5 shadow-sm border border-border/40 overflow-hidden">
                <Image
                  src="/ensah-logo.png"
                  alt="Logo ENSAH"
                  width={24}
                  height={24}
                  className="size-full object-contain"
                  priority
                />
              </div>
              <span className="truncate text-sm font-bold tracking-tight text-foreground sm:text-[0.95rem]">
                Ask<span className="text-sky-500">E</span>Service
              </span>
              <span className="hidden rounded-full border border-primary/20 bg-primary/10 px-2 py-0.5 text-[0.68rem] font-medium text-primary sm:inline-flex">
                Gemini 3.5
              </span>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-1">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => setLanguage((current) => current === "fr" ? "en" : "fr")}
              aria-label={t(language, "languageButtonLabel")}
              title={t(language, "languageButtonLabel")}
              className="h-8 gap-1.5 px-2 text-xs font-semibold text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <Languages data-icon="inline-start" />
              {t(language, "languageButton")}
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              onClick={() => setTheme((current) => current === "dark" ? "light" : "dark")}
              aria-label={t(language, theme === "dark" ? "lightMode" : "darkMode")}
              title={t(language, theme === "dark" ? "lightMode" : "darkMode")}
              className="text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              {theme === "dark" ? <Sun /> : <Moon />}
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={clearHistory}
              disabled={conversations.length === 0}
              className="h-8 gap-1.5 px-2 text-xs font-medium text-muted-foreground hover:bg-destructive/10 hover:text-destructive disabled:opacity-40 sm:px-2.5"
              title={t(language, "clearHistoryTitle")}
              aria-label={t(language, "clearHistoryTitle")}
            >
              <Trash2 data-icon="inline-start" />
              <span className="hidden sm:inline">{t(language, "clearHistory")}</span>
            </Button>
          </div>
        </header>

        <section className="relative flex min-h-0 flex-1 flex-col">
          {messages.length === 0 ? (
            <WelcomeScreen language={language} onPrompt={(question) => void sendQuestion(question)} />
          ) : (
            <div
              role="log"
              aria-label={t(language, "history")}
              aria-live="polite"
              aria-relevant="additions"
              className="flex min-h-0 flex-1 flex-col overflow-y-auto scroll-smooth"
            >
              <div className="mx-auto flex w-full max-w-3xl flex-col gap-7 px-4 py-8 sm:px-8 sm:py-10">
                {messages.map((message) => (
                  <ChatMessageView
                    key={message.id}
                    message={message}
                    language={language}
                    onFeedback={handleFeedback}
                  />
                ))}
                {showLoadingMessage && <AssistantLoadingMessage language={language} />}
                {requestIsRunning && !showLoadingMessage && (
                  <p className="text-center text-xs text-muted-foreground" role="status">
                    {t(language, "otherConversationLoading")}
                  </p>
                )}
              </div>
            </div>
          )}

          <div className="shrink-0 px-3 pb-3 pt-2 sm:px-6 sm:pb-5">
            <div className="mx-auto w-full max-w-3xl">
              {composerError && (
                <Alert variant="destructive" className="mb-2 rounded-xl border-destructive/20 bg-destructive/10 px-3 py-2 text-xs">
                  <AlertDescription>{composerError}</AlertDescription>
                  <button
                    type="button"
                    aria-label={t(language, "clearComposerError")}
                    onClick={() => setComposerError("")}
                    className="absolute right-2 top-2 rounded p-1 text-destructive hover:bg-destructive/10"
                  >
                    <X aria-hidden="true" className="size-3.5" />
                  </button>
                </Alert>
              )}
              <form
                onSubmit={submitQuestion}
                className="relative rounded-[22px] border border-border bg-card p-2 shadow-[0_8px_32px_rgba(15,23,42,0.07)] transition-shadow focus-within:border-primary/40 focus-within:shadow-[0_8px_36px_rgba(37,99,235,0.1)]"
              >
                <label htmlFor="askeservice-prompt" className="sr-only">
                  {t(language, "question")}
                </label>
                <textarea
                  id="askeservice-prompt"
                  ref={textareaRef}
                  rows={1}
                  maxLength={1000}
                  value={input}
                  onChange={(event) => {
                    setInput(event.target.value)
                    if (composerError) setComposerError("")
                  }}
                  onKeyDown={handleComposerKeyDown}
                  placeholder={t(language, "questionPlaceholder")}
                  disabled={!isStorageReady}
                  className="block max-h-[180px] min-h-10 w-full resize-none bg-transparent px-3 py-2.5 pr-14 text-sm leading-6 text-foreground outline-none placeholder:text-muted-foreground disabled:opacity-60"
                />
                <div className="flex items-center justify-between px-1 pb-0.5">
                  <span className="px-2 text-[0.68rem] text-muted-foreground">
                    {input.length > 800
                      ? `${new Intl.NumberFormat(language === "fr" ? "fr-FR" : "en-US").format(input.length)}/${new Intl.NumberFormat(language === "fr" ? "fr-FR" : "en-US").format(1000)}`
                      : t(language, "enterToSend")}
                  </span>
                  {requestIsRunning ? (
                    <Button
                      type="button"
                      onClick={stopGeneration}
                      aria-label={t(language, "stop")}
                      title={t(language, "stopTitle")}
                      className="size-9 rounded-xl bg-foreground text-background hover:bg-foreground/80"
                    >
                      <Square aria-hidden="true" className="size-3.5 fill-current" />
                    </Button>
                  ) : (
                    <Button
                      type="submit"
                      disabled={!input.trim() || !isStorageReady}
                      aria-label={t(language, "send")}
                      title={t(language, "send")}
                      className="size-9 rounded-xl bg-primary text-primary-foreground shadow-sm shadow-primary/15 hover:bg-primary/90 disabled:bg-muted disabled:text-muted-foreground disabled:shadow-none"
                    >
                      <ArrowUp aria-hidden="true" className="size-4" strokeWidth={2.4} />
                    </Button>
                  )}
                </div>
              </form>
              <div className="mt-2 flex items-center justify-center gap-1.5 px-2 text-center text-[0.65rem] leading-5 text-muted-foreground">
                <ShieldCheck aria-hidden="true" className="hidden size-3 shrink-0 sm:block" />
                <span>{t(language, "footerDisclaimer")}</span>
              </div>
            </div>
          </div>
        </section>
      </main>

      <dialog
        ref={settingsDialogRef}
        aria-labelledby="settings-title"
        onClose={() => setIsSettingsOpen(false)}
        onClick={(event) => {
          if (event.target === event.currentTarget) setIsSettingsOpen(false)
        }}
        className="m-auto w-[min(92vw,420px)] rounded-2xl border border-border bg-card p-0 text-card-foreground shadow-2xl backdrop:bg-black/45"
      >
        <div className="flex items-start justify-between border-b border-border px-5 py-4">
          <div>
            <h2 id="settings-title" className="flex items-center gap-2 text-sm font-semibold text-foreground">
              <Settings2 aria-hidden="true" className="size-4 text-primary" />
              {t(language, "settingsTitle")}
            </h2>
            <p className="mt-1 text-xs leading-5 text-muted-foreground">
              {t(language, "settingsDescription")}
            </p>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            onClick={() => setIsSettingsOpen(false)}
            aria-label={t(language, "closeSettings")}
            className="text-muted-foreground"
          >
            <X />
          </Button>
        </div>
        <div className="px-5 py-5">
          <label htmlFor="top-k-setting" className="flex items-center justify-between text-sm font-medium text-foreground">
            {t(language, "topKLabel")}
            <span className="flex size-8 items-center justify-center rounded-lg bg-primary/10 text-sm font-semibold text-primary">
              {topK}
            </span>
          </label>
          <input
            id="top-k-setting"
            type="range"
            min={1}
            max={10}
            step={1}
            value={topK}
            onChange={(event) => setTopK(Number(event.target.value))}
            className="mt-4 w-full accent-primary"
          />
          <div className="mt-1 flex justify-between text-[0.68rem] text-muted-foreground">
            <span>{t(language, "oneSource")}</span>
            <span>{t(language, "tenSources")}</span>
          </div>
          <p className="mt-4 rounded-xl bg-muted px-3 py-2.5 text-xs leading-5 text-muted-foreground">
            {t(language, "topKHelp")}
          </p>
          <div className="mt-5 flex justify-end">
            <Button
              type="button"
              onClick={() => setIsSettingsOpen(false)}
              className="rounded-xl bg-primary px-4 text-primary-foreground hover:bg-primary/90"
            >
              {t(language, "done")}
            </Button>
          </div>
        </div>
      </dialog>
    </div>
  )
}
