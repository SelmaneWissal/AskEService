import { useState } from "react"
import Image from "next/image"
import {
  AlertCircle,
  Check,
  Copy,
  ExternalLink,
  FileText,
  MessageSquare,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react"
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Bubble, BubbleContent } from "@/components/ui/bubble"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Message,
  MessageAvatar,
  MessageContent,
  MessageFooter,
  MessageHeader,
} from "@/components/ui/message"
import { AnswerMarkdown } from "@/components/ask-eservice/answer-markdown"
import type { ChatMessage } from "@/lib/chat-types"
import { t, type Language } from "@/lib/i18n"
import { cn } from "@/lib/utils"

function formatTime(value: string, language: Language) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ""
  return new Intl.DateTimeFormat(language === "fr" ? "fr-FR" : "en-US", {
    hour: "2-digit",
    minute: "2-digit",
  }).format(date)
}

function safeExternalUrl(value: string) {
  try {
    const url = new URL(value)
    return url.protocol === "https:" || url.protocol === "http:" ? url.href : null
  } catch {
    return null
  }
}

function relevancePercent(score: number) {
  const percent = score <= 1 ? score * 100 : score
  return Math.max(0, Math.min(100, Math.round(percent)))
}

export function ChatMessageView({
  message,
  language,
  onFeedback,
}: {
  message: ChatMessage
  language: Language
  onFeedback?: (
    messageId: string,
    rating: "thumbs_up" | "thumbs_down",
    comment?: string,
  ) => void
}) {
  const [copied, setCopied] = useState(false)
  const [showCommentInput, setShowCommentInput] = useState(false)
  const [commentText, setCommentText] = useState(message.feedbackComment ?? "")
  const [commentSubmitted, setCommentSubmitted] = useState(false)

  if (message.role === "user") {
    return (
      <Message align="end" className="items-end">
        <MessageContent className="max-w-[min(88%,44rem)] gap-1.5">
          <Bubble align="end" variant="tinted" className="max-w-full">
            <BubbleContent className="whitespace-pre-wrap px-4 py-3 text-[0.925rem] leading-7">
              {message.content}
            </BubbleContent>
          </Bubble>
          <MessageFooter className="px-1">
            <time dateTime={message.createdAt}>{formatTime(message.createdAt, language)}</time>
          </MessageFooter>
        </MessageContent>
      </Message>
    )
  }

  const normalizedContent = message.content
    .trim()
    .toLocaleLowerCase(language === "fr" ? "fr-FR" : "en-US")
    .replace(/[.!?\s]+$/g, "")
  const expectedNotFound = t(language, "notFoundAnswer")
    .toLocaleLowerCase(language === "fr" ? "fr-FR" : "en-US")
    .replace(/[.!?\s]+$/g, "")
  const notFound = message.found === false || normalizedContent === expectedNotFound

  async function copyAnswer() {
    try {
      await navigator.clipboard.writeText(message.content)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      setCopied(false)
    }
  }

  return (
    <Message align="start" className="items-start">
      <MessageAvatar className="mt-0.5 size-8 self-start rounded-xl overflow-hidden bg-primary/10 p-0.5 shadow-sm shadow-primary/10">
        <Image
          src="/icon-192.png"
          alt="AskEService"
          width={32}
          height={32}
          className="size-full object-contain"
        />
      </MessageAvatar>
      <MessageContent className="gap-2">
        <MessageHeader className="gap-2 px-0 text-[0.72rem]">
          <span className="font-semibold text-foreground">{t(language, "assistant")}</span>
          <span aria-hidden="true" className="size-1 rounded-full bg-muted-foreground/50" />
          <time dateTime={message.createdAt}>{formatTime(message.createdAt, language)}</time>
          {message.model && <span className="truncate font-normal">· {message.model}</span>}
        </MessageHeader>

        {message.error ? (
          <Alert variant="destructive" className="max-w-2xl rounded-xl border-destructive/20 bg-destructive/10 px-4 py-3">
            <AlertCircle aria-hidden="true" />
            <AlertTitle>{t(language, "answerFailed")}</AlertTitle>
            <AlertDescription>{message.content}</AlertDescription>
          </Alert>
        ) : (
          <>
            {notFound && (
              <Alert className="max-w-2xl rounded-xl border-amber-500/25 bg-amber-500/10 px-4 py-3 text-foreground [&>svg]:text-amber-500">
                <AlertCircle aria-hidden="true" />
                <AlertTitle className="text-sm">{t(language, "notFoundTitle")}</AlertTitle>
                <AlertDescription className="text-muted-foreground">
                  {t(language, "notFoundDescription")}
                </AlertDescription>
              </Alert>
            )}
            <Bubble variant="ghost" className="w-full max-w-3xl">
              <BubbleContent className="w-full max-w-full px-0 py-0">
                <AnswerMarkdown content={message.content} />
                {message.warning && (
                  <p className="mt-3 border-l-2 border-amber-500/60 pl-3 text-xs leading-5 text-amber-600">
                    {message.warning}
                  </p>
                )}
              </BubbleContent>
            </Bubble>

            {!!message.sources?.length && (
              <Accordion className="w-full max-w-2xl rounded-xl border border-border bg-card px-3">
                <AccordionItem value={`sources-${message.id}`} className="border-0">
                  <AccordionTrigger className="gap-3 py-3 text-xs font-semibold text-muted-foreground hover:no-underline">
                    <span className="flex items-center gap-2">
                      <FileText aria-hidden="true" className="size-3.5 text-primary" />
                      {t(language, "sourcesCited")}
                      <Badge variant="secondary" className="h-5 rounded-full px-2 text-[0.65rem]">
                        {message.sources.length}
                      </Badge>
                    </span>
                  </AccordionTrigger>
                  <AccordionContent className="pb-3">
                    <div className="flex flex-col gap-2">
                      {message.sources.map((source, index) => {
                        const url = safeExternalUrl(source.url)

                        return (
                          <article
                            key={source.chunk_id || `${source.title}-${index}`}
                            className="flex flex-col gap-2 rounded-lg border border-border bg-muted/60 p-3 sm:flex-row sm:items-center sm:justify-between"
                          >
                            <div className="flex min-w-0 items-start gap-2.5">
                              <FileText aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
                              <div className="min-w-0">
                                <p className="break-words text-xs font-medium leading-5 text-foreground">
                                  {source.title || t(language, "officialDocument")}
                                </p>
                                {url ? (
                                  <a
                                    href={url}
                                    target="_blank"
                                    rel="noreferrer noopener"
                                    className="mt-1 inline-flex max-w-full items-center gap-1 truncate text-[0.7rem] font-medium text-primary hover:opacity-80"
                                  >
                                    <span className="truncate">{t(language, "openSource")}</span>
                                    <ExternalLink aria-hidden="true" className="size-3 shrink-0" />
                                  </a>
                                ) : (
                                  <span className="mt-1 block text-[0.7rem] text-muted-foreground">
                                    {t(language, "linkUnavailable")}
                                  </span>
                                )}
                              </div>
                            </div>
                            {typeof source.score === "number" && Number.isFinite(source.score) && (
                              <Badge
                                variant="outline"
                                className="w-fit shrink-0 rounded-full border-primary/20 bg-primary/10 text-[0.65rem] font-medium text-primary"
                              >
                                {t(language, "relevance")}: {relevancePercent(source.score)}%
                              </Badge>
                            )}
                          </article>
                        )
                      })}
                    </div>
                  </AccordionContent>
                </AccordionItem>
              </Accordion>
            )}

            <MessageFooter className="gap-1 px-0 items-center">
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="h-7 gap-1.5 px-2 text-[0.7rem] text-muted-foreground hover:text-foreground"
                onClick={copyAnswer}
                aria-label={copied ? t(language, "answerCopied") : t(language, "copyAnswer")}
                title={copied ? t(language, "copied") : t(language, "copyAnswer")}
              >
                {copied ? <Check data-icon="inline-start" /> : <Copy data-icon="inline-start" />}
                {copied ? t(language, "copied") : t(language, "copy")}
              </Button>

              <div className="flex items-center gap-0.5 ml-1">
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className={cn(
                    "h-7 w-7 p-0 text-muted-foreground hover:text-foreground",
                    message.feedback === "thumbs_up" && "text-emerald-600 hover:text-emerald-700 bg-emerald-500/10",
                  )}
                  onClick={() => {
                    if (!message.feedback) {
                      onFeedback?.(message.id, "thumbs_up")
                      setShowCommentInput(true)
                    }
                  }}
                  aria-label={t(language, "thumbsUp")}
                  title={t(language, "thumbsUp")}
                  disabled={!!message.feedback && !showCommentInput}
                >
                  <ThumbsUp className="size-3.5" />
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className={cn(
                    "h-7 w-7 p-0 text-muted-foreground hover:text-foreground",
                    message.feedback === "thumbs_down" && "text-rose-600 hover:text-rose-700 bg-rose-500/10",
                  )}
                  onClick={() => {
                    if (!message.feedback) {
                      onFeedback?.(message.id, "thumbs_down")
                      setShowCommentInput(true)
                    }
                  }}
                  aria-label={t(language, "thumbsDown")}
                  title={t(language, "thumbsDown")}
                  disabled={!!message.feedback && !showCommentInput}
                >
                  <ThumbsDown className="size-3.5" />
                </Button>

                {message.feedback && (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-7 w-7 p-0 text-muted-foreground hover:text-foreground"
                    onClick={() => setShowCommentInput((prev) => !prev)}
                    aria-label={t(language, "addCommentPrompt")}
                    title={t(language, "addCommentPrompt")}
                  >
                    <MessageSquare className="size-3.5" />
                  </Button>
                )}
              </div>

              {message.feedback && !showCommentInput && (
                <span className="text-[0.68rem] text-muted-foreground italic ml-1">
                  {commentSubmitted || message.feedbackComment
                    ? t(language, "commentSent")
                    : t(language, "feedbackSent")}
                </span>
              )}

              {typeof message.latencyMs === "number" && (
                <span className="text-[0.65rem] text-muted-foreground/60 ml-auto">
                  {message.latencyMs} ms
                </span>
              )}
            </MessageFooter>

            {showCommentInput && (
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  if (commentText.trim() && message.feedback) {
                    onFeedback?.(message.id, message.feedback, commentText.trim())
                    setCommentSubmitted(true)
                  }
                  setShowCommentInput(false)
                }}
                className="mt-2 flex w-full max-w-xl flex-col gap-2 rounded-xl border border-border/80 bg-muted/30 p-2.5 text-xs animate-in fade-in duration-200"
              >
                <div className="flex items-center justify-between">
                  <label
                    htmlFor={`comment-${message.id}`}
                    className="text-[0.72rem] font-medium text-foreground"
                  >
                    {t(language, "addCommentPrompt")}
                  </label>
                  <span className="text-[0.65rem] text-muted-foreground">
                    {commentText.length}/500
                  </span>
                </div>
                <textarea
                  id={`comment-${message.id}`}
                  rows={2}
                  maxLength={500}
                  value={commentText}
                  onChange={(e) => setCommentText(e.target.value)}
                  placeholder={t(language, "commentPlaceholder")}
                  className="w-full resize-none rounded-lg border border-input bg-background px-2.5 py-1.5 text-xs text-foreground placeholder:text-muted-foreground/60 outline-none focus:border-primary focus:ring-1 focus:ring-primary"
                  autoFocus
                />
                <div className="flex items-center justify-end gap-1.5">
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-6 px-2 text-[0.68rem] text-muted-foreground hover:text-foreground"
                    onClick={() => setShowCommentInput(false)}
                  >
                    {t(language, "skipComment")}
                  </Button>
                  <Button
                    type="submit"
                    variant="default"
                    size="sm"
                    disabled={!commentText.trim()}
                    className="h-6 gap-1 px-2.5 text-[0.68rem]"
                  >
                    {t(language, "sendComment")}
                  </Button>
                </div>
              </form>
            )}

            {message.feedbackComment && !showCommentInput && (
              <p className="mt-1 text-[0.7rem] text-muted-foreground italic border-l-2 border-primary/40 pl-2">
                &ldquo;{message.feedbackComment}&rdquo;
              </p>
            )}
          </>
        )}
      </MessageContent>
    </Message>
  )
}

