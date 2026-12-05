import { useState, type ReactNode } from "react"
import { AlertTriangleIcon, ChevronDownIcon } from "lucide-react"

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { Label } from "@/components/ui/label"
import { api } from "@/lib/api"
import { useStore } from "@/lib/store"
import { cn } from "@/lib/utils"

export function Logo({ className }: { className?: string }) {
  return <img src="/icon.svg" alt="" className={cn("size-8", className)} />
}

export type Tone = "ok" | "warn" | "err" | "muted"

const TONE: Record<Tone, string> = {
  ok: "bg-success/15 text-success",
  warn: "bg-warning/15 text-warning",
  err: "bg-destructive/15 text-destructive",
  muted: "bg-muted text-muted-foreground",
}

export function StatusPill({ tone = "muted", children, className }: { tone?: Tone; children: ReactNode; className?: string }) {
  return (
    <Badge variant="secondary" className={cn("tabular", TONE[tone], className)}>
      {children}
    </Badge>
  )
}

export function Dot({ tone = "muted", pulse = false }: { tone?: Tone; pulse?: boolean }) {
  const color = {
    ok: "bg-success",
    warn: "bg-warning",
    err: "bg-destructive",
    muted: "bg-muted-foreground",
  }[tone]
  return (
    <span className="relative flex size-2">
      {pulse && <span className={cn("absolute inline-flex size-full animate-ping rounded-full opacity-60", color)} />}
      <span className={cn("relative inline-flex size-2 rounded-full", color)} />
    </span>
  )
}

/** Header chip: what the panel is doing right now. */
export function useStatus(): {
  text: string
  tone: Tone
  tip: string
  error: boolean
} {
  const { state, online, restarting } = useStore()
  if (restarting) return { text: restarting, tone: "warn", tip: "", error: false }
  if (!online)
    return {
      text: "Keine Verbindung",
      tone: "muted",
      tip: "Die Matrix antwortet gerade nicht.",
      error: false,
    }
  if (!state) return { text: "Verbinde…", tone: "muted", tip: "", error: false }
  if (state.updating) return { text: "Update läuft", tone: "warn", tip: "", error: false }
  if (state.display_error)
    return {
      text: "Matrix aus – Fehler",
      tone: "err",
      tip: state.display_error,
      error: true,
    }
  if (state.screen === "off")
    return {
      text: "Dunkel",
      tone: "muted",
      tip: "Die Matrix läuft, zeigt gerade aber nichts an (Modus „Aus“ oder Nachtruhe).",
      error: false,
    }
  return {
    text: "Läuft",
    tone: "ok",
    tip: `Die Matrix läuft · ${state.size[0]} × ${state.size[1]} LEDs`,
    error: false,
  }
}

/** Shown when the LED panel could not be started; the web UI keeps working. */
export function DisplayErrorAlert({ onCheck }: { onCheck?: () => void }) {
  const { state, restart } = useStore()
  if (!state?.display_error) return null
  const retry = async () => {
    try {
      await api("POST", "/api/display/retry")
    } catch {
      return
    }
    sessionStorage.setItem("panelApplied", "1")
    restart("Matrix wird neu gestartet…")
  }
  return (
    <Alert variant="destructive">
      <AlertTriangleIcon />
      <AlertTitle>Die Matrix zeigt gerade nichts an</AlertTitle>
      <AlertDescription>
        <p>{state.display_error}</p>
        <div className="mt-3 flex flex-wrap gap-2">
          {onCheck && (
            <Button variant="outline" size="sm" onClick={onCheck}>
              Panel prüfen
            </Button>
          )}
          <Button size="sm" onClick={retry}>
            Erneut versuchen
          </Button>
        </div>
      </AlertDescription>
    </Alert>
  )
}

