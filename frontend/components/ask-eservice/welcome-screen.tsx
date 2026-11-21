import Image from "next/image"
import {
  BookOpenText,
  CalendarDays,
  ClipboardList,
  KeyRound,
  ShieldCheck,
} from "lucide-react"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { getQuickPrompts, t, type Language } from "@/lib/i18n"

const suggestionIcons = [BookOpenText, KeyRound, CalendarDays, ClipboardList]

export function WelcomeScreen({
  language,
  onPrompt,
}: {
  language: Language
  onPrompt: (question: string) => void
}) {
  const prompts = getQuickPrompts(language)

  return (
    <div className="welcome-content mx-auto flex min-h-0 w-full max-w-3xl flex-1 flex-col items-center justify-center overflow-y-auto px-5 py-6 sm:px-8 sm:py-10">
      <div className="welcome-mark mb-5 flex size-16 items-center justify-center rounded-2xl bg-card p-2 shadow-lg shadow-primary/10 border border-border">
        <Image
          src="/icon-512.png"
          alt="AskEService"
          width={56}
          height={56}
          className="size-14 object-contain"
          priority
        />
      </div>
      <p className="welcome-eyebrow mb-2 text-xs font-semibold uppercase tracking-[0.18em] text-primary">
        {t(language, "welcomeEyebrow")}
      </p>
      <h1 className="welcome-title text-center text-2xl font-semibold tracking-tight text-foreground sm:text-[2rem]">
        {t(language, "welcomeTitle")}
      </h1>
      <p className="welcome-description mt-3 max-w-lg text-center text-sm leading-6 text-muted-foreground sm:text-base">
        {t(language, "welcomeDescription")}
      </p>

      <div className="welcome-prompts mt-7 grid w-full grid-cols-1 gap-3 sm:grid-cols-2 sm:mt-9">
        {prompts.map((question, index) => {
          const Icon = suggestionIcons[index]
          return (
            <button
              key={question}
              type="button"
              onClick={() => onPrompt(question)}
              className="welcome-prompt-card group flex min-h-[82px] items-start gap-3 rounded-2xl border border-border bg-card p-4 text-left shadow-sm shadow-black/[0.02] transition-all hover:-translate-y-0.5 hover:border-primary/30 hover:bg-accent hover:shadow-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background"
            >
              <span className="welcome-prompt-icon mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-xl bg-muted text-muted-foreground transition-colors group-hover:bg-primary/10 group-hover:text-primary">
                <Icon aria-hidden="true" className="size-4" />
              </span>
              <span className="pt-1 text-sm font-medium leading-5 text-card-foreground">
                {question}
              </span>
            </button>
          )
        })}
      </div>

      <Alert className="welcome-disclaimer mt-5 flex w-full max-w-xl items-center gap-2.5 rounded-xl border-primary/20 bg-primary/5 px-4 py-3 text-foreground [&>svg]:size-4 [&>svg]:text-primary sm:mt-7">
        <ShieldCheck aria-hidden="true" />
        <AlertDescription className="text-xs leading-5 text-muted-foreground">
          {t(language, "disclaimer")}
        </AlertDescription>
      </Alert>
    </div>
  )
}
