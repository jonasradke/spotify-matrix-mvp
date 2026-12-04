import { useEffect, useRef, useState } from "react"
import { MusicIcon, PauseIcon, PlayIcon, SkipBackIcon, SkipForwardIcon, SunIcon } from "lucide-react"

import { Dot, DisplayErrorAlert } from "@/components/common"
import { Preview, useLive } from "@/components/preview"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Slider } from "@/components/ui/slider"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { api, fmtTime, patchSettings, type NowPlaying } from "@/lib/api"
import { useStore } from "@/lib/store"

const SCREENS: Record<string, string> = {
  now_playing: "Zeigt Musik",
  clock: "Zeigt die Uhr",
  clock_date: "Zeigt Uhr und Datum",
  off: "Aus",
  setup: "Zeigt den Einrichtungs-Code",
  updating: "Update läuft",
  hello: "Zeigt den Startbildschirm",
  test: "Zeigt das Testbild",
  calibrate: "Zeigt die Graufläche zum Angleichen",
}

export function StartPage({ go }: { go: (tab: string) => void }) {
  const { state } = useStore()
  const live = useLive()
  return (
    <div className="grid gap-6">
      <h1 className="sr-only">Start</h1>
      <DisplayErrorAlert onCheck={() => go("setup")} />
      <div className="grid items-start gap-6 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="grid gap-3">
          <Preview />
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <Dot tone={live.connected ? "ok" : "muted"} pulse={live.connected} />
            <span>{live.connected ? "Live" : "Verbinde…"}</span>
            <span aria-hidden>·</span>
            <span className="truncate">
              {state?.display_error ? "Nur Vorschau – die Matrix selbst ist aus" : (state?.screen && SCREENS[state.screen]) || state?.screen || "–"}
            </span>
          </div>
        </div>
        <div className="grid gap-6">
          <NowPlayingCard go={go} />
          <ModeCard />
        </div>
      </div>
    </div>
  )
}

function NowPlayingCard({ go }: { go: (tab: string) => void }) {
  const { state } = useStore()
  const [np, setNp] = useState<NowPlaying | null>(null)
  const at = useRef(0)
  const [, setTick] = useState(0)

  const poll = async () => {
    try {
      const n = await api<NowPlaying>("GET", "/api/now_playing", undefined, true)
      at.current = performance.now()
      setNp(n)
    } catch {
      /* shown by the status chip */
    }
  }
  useEffect(() => {
    poll()
    const t = setInterval(poll, 3000)
    return () => clearInterval(t)
  }, [])
  useEffect(() => {
    if (!np?.is_playing) return
    const t = setInterval(() => setTick((x) => x + 1), 500)
    return () => clearInterval(t)
  }, [np?.is_playing])

  const cmd = async (c: string) => {
    try {
      await api("POST", "/api/playback", { cmd: c })
    } catch {
      return
    }
    setTimeout(poll, 400)
  }

  const sp = state?.spotify
  const needsSetup = sp === "unconfigured" || sp === "unlinked" || sp === "relink"

  if (!np?.track_name) {
    return (
      <Card>
        <CardContent className="flex items-center gap-4">
          <div className="grid size-16 shrink-0 place-items-center rounded-lg bg-muted text-muted-foreground">
            <MusicIcon className="size-6" />
          </div>
          <div className="grid min-w-0 flex-1 gap-0.5">
            <p className="font-medium">{needsSetup ? "Spotify ist noch nicht verbunden" : "Gerade läuft nichts"}</p>
            <p className="text-sm text-muted-foreground">
              {needsSetup
                ? "Danach zeigt die Matrix automatisch das Cover von dem, was du hörst."
                : "Spiel etwas auf Spotify ab – die Matrix zeigt dann das Cover."}
            </p>
          </div>
          {needsSetup && <Button onClick={() => go("setup")}>Verbinden</Button>}
        </CardContent>
      </Card>
    )
  }

  const pos = Math.min(np.duration_ms, np.progress_ms + (np.is_playing ? performance.now() - at.current : 0))
  const pct = np.duration_ms ? (100 * pos) / np.duration_ms : 0
  const accent = np.accent && state?.settings.display.progress_use_accent ? np.accent : undefined
  return (
    <Card>
      <CardContent className="grid gap-4">
        <div className="flex items-center gap-4">
          {np.album_art ? (
            <img src={np.album_art} alt="" className="size-20 shrink-0 rounded-lg object-cover shadow-md" />
          ) : (
            <div className="size-20 shrink-0 rounded-lg bg-muted" />
          )}
          <div className="grid min-w-0 flex-1 gap-1">
            <p className="truncate text-lg leading-tight font-semibold">{np.track_name}</p>
            <p className="truncate text-muted-foreground">{np.artist_name}</p>
          </div>
        </div>
        <div className="grid gap-1.5">
          <div className="h-1 overflow-hidden rounded-full bg-muted">
            <div className="h-full rounded-full bg-primary transition-[width] duration-500 ease-linear" style={{ width: `${pct}%`, background: accent }} />
          </div>
          <div className="tabular flex justify-between text-xs text-muted-foreground">
            <span>{fmtTime(pos)}</span>
            <span>{fmtTime(np.duration_ms)}</span>
          </div>
        </div>
        {np.spotify === "ok" && (
          <div className="flex items-center justify-center gap-3">
            <Button variant="ghost" size="icon-lg" aria-label="Zurück" onClick={() => cmd("previous")}>
              <SkipBackIcon className="size-5" />
            </Button>
            <Button
              size="icon-lg"
              className="size-12 rounded-full"
              aria-label={np.is_playing ? "Pause" : "Wiedergabe"}
              onClick={() => cmd(np.is_playing ? "pause" : "play")}
            >
              {np.is_playing ? <PauseIcon className="size-5 fill-current" /> : <PlayIcon className="size-5 fill-current" />}
            </Button>
            <Button variant="ghost" size="icon-lg" aria-label="Weiter" onClick={() => cmd("next")}>
              <SkipForwardIcon className="size-5" />
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

function ModeCard() {
  const { state, refresh } = useStore()
  const [bri, setBri] = useState<number | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  if (!state) return null
  const value = bri ?? state.settings.display.brightness

  const setMode = async (m: string) => {
    try {
      await api("POST", "/api/mode", { mode: m === "auto" ? null : m })
    } catch {
      return
    }
    refresh()
  }
  return (
    <Card>
      <CardHeader>
        <CardTitle>Modus und Helligkeit</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-5">
        <ToggleGroup
          type="single"
          variant="outline"
          spacing={0}
          className="w-full"
          value={state.force_mode ?? "auto"}
          onValueChange={(v) => v && setMode(v)}
        >
          <ToggleGroupItem value="auto" className="flex-1">Automatisch</ToggleGroupItem>
          <ToggleGroupItem value="clock" className="flex-1">Uhr</ToggleGroupItem>
          <ToggleGroupItem value="clock_date" className="flex-1">Datum</ToggleGroupItem>
          <ToggleGroupItem value="off" className="flex-1">Aus</ToggleGroupItem>
        </ToggleGroup>
        <div className="flex items-center gap-3">
          <SunIcon className="size-4 shrink-0 text-muted-foreground" />
          <Slider
            aria-label="Helligkeit"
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
          <span className="tabular w-12 text-right text-sm text-muted-foreground">{value} %</span>
        </div>
      </CardContent>
    </Card>
  )
}

