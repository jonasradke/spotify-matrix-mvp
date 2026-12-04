import { useEffect, useState } from "react"
import { ChevronDownIcon } from "lucide-react"
import { toast } from "sonner"

import { DisplayErrorAlert, Row, StatusPill } from "@/components/common"
import { PresetPicker } from "@/components/panel"
import { PanelMatchCard } from "@/components/panel-match"
import { SpotifyLogo, SpotifyPill, SpotifySetup, useSetupInfo } from "@/components/spotify"
import { Button } from "@/components/ui/button"
import { Card, CardAction, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Switch } from "@/components/ui/switch"
import { api, patchSettings, PRESETS, presetOf, type MatrixSettings, type SetupInfo } from "@/lib/api"
import { useStore } from "@/lib/store"
import { PageTitle } from "@/components/common"

export function SetupPage() {
  const { state } = useStore()
  const { info, load } = useSetupInfo()
  return (
    <>
      <PageTitle description="Spotify, das Panel und Home Assistant.">Einrichtung</PageTitle>
      <div className="grid items-start gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <SpotifyLogo /> Spotify
            </CardTitle>
            <CardAction>
              <SpotifyPill status={info?.spotify ?? state?.spotify ?? "unconfigured"} />
            </CardAction>
          </CardHeader>
          <CardContent>
            <SpotifySetup info={info} reload={load} />
          </CardContent>
        </Card>
        <div className="grid gap-6">
          <PanelCard />
          <PanelMatchCard />
          <HomeAssistantCard info={info} reload={load} />
        </div>
      </div>
    </>
  )
}

const MAPPINGS = [
  ["regular", "Standard"],
  ["adafruit-hat", "Adafruit-HAT"],
  ["adafruit-hat-pwm", "Adafruit-HAT (PWM)"],
  ["regular-pi1", "Raspberry Pi 1"],
]

const NUMBERS: [keyof MatrixSettings, string, number, number][] = [
  ["rows", "Zeilen je Panel", 8, 128],
  ["cols", "Spalten je Panel", 8, 128],
  ["chain_length", "Panels je Kette", 1, 8],
  ["parallel", "Ketten (parallel)", 1, 3],
  ["gpio_slowdown", "GPIO-Verzögerung", 0, 5],
  ["pwm_bits", "PWM-Bits", 1, 11],
  ["pwm_lsb_nanoseconds", "PWM-LSB (ns)", 50, 3000],
  ["pwm_dither_bits", "PWM-Dithering (0–2)", 0, 2],
  ["limit_refresh_rate_hz", "Max. Bildrate (0 = aus)", 0, 1000],
]

