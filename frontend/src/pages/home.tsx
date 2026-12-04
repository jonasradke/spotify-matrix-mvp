import { useEffect, useRef, useState } from "react"
import { ChevronRightIcon, MusicIcon, PauseIcon, PlayIcon, SkipBackIcon, SkipForwardIcon, SunDimIcon, SunIcon } from "lucide-react"

import { Dot, DisplayErrorAlert, PageTitle, Segmented } from "@/components/common"
import { Preview, SCREENS, useLive } from "@/components/preview"
import { Button } from "@/components/ui/button"
import { Slider } from "@/components/ui/slider"
import { api, FONTS, fmtTime, patchSettings, type NowPlaying } from "@/lib/api"
import { go } from "@/lib/nav"
import { useStore } from "@/lib/store"

/** "What is the Matrix showing, and how do I change it?" The panel itself is the biggest thing. */
export function HomePage() {
  const { state } = useStore()
  const live = useLive()
  const np = useNowPlaying()
  const screen = state?.display_error ? "Matrix aus – nur Vorschau" : (state?.screen && SCREENS[state.screen]) || "–"
  const subline = state?.screen === "now_playing" && np?.track_name ? `Zeigt ${np.track_name} von ${np.artist_name}` : screen

  return (
    <>
      <PageTitle description={subline}>Jetzt</PageTitle>
      <div className="grid gap-6">
        <DisplayErrorAlert onCheck={() => go("settings/panel")} />
        <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,34rem)_minmax(0,1fr)] lg:gap-10">
          <div className="relative">
            <Preview />
            <span className="absolute top-5 left-5 inline-flex items-center gap-2 rounded-full bg-black/70 px-2.5 py-1 text-xs font-medium text-muted-foreground">
              <Dot tone={live.connected ? "ok" : "muted"} pulse={live.connected} />
              {live.connected ? "Live" : "Verbinde…"}
            </span>
          </div>
          <div className="grid gap-4">
            <div className="divide-y rounded-2xl bg-card">
              <MusicBlock np={np} />
              <ModeBlock />
              <BrightnessBlock />
            </div>
            <LookRow />
          </div>
        </div>
      </div>
    </>
  )
}

function useNowPlaying() {
  const [np, setNp] = useState<NowPlaying | null>(null)
  const at = useRef(0)
  const [, setTick] = useState(0)
  useEffect(() => {
    let stop = false
    const poll = async () => {
      try {
        const n = await api<NowPlaying>("GET", "/api/now_playing", undefined, true)
        if (stop) return
        at.current = performance.now()
        setNp(n)
      } catch {
        /* the status chip says it */
      }
    }
    poll()
    const t = setInterval(poll, 3000)
    window.addEventListener("matrix:playback", poll)
    return () => {
      stop = true
      clearInterval(t)
      window.removeEventListener("matrix:playback", poll)
    }
  }, [])
  useEffect(() => {
    if (!np?.is_playing) return
    const t = setInterval(() => setTick((x) => x + 1), 500)
    return () => clearInterval(t)
  }, [np?.is_playing])
  return np && { ...np, progress_ms: Math.min(np.duration_ms, np.progress_ms + (np.is_playing ? performance.now() - at.current : 0)) }
}

function MusicBlock({ np }: { np: NowPlaying | null }) {
  const { state } = useStore()
  const sp = state?.spotify
  const needsSetup = sp === "unconfigured" || sp === "unlinked" || sp === "relink"

  const cmd = async (c: string) => {
    try {
      await api("POST", "/api/playback", { cmd: c })
    } catch {
      return
    }
    setTimeout(() => window.dispatchEvent(new Event("matrix:playback")), 400)
  }

  if (!np?.track_name) {
    return (
      <div className="flex flex-wrap items-center gap-4 p-5">
        <div className="hidden size-16 shrink-0 place-items-center rounded-xl bg-secondary text-muted-foreground sm:grid">
          <MusicIcon className="size-6" />
        </div>
        <div className="grid min-w-56 flex-1 gap-0.5">
          <p className="font-medium">{needsSetup ? "Spotify ist nicht verbunden" : "Gerade läuft nichts"}</p>
          <p className="text-sm text-muted-foreground">
            {needsSetup
              ? "Dann zeigt die Matrix das Cover von dem, was du hörst."
              : "Spiel etwas auf Spotify ab – die Matrix zeigt das Cover."}
          </p>
        </div>
        {needsSetup && (
          <Button className="max-sm:w-full" onClick={() => go("settings/spotify")}>
            Verbinden
          </Button>
        )}
      </div>
    )
  }

  const pct = np.duration_ms ? (100 * np.progress_ms) / np.duration_ms : 0
  const accent = np.accent && state?.settings.display.progress_use_accent ? np.accent : undefined
  return (
    <div className="grid gap-4 p-5">
      <div className="flex items-center gap-4">
        {np.album_art ? (
          <img src={np.album_art} alt="" className="size-16 shrink-0 rounded-xl object-cover" />
        ) : (
          <div className="size-16 shrink-0 rounded-xl bg-secondary" />
        )}
        <div className="grid min-w-0 flex-1 gap-0.5">
          <p className="truncate font-semibold">{np.track_name}</p>
          <p className="truncate text-sm text-muted-foreground">{np.artist_name}</p>
        </div>
        {np.spotify === "ok" && (
          <div className="flex shrink-0 items-center gap-1">
            <Button variant="ghost" size="icon" aria-label="Zurück" onClick={() => cmd("previous")}>
              <SkipBackIcon className="fill-current" />
            </Button>
            <Button
              size="icon-lg"
              className="rounded-full"
              aria-label={np.is_playing ? "Pause" : "Wiedergabe"}
              onClick={() => cmd(np.is_playing ? "pause" : "play")}
            >
              {np.is_playing ? <PauseIcon className="fill-current" /> : <PlayIcon className="fill-current" />}
            </Button>
            <Button variant="ghost" size="icon" aria-label="Weiter" onClick={() => cmd("next")}>
              <SkipForwardIcon className="fill-current" />
            </Button>
          </div>
        )}
      </div>
      <div className="flex items-center gap-3">
        <span className="figure w-10 text-xs text-muted-foreground">{fmtTime(np.progress_ms)}</span>
        <div className="h-1 flex-1 overflow-hidden rounded-full bg-secondary">
          <div
            className="h-full rounded-full bg-success transition-[width] duration-500 ease-linear"
            style={{ width: `${pct}%`, background: accent }}
          />
        </div>
        <span className="figure w-10 text-right text-xs text-muted-foreground">{fmtTime(np.duration_ms)}</span>
      </div>
    </div>
  )
}

