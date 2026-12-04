import { useState } from "react"

import { ColorSwatch, PageTitle, Row, Section, Segmented } from "@/components/common"
import { LivePreview } from "@/components/preview"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group"
import { Switch } from "@/components/ui/switch"
import { FONTS, patchSettings, type DeepPartial, type FontFamily, type Settings } from "@/lib/api"
import { useStore } from "@/lib/store"
import { cn } from "@/lib/utils"

const IDLE = [
  ["clock", "Uhr"],
  ["clock_date", "Uhr + Datum"],
  ["off", "Dunkel"],
] as const

/** How the Matrix looks. Every control saves itself; the preview beside it shows the result. */
export function DisplayPage() {
  const { state, refresh } = useStore()
  const [lastQuiet, setLastQuiet] = useState({ start: "22:00", end: "07:00" })
  if (!state) return null
  const { display: d, idle: i } = state.settings
  const save = (p: DeepPartial<Settings>) =>
    patchSettings(p)
      .then(refresh)
      .catch(() => {})
  const quietOn = i.quiet_start !== i.quiet_end

  return (
    <>
      <PageTitle description="Wie die Matrix aussieht. Änderungen gelten sofort.">Anzeige</PageTitle>
      <div className="grid items-start gap-10 xl:grid-cols-[minmax(0,1fr)_18rem]">
        <div>
          <Section title="Musik" description="Das Cover füllt die Matrix, darunter läuft der Fortschritt des Songs.">
            <Row label="Fortschrittsbalken" htmlFor="showProg">
              <Switch id="showProg" checked={d.show_progress} onCheckedChange={(v) => save({ display: { show_progress: v } })} />
            </Row>
            {d.show_progress && (
              <Row label="Farbe des Balkens" hint={d.progress_use_accent ? "Passend zum Cover" : undefined}>
                <div className="flex items-center gap-3">
                  <Segmented
                    label="Farbe des Balkens"
                    value={d.progress_use_accent ? "cover" : "own"}
                    options={[
                      ["cover", "Cover"],
                      ["own", "Eigene"],
                    ]}
                    onChange={(v) => save({ display: { progress_use_accent: v === "cover" } })}
                  />
                  {!d.progress_use_accent && (
                    <ColorSwatch
                      value={d.progress_color}
                      label="Farbe des Balkens"
                      onChange={(v) => save({ display: { progress_color: v } })}
                    />
                  )}
                </div>
              </Row>
            )}
          </Section>

          <Section title="Ohne Musik" description="Was die Matrix zeigt, wenn nichts läuft.">
            <Segmented label="Ohne Musik" value={i.mode} options={IDLE} onChange={(v) => save({ idle: { mode: v } })} />
            {i.mode !== "off" && (
              <Row label="Farbe der Uhr">
                <ColorSwatch value={i.color} label="Farbe der Uhr" onChange={(v) => save({ idle: { color: v } })} />
              </Row>
            )}
          </Section>

          <Section title="Schrift" description="Für Uhr, Datum und Text. Die Bilder zeigen sie so, wie sie auf den LEDs aussieht.">
            <RadioGroup
              aria-label="Schrift"
              className="grid grid-cols-2 gap-3 sm:grid-cols-4"
              value={d.font}
              onValueChange={(v) => save({ display: { font: v as FontFamily } })}
            >
              {FONTS.map((f) => (
                <Label
                  key={f.id}
                  htmlFor={`font-${f.id}`}
                  className={cn(
                    "flex cursor-pointer flex-col items-stretch gap-2 rounded-xl p-1.5 font-normal ring-1 ring-border transition-shadow hover:ring-input",
                    d.font === f.id && "ring-2 ring-foreground hover:ring-foreground",
                  )}
                >
                  <RadioGroupItem id={`font-${f.id}`} value={f.id} className="sr-only" />
                  <img
                    src={`/api/fonts/${f.id}.png`}
                    alt=""
                    width={64}
                    height={64}
                    className="aspect-square w-full rounded-lg bg-black [image-rendering:pixelated]"
                  />
                  <span className={cn("pb-1 text-center text-sm", d.font === f.id ? "font-medium" : "text-muted-foreground")}>
                    {f.name}
                  </span>
                </Label>
              ))}
            </RadioGroup>
          </Section>

          <Section title="Nachtruhe" description="Nachts bleibt die Matrix dunkel. Läuft Musik, wird sie trotzdem gezeigt.">
            <Row label="Nachts ausschalten" htmlFor="quietOn">
              <Switch
                id="quietOn"
                checked={quietOn}
                onCheckedChange={(v) => {
                  if (!v) setLastQuiet({ start: i.quiet_start, end: i.quiet_end })
                  save({
                    idle: v ? { quiet_start: lastQuiet.start, quiet_end: lastQuiet.end } : { quiet_start: "00:00", quiet_end: "00:00" },
                  })
                }}
              />
            </Row>
            {quietOn && (
              <div className="grid grid-cols-2 gap-4">
                <div className="grid gap-2">
                  <Label htmlFor="qStart">Von</Label>
                  <Input
                    id="qStart"
                    type="time"
                    className="figure"
                    defaultValue={i.quiet_start}
                    key={`s${i.quiet_start}`}
                    onBlur={(e) => e.target.value && e.target.value !== i.quiet_start && save({ idle: { quiet_start: e.target.value } })}
                  />
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="qEnd">Bis</Label>
                  <Input
                    id="qEnd"
                    type="time"
                    className="figure"
                    defaultValue={i.quiet_end}
                    key={`e${i.quiet_end}`}
                    onBlur={(e) => e.target.value && e.target.value !== i.quiet_end && save({ idle: { quiet_end: e.target.value } })}
                  />
                </div>
              </div>
            )}
          </Section>
        </div>
        <LivePreview className="sticky top-24 hidden xl:grid" />
      </div>
    </>
  )
}
