import { StrictMode, useEffect, useState } from "react"
import { createRoot } from "react-dom/client"
import { HomeIcon, MonitorIcon, SettingsIcon, SlidersHorizontalIcon } from "lucide-react"
import { toast } from "sonner"

import "./index.css"
import { Dot, Logo, useStatus } from "@/components/common"
import { Onboarding } from "@/components/onboarding"
import { Toaster } from "@/components/ui/sonner"
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip"
import { registerServiceWorker } from "@/lib/pwa"
import { StoreProvider, useStore } from "@/lib/store"
import { cn } from "@/lib/utils"
import { DisplayPage } from "@/pages/display"
import { SetupPage } from "@/pages/setup"
import { StartPage } from "@/pages/start"
import { SystemPage } from "@/pages/system"

const TABS = [
  { id: "start", label: "Start", icon: HomeIcon },
  { id: "display", label: "Anzeige", icon: MonitorIcon },
  { id: "setup", label: "Einrichtung", icon: SlidersHorizontalIcon },
  { id: "system", label: "System", icon: SettingsIcon },
] as const
type Tab = (typeof TABS)[number]["id"]

const fromHash = (): Tab => {
  const t = location.hash.slice(1)
  return (TABS.some((x) => x.id === t) ? t : "start") as Tab
}

// messages from redirects (login, Spotify) arrive as query parameters
const q = new URLSearchParams(location.search)
const spotifyResult = q.get("spotify")
const welcome = q.get("welcome")
if (q.toString()) history.replaceState(null, "", location.pathname + location.hash)

function StatusChip({ go }: { go: (t: Tab) => void }) {
  const s = useStatus()
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          onClick={() => s.error && go("setup")}
          className={cn(
            "inline-flex h-7 items-center gap-2 rounded-full border px-3 text-xs font-medium whitespace-nowrap",
            s.error ? "cursor-pointer border-destructive/40 text-destructive" : "cursor-default text-muted-foreground",
          )}
          aria-live="polite"
        >
          <Dot tone={s.tone} pulse={s.tone === "warn"} />
          {s.text}
        </button>
      </TooltipTrigger>
      {s.tip && <TooltipContent className="max-w-xs">{s.tip}</TooltipContent>}
    </Tooltip>
  )
}

function App() {
  const { state } = useStore()
  const [tab, setTab] = useState<Tab>(fromHash)

  useEffect(() => {
    const on = () => setTab(fromHash())
    window.addEventListener("hashchange", on)
    return () => window.removeEventListener("hashchange", on)
  }, [])
  useEffect(() => {
    if (spotifyResult === "ok") toast.success("Spotify ist verbunden")
    else if (spotifyResult) toast.error("Spotify-Anmeldung hat nicht geklappt")
    if (welcome) toast.success("Eingerichtet – willkommen!")
  }, [])

  const go = (t: Tab) => {
    history.replaceState(null, "", t === "start" ? location.pathname : `#${t}`)
    setTab(t)
    window.scrollTo({ top: 0 })
  }
  const needsSpotify = state && ["unconfigured", "unlinked", "relink"].includes(state.spotify)
  const badge: Partial<Record<Tab, boolean>> = { setup: !!needsSpotify || !!state?.display_error }

  if (state && !state.settings.system.onboarded) return <Onboarding />

  return (
    <div className="min-h-svh pb-24 md:pb-10">
      <header className="sticky top-0 z-40 border-b bg-background/85 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-6xl items-center gap-3 px-4">
          <a href="/" onClick={(e) => (e.preventDefault(), go("start"))} className="flex min-w-0 items-center gap-2.5">
            <Logo className="size-7" />
            <span className="truncate font-semibold tracking-tight">{state?.settings.system.name ?? "Matrix"}</span>
          </a>
          <StatusChip go={go} />
          <span className="flex-1" />
          <nav className="hidden items-center gap-1 md:flex" aria-label="Bereiche">
            {TABS.map((t) => (
              <button
                key={t.id}
                onClick={() => go(t.id)}
                aria-current={tab === t.id ? "page" : undefined}
                className={cn(
                  "relative rounded-md px-3 py-1.5 text-sm font-medium text-muted-foreground transition-colors hover:text-foreground",
                  tab === t.id && "bg-muted text-foreground",
                )}
              >
                {t.label}
                {badge[t.id] && <span className="absolute top-1 right-1 size-1.5 rounded-full bg-warning" />}
              </button>
            ))}
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-6 md:py-8">
        {tab === "start" && <StartPage go={(t) => go(t as Tab)} />}
        {tab === "display" && <DisplayPage />}
        {tab === "setup" && <SetupPage />}
        {tab === "system" && <SystemPage />}
      </main>

      <nav
        className="fixed inset-x-0 bottom-0 z-40 grid grid-cols-4 border-t bg-background/90 pb-[env(safe-area-inset-bottom)] backdrop-blur-md md:hidden"
        aria-label="Bereiche"
      >
        {TABS.map((t) => (
          <button
            key={t.id}
            onClick={() => go(t.id)}
            aria-current={tab === t.id ? "page" : undefined}
            className={cn(
              "relative flex flex-col items-center gap-1 py-2.5 text-[11px] font-medium text-muted-foreground",
              tab === t.id && "text-foreground",
            )}
          >
            <t.icon className={cn("size-5", tab === t.id && "text-primary")} />
            {t.label}
            {badge[t.id] && <span className="absolute top-2 left-[calc(50%+8px)] size-1.5 rounded-full bg-warning" />}
          </button>
        ))}
      </nav>
    </div>
  )
}

registerServiceWorker()

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <StoreProvider>
      <TooltipProvider delayDuration={300}>
        <App />
        <Toaster />
      </TooltipProvider>
    </StoreProvider>
  </StrictMode>,
)