const MODES = [
  ["auto", "Auto"],
  ["clock", "Uhr"],
  ["clock_date", "Uhr + Datum"],
  ["off", "Aus"],
] as const

const MODE_HINT: Record<string, string> = {
  auto: "Zeigt Musik, wenn etwas läuft – sonst die Uhr.",
  clock: "Immer die Uhr, auch wenn Musik läuft.",
  clock_date: "Immer Uhr und Datum, auch wenn Musik läuft.",
  off: "Die Matrix bleibt dunkel.",
}

function ModeBlock() {
  const { state, refresh } = useStore()
  const [pending, setPending] = useState<string | null>(null)
  if (!state) return null
  const value = (pending ?? state.force_mode ?? "auto") as (typeof MODES)[number][0]
  const setMode = async (m: string) => {
    setPending(m)
    try {
      await api("POST", "/api/mode", { mode: m === "auto" ? null : m })
      await refresh()
    } catch {
      /* toast shown */
    }
    setPending(null)
  }
  return (
    <div className="grid gap-3 p-5">
      <h2 className="text-sm font-medium">Modus</h2>
      <Segmented label="Modus" value={value} options={MODES} onChange={setMode} />
      <p className="text-sm text-muted-foreground">{MODE_HINT[value]}</p>
    </div>
  )
}

function BrightnessBlock() {
  const { state, refresh } = useStore()
  const [bri, setBri] = useState<number | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  if (!state) return null
  const value = bri ?? state.settings.display.brightness
  return (
    <div className="grid gap-3 p-5">
      <div className="flex items-baseline justify-between">
        <h2 className="text-sm font-medium" id="briLabel">
          Helligkeit
        </h2>
        <span className="figure text-sm">{value} %</span>
      </div>
      <div className="flex items-center gap-3">
        <SunDimIcon className="size-4 shrink-0 text-muted-foreground" />
        <Slider
          aria-labelledby="briLabel"
          min={1}
          max={100}
          value={[value]}
          onValueChange={([v]) => {
            setBri(v)
            clearTimeout(timer.current)
            timer.current = setTimeout(() => patchSettings({ display: { brightness: v } }).catch(() => {}), 80)
          }}
          onValueCommit={([v]) => {
            clearTimeout(timer.current)
            patchSettings({ display: { brightness: v } })
              .then(refresh)
              .catch(() => {})
              .finally(() => setBri(null))
          }}
        />
        <SunIcon className="size-4 shrink-0 text-muted-foreground" />
      </div>
    </div>
  )
}

/** The look in one line, and the way to change it. */
function LookRow() {
  const { state } = useStore()
  if (!state) return null
  const { display: d, idle: i } = state.settings
  const font = FONTS.find((f) => f.id === d.font)?.name ?? d.font
  const quiet = i.quiet_start !== i.quiet_end ? `Nachtruhe ${i.quiet_start}–${i.quiet_end}` : "Keine Nachtruhe"
  return (
    <button
      type="button"
      onClick={() => go("display")}
      className="flex items-center gap-4 rounded-2xl bg-card p-5 text-left transition-colors hover:bg-secondary focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
    >
      <span className="size-4 shrink-0 rounded-full ring-1 ring-border" style={{ background: i.color }} aria-hidden />
      <span className="grid min-w-0 flex-1 gap-0.5">
        <span className="text-sm font-medium">Aussehen anpassen</span>
        <span className="truncate text-sm text-muted-foreground">
          Schrift {font} · {quiet}
        </span>
      </span>
      <ChevronRightIcon className="size-4 shrink-0 text-muted-foreground" />
    </button>
  )
}
