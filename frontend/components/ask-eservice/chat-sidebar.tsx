"use client"

import { useMemo, useState } from "react"
import Image from "next/image"
import {
  Check,
  CircleHelp,
  PanelLeftClose,
  Pencil,
  Plus,
  Search,
  Settings2,
  Trash2,
  X,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"
import type { Conversation } from "@/lib/chat-types"
import { t, type Language } from "@/lib/i18n"

export type BackendStatus = "healthy" | "unreachable" | "checking"

interface ChatSidebarProps {
  conversations: Conversation[]
  activeConversationId: string | null
  isOpen: boolean
  isCollapsed: boolean
  backendStatus: BackendStatus
  language: Language
  onClose: () => void
  onToggleSidebar: () => void
  onNewConversation: () => void
  onSelectConversation: (id: string) => void
  onRenameConversation: (id: string, title: string) => void
  onDeleteConversation: (id: string) => void
  onOpenSettings: () => void
}

function groupByRecency(conversations: Conversation[], language: Language) {
  const now = new Date()
  const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const weekStart = todayStart - 6 * 24 * 60 * 60 * 1000
  const groups = [
    { title: t(language, "today"), items: [] as Conversation[] },
    { title: t(language, "lastSevenDays"), items: [] as Conversation[] },
    { title: t(language, "older"), items: [] as Conversation[] },
  ]

  for (const conversation of conversations) {
    const timestamp = new Date(conversation.updatedAt).getTime()
    if (!Number.isFinite(timestamp)) {
      groups[2].items.push(conversation)
    } else if (timestamp >= todayStart) {
      groups[0].items.push(conversation)
    } else if (timestamp >= weekStart) {
      groups[1].items.push(conversation)
    } else {
      groups[2].items.push(conversation)
    }
  }

  return groups
}

export function ChatSidebar({
  conversations,
  activeConversationId,
  isOpen,
  isCollapsed,
  backendStatus,
  language,
  onClose,
  onToggleSidebar,
  onNewConversation,
  onSelectConversation,
  onRenameConversation,
  onDeleteConversation,
  onOpenSettings,
}: ChatSidebarProps) {
  const [search, setSearch] = useState("")
  const [renamingId, setRenamingId] = useState<string | null>(null)
  const [renameValue, setRenameValue] = useState("")

  const groupedConversations = useMemo(() => {
    const query = search.trim().toLocaleLowerCase(language === "fr" ? "fr-FR" : "en-US")
    const visible = query
      ? conversations.filter((conversation) =>
          conversation.title
            .toLocaleLowerCase(language === "fr" ? "fr-FR" : "en-US")
            .includes(query),
        )
      : conversations
    return groupByRecency(visible, language)
  }, [conversations, language, search])

  function beginRename(conversation: Conversation) {
    setRenamingId(conversation.id)
    setRenameValue(conversation.title)
  }

  function finishRename(id: string) {
    const title = renameValue.trim()
    if (title) onRenameConversation(id, title)
    setRenamingId(null)
  }

  const statusLabel =
    backendStatus === "healthy"
      ? t(language, "backendConnected")
      : backendStatus === "unreachable"
        ? t(language, "backendUnavailable")
        : t(language, "checkingBackend")

  return (
    <aside
      id="conversation-sidebar"
      aria-label={t(language, "history")}
      className={cn(
        "fixed inset-y-0 left-0 z-40 flex w-[min(86vw,304px)] shrink-0 flex-col border-r border-border bg-card transition-[transform,width] duration-300 ease-out md:relative md:z-auto md:translate-x-0",
        isOpen ? "translate-x-0" : "-translate-x-full",
        isCollapsed
          ? "md:w-0 md:min-w-0 md:overflow-hidden md:border-r-0"
          : "md:w-[286px] md:min-w-[286px]",
      )}
    >
      <div className="flex h-[68px] shrink-0 items-center justify-between px-5">
        <button
          type="button"
          onClick={() => {
            onNewConversation()
            onClose()
          }}
          className="flex items-center gap-2.5 rounded-lg text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          aria-label={`AskEService, ${t(language, "newConversation").toLocaleLowerCase(language === "fr" ? "fr-FR" : "en-US")}`}
        >
          <div className="flex size-8 shrink-0 items-center justify-center rounded-xl bg-white p-0.5 shadow-sm border border-border/40 overflow-hidden">
            <Image
              src="/ensah-logo.png"
              alt="Logo ENSAH"
              width={28}
              height={28}
              className="size-full object-contain"
              priority
            />
          </div>
          <div className="flex flex-col">
            <span className="text-[0.95rem] font-bold tracking-tight text-foreground">
              Ask<span className="text-sky-500">E</span>Service
            </span>
            <span className="text-[0.62rem] font-medium tracking-wider text-muted-foreground uppercase">
              ENSAH
            </span>
          </div>
        </button>
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          onClick={onToggleSidebar}
          aria-label={t(language, "closeSidebar")}
          title={t(language, "closeSidebar")}
          className="text-muted-foreground hover:text-foreground"
        >
          <PanelLeftClose />
        </Button>
      </div>

      <div className="px-3 pb-4">
        <Button
          type="button"
          onClick={() => {
            onNewConversation()
            onClose()
          }}
          className="h-10 w-full justify-start gap-2.5 rounded-xl bg-primary px-3 text-sm font-medium text-primary-foreground shadow-sm shadow-primary/15 hover:bg-primary/90"
        >
          <Plus data-icon="inline-start" />
          {t(language, "newConversation")}
        </Button>
      </div>

      <div className="px-3 pb-3">
        <label className="relative block">
          <span className="sr-only">{t(language, "searchConversation")}</span>
          <Search
            aria-hidden="true"
            className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
          />
          <input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder={t(language, "search")}
            type="search"
            className="h-9 w-full rounded-xl border border-input bg-muted/50 pl-9 pr-9 text-sm text-foreground outline-none transition placeholder:text-muted-foreground focus:border-ring focus:bg-background focus:ring-3 focus:ring-ring/20"
          />
          {search && (
            <button
              type="button"
              onClick={() => setSearch("")}
              aria-label={t(language, "clearSearch")}
              className="absolute right-2 top-1/2 flex size-6 -translate-y-1/2 items-center justify-center rounded-md text-muted-foreground hover:bg-accent hover:text-foreground"
            >
              <X aria-hidden="true" className="size-3.5" />
            </button>
          )}
        </label>
      </div>

      <nav className="min-h-0 flex-1 overflow-y-auto px-3 pb-4" aria-label={t(language, "history")}>
        {groupedConversations.every((group) => group.items.length === 0) ? (
          <div className="px-3 py-8 text-center">
            <p className="text-xs leading-5 text-muted-foreground">
              {search ? t(language, "noSearchResults") : t(language, "emptyHistory")}
            </p>
          </div>
        ) : (
          <div className="flex flex-col gap-5">
            {groupedConversations.map(
              (group) =>
                group.items.length > 0 && (
                  <section key={group.title} aria-label={group.title}>
                    <h2 className="mb-1.5 px-2 text-[0.67rem] font-semibold uppercase tracking-[0.12em] text-muted-foreground">
                      {group.title}
                    </h2>
                    <ul className="flex flex-col gap-0.5">
                      {group.items.map((conversation) => {
                        const active = conversation.id === activeConversationId
                        const isRenaming = conversation.id === renamingId

                        return (
                          <li key={conversation.id}>
                            <div
                              className={cn(
                                "group flex min-h-9 items-center gap-1 rounded-lg px-2 transition-colors",
                                active
                                  ? "bg-primary/10 text-primary"
                                  : "text-muted-foreground hover:bg-muted",
                              )}
                            >
                              {isRenaming ? (
                                <input
                                  autoFocus
                                  value={renameValue}
                                  onChange={(event) => setRenameValue(event.target.value)}
                                  onBlur={() => finishRename(conversation.id)}
                                  onKeyDown={(event) => {
                                    if (event.key === "Enter") {
                                      event.preventDefault()
                                      finishRename(conversation.id)
                                    }
                                    if (event.key === "Escape") setRenamingId(null)
                                  }}
                                  aria-label={t(language, "renameTitle")}
                                  className="h-7 min-w-0 flex-1 rounded-md border border-input bg-background px-2 text-xs text-foreground outline-none focus:ring-2 focus:ring-ring/30"
                                />
                              ) : (
                                <button
                                  type="button"
                                  onClick={() => {
                                    onSelectConversation(conversation.id)
                                    onClose()
                                  }}
                                  aria-current={active ? "page" : undefined}
                                  className="min-w-0 flex-1 truncate py-2 text-left text-xs font-medium"
                                  title={conversation.title}
                                >
                                  {conversation.title === "Nouvelle conversation" && language === "en"
                                    ? t(language, "newConversation")
                                    : conversation.title}
                                </button>
                              )}
                              {isRenaming ? (
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="icon-xs"
                                  onMouseDown={(event) => event.preventDefault()}
                                  onClick={() => finishRename(conversation.id)}
                                  aria-label={t(language, "saveTitle")}
                                  title={t(language, "saveTitle")}
                                >
                                  <Check />
                                </Button>
                              ) : (
                                <div className="flex shrink-0 items-center opacity-100 transition-opacity sm:opacity-0 sm:group-hover:opacity-100 sm:group-focus-within:opacity-100">
                                  <Button
                                    type="button"
                                    variant="ghost"
                                    size="icon-xs"
                                    onClick={() => beginRename(conversation)}
                                    aria-label={`${t(language, "rename")} ${conversation.title}`}
                                    title={t(language, "rename")}
                                    className="text-muted-foreground hover:text-primary"
                                  >
                                    <Pencil />
                                  </Button>
                                  <Button
                                    type="button"
                                    variant="ghost"
                                    size="icon-xs"
                                    onClick={() => onDeleteConversation(conversation.id)}
                                    aria-label={`${t(language, "delete")} ${conversation.title}`}
                                    title={t(language, "delete")}
                                    className="text-muted-foreground hover:text-destructive"
                                  >
                                    <Trash2 />
                                  </Button>
                                </div>
                              )}
                            </div>
                          </li>
                        )
                      })}
                    </ul>
                  </section>
                ),
            )}
          </div>
        )}
      </nav>

      <footer className="shrink-0 border-t border-border p-3">
        <Button
          type="button"
          variant="ghost"
          onClick={onOpenSettings}
          className="h-9 w-full justify-start gap-2.5 rounded-lg px-2.5 text-xs font-medium text-muted-foreground hover:bg-muted hover:text-foreground"
        >
          <Settings2 data-icon="inline-start" />
          {t(language, "settings")}
        </Button>
        <div
          className="mt-1 flex h-9 items-center gap-2.5 rounded-lg px-2.5 text-xs text-muted-foreground"
          title={statusLabel}
          role="status"
          aria-label={statusLabel}
        >
          <span
            aria-hidden="true"
            className={cn(
              "size-2 rounded-full",
              backendStatus === "healthy"
                ? "bg-emerald-500 shadow-[0_0_0_3px_rgba(16,185,129,0.12)]"
                : backendStatus === "unreachable"
                  ? "bg-red-500 shadow-[0_0_0_3px_rgba(239,68,68,0.1)]"
                  : "animate-pulse bg-amber-400",
            )}
          />
          <span>{statusLabel}</span>
          <CircleHelp aria-hidden="true" className="ml-auto size-3.5 text-muted-foreground" />
        </div>
      </footer>
    </aside>
  )
}