/** A button that asks first. */
export function Confirm({
  title,
  description,
  action,
  destructive,
  onConfirm,
  children,
}: {
  title: string
  description: string
  action: string
  destructive?: boolean
  onConfirm: () => void
  children: ReactNode
}) {
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>{children}</AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{title}</AlertDialogTitle>
          <AlertDialogDescription>{description}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Abbrechen</AlertDialogCancel>
          <AlertDialogAction variant={destructive ? "destructive" : "default"} onClick={onConfirm}>
            {action}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

/** Label on the left, control on the right. */
export function Row({
  label,
  hint,
  hintLines,
  htmlFor,
  children,
}: {
  label: string
  hint?: string
  /** keep room for this many hint lines (for hints that change on their own) */
  hintLines?: number
  htmlFor?: string
  children: ReactNode
}) {
  return (
    <div className="flex items-center justify-between gap-4">
      <div className="grid gap-0.5">
        <Label htmlFor={htmlFor}>{label}</Label>
        {(hint || hintLines) && (
          <p className="text-sm text-muted-foreground" style={hintLines ? { minHeight: `${hintLines * 1.25}rem` } : undefined}>
            {hint}
          </p>
        )}
      </div>
      {children}
    </div>
  )
}

/** Native colour picker dressed as a swatch. Commits on change (when the picker closes). */
export function ColorSwatch({ value, onChange, label }: { value: string; onChange: (v: string) => void; label: string }) {
  const [local, setLocal] = useState<string | null>(null)
  return (
    <label className="relative inline-flex size-9 shrink-0 cursor-pointer overflow-hidden rounded-md ring-1 ring-input focus-within:ring-2 focus-within:ring-ring">
      <span className="size-full" style={{ background: local ?? value }} />
      <input
        type="color"
        aria-label={label}
        className="absolute inset-0 cursor-pointer opacity-0"
        value={(local ?? value).toLowerCase()}
        onInput={(e) => setLocal((e.target as HTMLInputElement).value)}
        onChange={(e) => {
          setLocal(null)
          onChange(e.target.value)
        }}
      />
    </label>
  )
}

export function PageTitle({ children, description, action }: { children: ReactNode; description?: ReactNode; action?: ReactNode }) {
  return (
    <div className="mb-8 flex items-end justify-between gap-4">
      <div className="grid gap-1">
        <h1 className="text-2xl font-semibold tracking-tight">{children}</h1>
        {description && <p className="text-muted-foreground">{description}</p>}
      </div>
      {action}
    </div>
  )
}

/**
 * The one section layout of the web UI (settings pattern): title, status and a short
 * description on the left, the controls in one panel on the right; stacked where the
 * section itself is narrow (a container query, so it also fits beside the settings list). Actions sit at the bottom of the panel, the main one on the right.
 */
export function Section({
  title,
  description,
  status,
  footer,
  footerStart,
  children,
  className,
}: {
  title: ReactNode
  description?: ReactNode
  status?: ReactNode
  footer?: ReactNode
  /** footer content on the left (a note or a secondary action) */
  footerStart?: ReactNode
  children?: ReactNode
  className?: string
}) {
  return (
    <section className={cn("@container border-t py-8 first:border-t-0 first:pt-0 last:pb-0", className)}>
      <div className="grid gap-x-10 gap-y-4 @3xl:grid-cols-[14rem_minmax(0,1fr)]">
        <div className="grid content-start gap-1.5">
          <h2 className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-base font-semibold">
            {title}
            {status}
          </h2>
          {description && <p className="text-sm leading-relaxed text-muted-foreground">{description}</p>}
        </div>
        {(children || footer || footerStart) && (
          <div className="grid content-start gap-5 rounded-2xl bg-card p-5">
            {children}
            {(footer || footerStart) && (
              <div className="-mx-5 -mb-1 flex flex-wrap items-center gap-2 border-t px-5 pt-4">
                {footerStart}
                <span className="flex-1" />
                {footer}
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  )
}

/** The one way to fold away rarely needed settings. */
export function Disclosure({
  label,
  children,
  open,
  onOpenChange,
  defaultOpen,
}: {
  label: string
  children: ReactNode
  open?: boolean
  onOpenChange?: (v: boolean) => void
  defaultOpen?: boolean
}) {
  return (
    <Collapsible open={open} onOpenChange={onOpenChange} defaultOpen={defaultOpen} className="group/disclosure -mx-2">
      <CollapsibleTrigger className="flex w-full items-center justify-between rounded-md px-2 py-2 text-sm font-medium text-muted-foreground transition-colors hover:bg-muted/60 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
        {label}
        <ChevronDownIcon className="size-4 transition-transform group-data-[state=open]/disclosure:rotate-180" />
      </CollapsibleTrigger>
      <CollapsibleContent className="grid gap-4 px-2 pt-3">{children}</CollapsibleContent>
    </Collapsible>
  )
}

/** A sentence on the left, its button on the right. */
export function ActionRow({ text, children }: { text: ReactNode; children: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4">
      <p className="text-sm text-muted-foreground">{text}</p>
      <div className="flex shrink-0 gap-2">{children}</div>
    </div>
  )
}

/** One choice out of a few, as an inverted pill: the one segmented control of the UI. */
export function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T
  options: readonly (readonly [T, string])[]
  onChange: (v: T) => void
  label: string
}) {
  return (
    <div role="radiogroup" aria-label={label} className="flex gap-1 rounded-full bg-secondary p-1">
      {options.map(([id, text]) => (
        <button
          key={id}
          type="button"
          role="radio"
          aria-checked={value === id}
          onClick={() => value !== id && onChange(id)}
          className={cn(
            "min-h-10 flex-auto rounded-full px-3 text-sm font-medium whitespace-nowrap text-muted-foreground transition-colors hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
            value === id && "bg-foreground text-background hover:text-background",
          )}
        >
          {text}
        </button>
      ))}
    </div>
  )
}
