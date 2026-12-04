import type { ReactNode } from "react"
import { ChevronLeftIcon, ChevronRightIcon } from "lucide-react"

import { Dot, PageTitle, Section, type Tone } from "@/components/common"
import { PanelMatchCard } from "@/components/panel-match"
import { SPOTIFY_STATUS, SpotifyPill, SpotifySetup, useSetupInfo } from "@/components/spotify"
import { TrustCard } from "@/components/trust"
import type { AppState as State, SetupInfo } from "@/lib/api"
import { go } from "@/lib/nav"
import { useStore } from "@/lib/store"
import { cn } from "@/lib/utils"
import { HomeAssistantCard, PanelCard } from "@/pages/setup"
import { AccessCard, DeviceCard, HelpCard, NewsCard, PowerCard, UpdateCard } from "@/pages/system"

type Area = {
  id: string
  label: string
  description: string
  /** one line under the label in the list, with a dot when it needs attention */
  status: (s: State, info: SetupInfo | null) => [string, Tone | null]
  view: (info: SetupInfo | null, reload: () => void) => ReactNode
}

const AREAS: Area[] = [
  {
    id: "spotify",
    label: "Spotify",
    description: "Damit die Matrix das Cover von dem zeigt, was du hörst.",
    status: (s, i) => {
      const [text, tone] = SPOTIFY_STATUS[i?.spotify ?? s.spotify]
      return [text, tone === "ok" ? null : tone]
    },
    view: (info, reload) => (
      <Section
        title="Konto verbinden"
        description="Einmal die App-Schlüssel eintragen, dann mit Spotify anmelden."
        status={<SpotifyPill status={info?.spotify ?? "unconfigured"} />}
      >
        <SpotifySetup info={info} reload={reload} />
      </Section>
    ),
  },
  {
    id: "panel",
    label: "Panel",
    description: "Die LED-Panels: wie sie gebaut sind und wie gleich sie aussehen.",
    status: (s) => (s.display_error ? ["Startet nicht", "err"] : [`${s.size[0]} × ${s.size[1]} LEDs`, null]),
    view: () => (
      <>
        <PanelCard />
        <PanelMatchCard />
      </>
    ),
  },
  {
    id: "homeassistant",
    label: "Home Assistant",
    description: "Steuern und Automationen über MQTT.",
    status: (_, i) => {
      const m = i?.mqtt ?? "Aus"
      return [m, m.startsWith("Fehler") ? "err" : m === "Verbunden" || m === "Aus" ? null : "warn"]
    },
    view: (info, reload) => <HomeAssistantCard info={info} reload={reload} />,
  },
  {
    id: "device",
    label: "Gerät",
    description: "Name, Adresse und Neustart.",
    status: (s) => [s.settings.system.name, null],
    view: () => (
      <>
        <DeviceCard />
        <PowerCard />
      </>
    ),
  },
  {
    id: "updates",
    label: "Updates",
    description: "Neue Versionen und was sich geändert hat.",
    status: (s) => [`Version ${s.version}`, null],
    view: () => (
      <>
        <UpdateCard />
        <NewsCard />
      </>
    ),
  },
  {
    id: "security",
    label: "Zugang & Sicherheit",
    description: "Anmeldung, Passwort und sichere Verbindung.",
    status: () => ["Passwort, HTTPS, App", null],
    view: () => (
      <>
        <AccessCard />
        <TrustCard />
      </>
    ),
  },
  {
    id: "help",
    label: "Hilfe",
    description: "Antworten auf die häufigsten Probleme.",
    status: () => ["Häufige Fragen", null],
    view: () => <HelpCard />,
  },
]

/** Everything that is set up once: a list of areas, and the chosen one beside it (on phones: list, then the area). */
export function SettingsPage({ area }: { area: string | null }) {
  const { state } = useStore()
  const { info, load } = useSetupInfo()
  if (!state) return null

  const current = AREAS.find((a) => a.id === area)
  // on wide screens an area is always open: the one that needs attention first
  const fallback = AREAS.find((a) => a.status(state, info)[1] === "err" || a.status(state, info)[1] === "warn") ?? AREAS[0]
  const shown = current ?? fallback

  const list = (
    <nav aria-label="Einstellungen" className="grid gap-1">
      {AREAS.map((a) => {
        const [text, tone] = a.status(state, info)
        const active = a.id === shown.id
        return (
          <button
            key={a.id}
            type="button"
            onClick={() => go(`settings/${a.id}`)}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex min-h-14 items-center gap-3 rounded-xl px-3 py-2 text-left transition-colors hover:bg-secondary focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
              active && "md:bg-secondary",
            )}
          >
            <span className="grid min-w-0 flex-1">
              <span className="text-sm font-medium">{a.label}</span>
              <span
                className={cn(
                  "flex items-center gap-1.5 truncate text-sm text-muted-foreground",
                  tone === "err" && "text-destructive",
                  tone === "warn" && "text-warning",
                )}
              >
                {tone && <Dot tone={tone} />}
                <span className="truncate">{text}</span>
              </span>
            </span>
            <ChevronRightIcon className="size-4 shrink-0 text-muted-foreground md:hidden" />
          </button>
        )
      })}
    </nav>
  )

  return (
    <>
      <div className={cn(current && "hidden md:block")}>
        <PageTitle>Einstellungen</PageTitle>
      </div>
      <div className="grid items-start gap-10 md:grid-cols-[14rem_minmax(0,1fr)]">
        <div className={cn("md:sticky md:top-24", current && "hidden md:block")}>{list}</div>
        <div className={cn(!current && "hidden md:block")}>
          <button
            type="button"
            onClick={() => go("settings")}
            className="-ml-1 mb-4 inline-flex min-h-11 items-center gap-1 text-sm font-medium text-muted-foreground hover:text-foreground md:hidden"
          >
            <ChevronLeftIcon className="size-4" />
            Einstellungen
          </button>
          <div className="mb-8 grid gap-1">
            <h2 className="text-2xl font-semibold tracking-tight">{shown.label}</h2>
            <p className="text-muted-foreground">{shown.description}</p>
          </div>
          <div key={shown.id}>{shown.view(info, load)}</div>
        </div>
      </div>
    </>
  )
}
