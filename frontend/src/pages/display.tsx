import { useState } from "react"

import { ColorSwatch, PageTitle, Row } from "@/components/common"
import { Preview } from "@/components/preview"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group"
import { Switch } from "@/components/ui/switch"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { FONTS, patchSettings, type DeepPartial, type FontFamily, type Settings } from "@/lib/api"
import { useStore } from "@/lib/store"

export function DisplayPage() {
  const { state, refresh } = useStore()
  const [lastQuiet, setLastQuiet] = useState({ start: "22:00", end: "07:00" })
  if (!state) return null
  const { display: d, idle: i } = state.settings
  const save = (p: DeepPartial<Settings>) => patchSettings(p).then(refresh).catch(() => {})
  const quietOn = i.quiet_start !== i.quiet_end

  return (
    <>
      <PageTitle description="Was die Matrix zeigt und wie es aussieht. Änderungen gelten sofort.">Anzeige</PageTitle>
      <div className="grid items-start gap-6 md:grid-cols-[minmax(0,1fr)_minmax(0,22rem)]">
        <div className="grid gap-6">
          <Card>
            <CardHeader>
              <CardTitle>Wenn Musik läuft</CardTitle>
              <CardDescription>Das Cover füllt die Matrix, darunter läuft der Fortschritt.</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-5">
              <Row label="Fortschrittsbalken anzeigen" htmlFor="showProg">
                <Switch id="showProg" checked={d.show_progress} onCheckedChange={(v) => save({ display: { show_progress: v } })} />
              </Row>
              <Row label="Balken in der Farbe des Covers" htmlFor="useAccent">
                <Switch
                  id="useAccent"
                  checked={d.progress_use_accent}
                  onCheckedChange={(v) => save({ display: { progress_use_accent: v } })}
                />
              </Row>
              {!d.progress_use_accent && (
                <Row label="Farbe des Balkens">
                  <ColorSwatch value={d.progress_color} label="Farbe des Balkens" onChange={(v) => save({ display: { progress_color: v } })} />
                </Row>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Wenn keine Musik läuft</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-5">
              <ToggleGroup
                type="single"
                variant="outline"
                spacing={0}
                className="w-full"
                value={i.mode}
                onValueChange={(v) => v && save({ idle: { mode: v as Settings["idle"]["mode"] } })}
              >
                <ToggleGroupItem value="clock" className="flex-1">Uhr</ToggleGroupItem>
                <ToggleGroupItem value="clock_date" className="flex-1">Uhr + Datum</ToggleGroupItem>
                <ToggleGroupItem value="off" className="flex-1">Aus</ToggleGroupItem>
              </ToggleGroup>
              <Row label="Farbe der Uhr">
                <ColorSwatch value={i.color} label="Farbe der Uhr" onChange={(v) => save({ idle: { color: v } })} />
              </Row>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Schrift</CardTitle>
              <CardDescription>Für Uhr, Datum und Text auf der Matrix. So sieht sie auf den LEDs aus.</CardDescription>
            </CardHeader>
            <CardContent>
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
                    className="flex cursor-pointer flex-col items-stretch gap-2 rounded-xl border p-2 font-normal transition-colors hover:bg-muted/50 has-[[data-state=checked]]:border-primary has-[[data-state=checked]]:bg-primary/5"
                  >
                    <RadioGroupItem id={`font-${f.id}`} value={f.id} className="sr-only" />
                    <img
                      src={`/api/fonts/${f.id}.png`}
                      alt=""
                      width={64}
                      height={64}
                      className="aspect-square w-full rounded-md bg-black [image-rendering:pixelated]"
                    />
                    <span className="text-center text-sm">{f.name}</span>
                  </Label>
                ))}
              </RadioGroup>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Nachtruhe</CardTitle>
              <CardDescription>Die Uhr geht nachts aus. Musik wird weiter angezeigt.</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-5">
              <Row label="Matrix nachts ausschalten" htmlFor="quietOn">
                <Switch
                  id="quietOn"
                  checked={quietOn}
                  onCheckedChange={(v) => {
                    if (!v) setLastQuiet({ start: i.quiet_start, end: i.quiet_end })
                    save({ idle: v ? { quiet_start: lastQuiet.start, quiet_end: lastQuiet.end } : { quiet_start: "00:00", quiet_end: "00:00" } })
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
                      defaultValue={i.quiet_end}
                      key={`e${i.quiet_end}`}
                      onBlur={(e) => e.target.value && e.target.value !== i.quiet_end && save({ idle: { quiet_end: e.target.value } })}
                    />
                  </div>
                </div>
              )}
            </CardContent>
          </Card>
        </div>
        <div className="sticky top-24 hidden gap-3 md:grid">
          <Preview />
          <p className="text-sm text-muted-foreground">Live-Vorschau – Änderungen sind sofort zu sehen.</p>
        </div>
      </div>
    </>
  )
}