function PanelCard() {
  const { state, restart, refresh } = useStore()
  const [m, setM] = useState<MatrixSettings | null>(null)
  const [preset, setPreset] = useState("custom")
  const [open, setOpen] = useState(false)
  const [dirty, setDirty] = useState(false)

  useEffect(() => {
    if (state && !m) {
      setM(state.settings.matrix)
      const p = presetOf(state.settings.matrix)
      setPreset(p)
      setOpen(p === "custom")
    }
  }, [state, m])
  if (!state || !m) return null
  // values the panel chose itself for this Pi (only while the switch is on and it was applied)
  const autoField = (k: keyof MatrixSettings) => m.auto_tune && state.settings.matrix.auto_tune && state.tuning[k] !== undefined

  const change = (next: MatrixSettings) => {
    setM(next)
    setPreset(presetOf(next))
    setDirty(true)
  }
  const apply = async () => {
    try {
      await patchSettings({ matrix: m })
      await api("POST", "/api/system", { action: "restart" })
    } catch {
      return
    }
    sessionStorage.setItem("panelApplied", "1")
    restart("Panel wird neu eingestellt…")
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Panel</CardTitle>
        <CardDescription>Wie die LED-Panels gebaut und angeschlossen sind.</CardDescription>
        <CardAction>
          {state.display_error ? (
            <StatusPill tone="err">Aus – Fehler</StatusPill>
          ) : (
            <StatusPill tone="ok">
              Läuft · {state.size[0]} × {state.size[1]}
            </StatusPill>
          )}
        </CardAction>
      </CardHeader>
      <CardContent className="grid gap-4">
        <DisplayErrorAlert />
        <PresetPicker
          value={preset}
          onChange={(v) => {
            setPreset(v)
            const p = PRESETS.find((x) => x.id === v)
            if (p) {
              setM({ ...m, ...p.values })
            } else setOpen(true)
            setDirty(true)
          }}
        />
        <Collapsible open={open} onOpenChange={setOpen}>
          <CollapsibleTrigger asChild>
            <Button variant="ghost" className="w-full justify-between px-2 text-muted-foreground">
              Erweiterte Einstellungen
              <ChevronDownIcon className={open ? "rotate-180 transition-transform" : "transition-transform"} />
            </Button>
          </CollapsibleTrigger>
          <CollapsibleContent className="grid gap-4 pt-3">
            <Row
              label="Automatisch an den Pi anpassen"
              hint={
                state.pi_model
                  ? `Erkannt: ${state.pi_model}. Stellt die GPIO-Verzögerung${state.tuning.pwm_bits !== undefined ? ", die PWM-Bits" : ""} und die Bildrate passend ein.` +
                    (state.tuning.limit_refresh_rate_hz
                      ? ` Gemessen: ${state.refresh.lowest_hz}–${state.refresh.median_hz} Hz, begrenzt auf ${state.tuning.limit_refresh_rate_hz} Hz gegen Flackern.`
                      : "")
                  : "Stellt die GPIO-Verzögerung und die Bildrate passend zum Raspberry Pi ein."
              }
              htmlFor="m_auto"
            >
              <Switch id="m_auto" checked={m.auto_tune} onCheckedChange={(v) => change({ ...m, auto_tune: v })} />
            </Row>
            <div className="grid grid-cols-2 gap-4">
              {NUMBERS.map(([k, label, min, max]) => (
                <div key={k} className="grid gap-2">
                  <Label htmlFor={`m_${k}`}>{label}</Label>
                  <Input
                    id={`m_${k}`}
                    type="number"
                    min={min}
                    max={max}
                    className="tabular"
                    disabled={autoField(k)}
                    value={autoField(k) ? (state.tuning[k] as number) : (m[k] as number)}
                    onChange={(e) => change({ ...m, [k]: e.target.value === "" ? min : +e.target.value })}
                  />
                </div>
              ))}
              <div className="col-span-2 grid gap-2">
                <Label>Platine</Label>
                <Select value={m.hardware_mapping} onValueChange={(v) => change({ ...m, hardware_mapping: v })}>
                  <SelectTrigger className="w-full">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {MAPPINGS.map(([v, l]) => (
                      <SelectItem key={v} value={v}>
                        {l}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>
            <Row label="Ketten tauschen" hint="Wenn obere und untere Hälfte vertauscht sind." htmlFor="m_rev">
              <Switch id="m_rev" checked={m.parallel_reversed} onCheckedChange={(v) => change({ ...m, parallel_reversed: v })} />
            </Row>
            <p className="text-sm text-muted-foreground">Falsche Werte zeigen nur Streifen oder Rauschen – kaputt geht nichts.</p>
          </CollapsibleContent>
        </Collapsible>
      </CardContent>
      <CardFooter className="justify-between gap-3">
        {dirty ? (
          <span className="text-sm text-muted-foreground">Die Matrix startet dafür kurz neu.</span>
        ) : (
          <Button
            variant={state.test_left > 0 ? "secondary" : "ghost"}
            className="tabular min-w-52 justify-start"
            onClick={() =>
              api("POST", "/api/testpattern", { seconds: state.test_left > 0 ? 0 : 60 })
                .then(refresh)
                .catch(() => {})
            }
          >
            {state.test_left > 0 ? `Testbild beenden (${Math.ceil(state.test_left)} s)` : "Testbild zeigen"}
          </Button>
        )}
        <Button variant={dirty ? "default" : "outline"} disabled={!dirty} onClick={apply}>
          Übernehmen
        </Button>
      </CardFooter>
    </Card>
  )
}

function HomeAssistantCard({ info, reload }: { info: SetupInfo | null; reload: () => void }) {
  const c = info?.credentials
  const [on, setOn] = useState<boolean | null>(null)
  const [host, setHost] = useState<string | null>(null)
  const [port, setPort] = useState<string | null>(null)
  const [user, setUser] = useState<string | null>(null)
  const [pass, setPass] = useState("")
  const enabled = on ?? !!c?.mqtt_enabled
  const status = info?.mqtt ?? "Aus"
  const tone = status === "Verbunden" ? "ok" : status.startsWith("Fehler") ? "err" : status === "Aus" ? "muted" : "warn"

  const toggle = async (v: boolean) => {
    setOn(v)
    if (!v) {
      await api("PATCH", "/api/credentials", { mqtt_enabled: false }).catch(() => {})
      reload()
    }
  }
  const save = async () => {
    const p: Record<string, unknown> = {
      mqtt_enabled: true,
      mqtt_host: (host ?? c?.mqtt_host ?? "").trim(),
      mqtt_port: +(port ?? c?.mqtt_port ?? 1883) || 1883,
      mqtt_user: (user ?? c?.mqtt_user ?? "").trim(),
    }
    if (pass) p.mqtt_password = pass
    if (!p.mqtt_host) return toast.error("Bitte den Server eintragen")
    try {
      await api("PATCH", "/api/credentials", p)
    } catch {
      return
    }
    setPass("")
    setOn(null)
    toast("Gespeichert – verbinde…")
    setTimeout(reload, 2500)
    setTimeout(reload, 6000)
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Home Assistant</CardTitle>
        <CardDescription>Steuern und Automationen über MQTT.</CardDescription>
        <CardAction>
          <StatusPill tone={tone}>{status}</StatusPill>
        </CardAction>
      </CardHeader>
      <CardContent className="grid gap-5">
        <Row label="Mit Home Assistant verbinden" htmlFor="haOn">
          <Switch id="haOn" checked={enabled} onCheckedChange={toggle} />
        </Row>
        {enabled && (
          <>
            <div className="grid grid-cols-2 gap-4">
              <div className="col-span-2 grid gap-2 sm:col-span-1">
                <Label htmlFor="haHost">MQTT-Server</Label>
                <Input id="haHost" spellCheck={false} placeholder="homeassistant.local" value={host ?? c?.mqtt_host ?? ""} onChange={(e) => setHost(e.target.value)} />
              </div>
              <div className="col-span-2 grid gap-2 sm:col-span-1">
                <Label htmlFor="haPort">Port</Label>
                <Input id="haPort" type="number" min={1} max={65535} placeholder="1883" value={port ?? String(c?.mqtt_port ?? 1883)} onChange={(e) => setPort(e.target.value)} />
              </div>
              <div className="grid gap-2">
                <Label htmlFor="haUser">Benutzer</Label>
                <Input id="haUser" autoComplete="off" spellCheck={false} value={user ?? c?.mqtt_user ?? ""} onChange={(e) => setUser(e.target.value)} />
              </div>
              <div className="grid gap-2">
                <Label htmlFor="haPass">Passwort</Label>
                <Input
                  id="haPass"
                  type="password"
                  autoComplete="new-password"
                  placeholder={c?.mqtt_password ? "•••••••• (gespeichert)" : ""}
                  value={pass}
                  onChange={(e) => setPass(e.target.value)}
                />
              </div>
            </div>
            <p className="text-sm text-muted-foreground">
              Lege dafür in Home Assistant unter <b className="text-foreground">Einstellungen → Personen → Benutzer</b> einen eigenen Benutzer an, z. B.
              „matrix“. Die Matrix erscheint danach von selbst als Gerät.
            </p>
            <div className="flex justify-end">
              <Button onClick={save}>Speichern</Button>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  )
}