export function AssistantLoadingMessage({ language }: { language: Language }) {
  return (
    <Message align="start" className="items-start" aria-live="polite">
      <MessageAvatar className="mt-0.5 size-8 self-start rounded-xl overflow-hidden bg-primary/10 p-0.5 shadow-sm shadow-primary/10">
        <Image
          src="/icon-192.png"
          alt="AskEService"
          width={32}
          height={32}
          className="size-full object-contain animate-pulse"
        />
      </MessageAvatar>
      <MessageContent className="gap-2">
        <MessageHeader className="px-0 text-[0.72rem]">
          <span className="font-semibold text-foreground">{t(language, "assistant")}</span>
        </MessageHeader>
        <div className="flex items-center gap-2 rounded-xl border border-border bg-card px-4 py-3">
          <span className="flex items-center gap-1.5" aria-hidden="true">
            <Skeleton className="size-1.5 rounded-full bg-primary" />
            <Skeleton className="size-1.5 rounded-full bg-primary/80" />
            <Skeleton className="size-1.5 rounded-full bg-primary/60" />
          </span>
          <span className="sr-only">{t(language, "loadingAnswer")}</span>
          <span className="text-xs text-muted-foreground">{t(language, "searchingSources")}</span>
        </div>
      </MessageContent>
    </Message>
  )
}
