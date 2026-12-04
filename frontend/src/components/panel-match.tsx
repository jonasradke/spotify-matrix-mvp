import { useEffect, useRef, useState } from "react"

import { Button } from "@/components/ui/button"
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Slider } from "@/components/ui/slider"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { api, patchSettings } from "@/lib/api"
import { useStore } from "@/lib/store"
import { cn } from "@/lib/utils"

type Gain = [number, number, number]
const NEUTRAL: Gain = [100, 100, 100]
const MIN = 40
const LEVELS = [
  ["200", "Hell"],
  ["110", "Mittel"],
  ["28", "Dunkel"],
] as const
const CHANNELS = [
  ["Rot", "bg-red-500"],
  ["Grün", "bg-green-500"],
  ["Blau", "bg-blue-500"],
] as const

/** Per-panel brightness and tint, matched by eye against an even grey field on the panel. */
export function PanelMatchCard() {
  const { state, refresh } = useStore()
  const m = state?.settings.matrix
  const across = m?.chain_length ?? 1
  const down = m?.parallel ?? 1
  const count = across * down
  const [stored, setGains] = useState<Gain[] | null>(null)
  const [chosen, setSel] = useState(0)
  const sel = Math.min(chosen, count - 1)
  const [level, setLevel] = useState("110")
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  const active = (state?.calibrate_left ?? 0) > 0

  useEffect(() => {
    if (state && !stored) setGains(state.settings.display.panel_gains as Gain[])
  }, [state, stored])
  // one entry per panel, also when the panel layout changed since
  const gains = stored && Array.from({ length: count }, (_, i): Gain => stored[i] ?? NEUTRAL)

  const show = (on: boolean, panel = sel, lv = level) =>
    api("POST", "/api/calibrate", { seconds: on ? 600 : 0, level: +lv, panel })
      .then(refresh)
      .catch(() => {})

  // keep the panel number on the field in step with the chosen panel
  useEffect(() => {
    if (active) show(true, sel, level)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sel, level])

  if (!state || !gains || count < 2) return null

  const save = (next: Gain[], commit: boolean) => {
    setGains(next)
    clearTimeout(timer.current)
    const send = () => patchSettings({ display: { panel_gains: next } })
    if (commit) send().then(refresh).catch(() => {})
    else timer.current = setTimeout(() => send().catch(() => {}), 80)
  }
  const g = gains[sel] ?? NEUTRAL
  const setPanel = (v: Gain, commit: boolean) => save(gains.map((x, i) => (i === sel ? v : x)), commit)
  const overall = Math.max(...g)
  const scaleTo = (v: number): Gain => g.map((c) => Math.max(MIN, Math.round((c * v) / overall))) as Gain
  const changed = gains.some((x) => x.some((c) => c !== 100))

  return (
    <Card>
      <CardHeader>
        <CardTitle>Panels angleichen</CardTitle>
        <CardDescription>
          Panels aus verschiedenen Chargen leuchten unterschiedlich hell und farbig. Zeig die Graufläche, wähle das hellste oder
          auffälligste Panel und regle es herunter, bis alle gleich aussehen.
        </CardDescription>
        <CardAction>
          <Button variant={active ? "secondary" : "outline"} className="tabular" onClick={() => show(!active)}>
            {active ? `Beenden (${Math.ceil((state.calibrate_left ?? 0) / 60)} min)` : "Graufläche zeigen"}
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent className="grid gap-5">
        <ToggleGroup type="single" variant="outline" spacing={0} className="w-full" value={level} onValueChange={(v) => v && setLevel(v)}>
          {LEVELS.map(([v, l]) => (
            <ToggleGroupItem key={v} value={v} className="flex-1">
              {l}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        <div className="grid gap-5 sm:grid-cols-[auto_1fr] sm:items-start">
          <div className="mx-auto grid w-40 gap-1.5" style={{ gridTemplateColumns: `repeat(${across}, 1fr)` }}>
            {gains.map((x, i) => (
              <button
                key={i}
                type="button"
                aria-label={`Panel ${i + 1}`}
                aria-pressed={i === sel}
                onClick={() => setSel(i)}
                className={cn(
                  "relative aspect-square rounded-md ring-1 ring-input transition-shadow focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  i === sel && "ring-2 ring-primary",
                )}
                style={{ background: `rgb(${x.map((c) => Math.round(c * 1.6) + 40).join(",")})` }}
              >
                <span className="absolute left-1.5 top-1 text-xs font-medium text-black/70">{i + 1}</span>
                {x.some((c) => c !== 100) && <span className="absolute bottom-1 right-1.5 size-1.5 rounded-full bg-black/50" />}
              </button>
            ))}
          </div>
          <div className="grid gap-4">
            <SliderRow label={`Panel ${sel + 1} · Helligkeit`} value={overall} onChange={(v, c) => setPanel(scaleTo(v), c)} />
            {CHANNELS.map(([label, dot], ch) => (
              <SliderRow
                key={label}
                label={label}
                dot={dot}
                value={g[ch]}
                onChange={(v, c) => setPanel(g.map((x, i) => (i === ch ? v : x)) as Gain, c)}
              />
            ))}
          </div>
        </div>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" disabled={g.every((c) => c === 100)} onClick={() => setPanel(NEUTRAL, true)}>
            Panel {sel + 1} zurücksetzen
          </Button>
          <Button variant="ghost" disabled={!changed} onClick={() => save(gains.map(() => NEUTRAL), true)}>
            Alle zurücksetzen
          </Button>
        </div>
      </CardContent>
    </Card>
  )
}

function SliderRow({ label, dot, value, onChange }: { label: string; dot?: string; value: number; onChange: (v: number, commit: boolean) => void }) {
  return (
    <div className="grid gap-2">
      <div className="flex items-center justify-between text-sm">
        <span className="flex items-center gap-2">
          {dot && <span className={cn("size-2 rounded-full", dot)} />}
          {label}
        </span>
        <span className="tabular text-muted-foreground">{value} %</span>
      </div>
      <Slider
        aria-label={label}
        min={MIN}
        max={100}
        value={[value]}
        onValueChange={([v]) => onChange(v, false)}
        onValueCommit={([v]) => onChange(v, true)}
      />
    </div>
  )
}
