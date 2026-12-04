import { useState } from "react"
import { CheckIcon } from "lucide-react"

import { Logo } from "@/components/common"
import { PresetPicker } from "@/components/panel"
import { SpotifyPill, SpotifySetup, useSetupInfo } from "@/components/spotify"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card"
import { Label } from "@/components/ui/label"
import { Progress } from "@/components/ui/progress"
import { api, patchSettings, PRESETS, presetOf } from "@/lib/api"
import { useStore } from "@/lib/store"
import { DeviceNameInput } from "@/pages/system"

const STEPS = ["Name", "Panel", "Spotify", "Fertig"]
const KEY = "onboardingStep"
const PANEL_KEY = "onboardingPanelChanged"

/** The guided first setup. Its step survives the trip to Spotify's login page. */
export function Onboarding() {
  const { state, refresh, restart } = useStore()
  const [step, setStepRaw] = useState(() => +(sessionStorage.getItem(KEY) ?? 0))
  const [name, setName] = useState<string | null>(null)
  const [preset, setPreset] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const { info, load } = useSetupInfo(step === 2 ? 4000 : 60000)
  if (!state) return null

  const setStep = (n: number) => {
    sessionStorage.setItem(KEY, String(n))
    setStepRaw(n)
  }
  const currentPreset = presetOf(state.settings.matrix)
  const chosen = preset ?? currentPreset
  const sp = info?.spotify ?? state.spotify

  const next = async () => {
    setBusy(true)
    try {
      if (step === 0) {
        const n = (name ?? state.settings.system.name).trim().replace(/\s+/g, " ") || "Matrix"
        if (n !== state.settings.system.name) await patchSettings({ system: { name: n } })
      }
      if (step === 1) {
        const p = PRESETS.find((x) => x.id === chosen)
        if (p && chosen !== currentPreset) {
          await patchSettings({ matrix: p.values })
          sessionStorage.setItem(PANEL_KEY, "1")
        }
      }
      await refresh()
      setStep(step + 1)
    } catch {
      /* toast shown */
    } finally {
      setBusy(false)
    }
  }

  const finish = async (skip = false) => {
    setBusy(true)
    try {
      await patchSettings({ system: { onboarded: true } })
    } catch {
      setBusy(false)
      return
    }
    sessionStorage.removeItem(KEY)
    const panelChanged = !skip && sessionStorage.getItem(PANEL_KEY)
    sessionStorage.removeItem(PANEL_KEY)
    if (panelChanged) {
      await api("POST", "/api/system", { action: "restart" }).catch(() => {})
      sessionStorage.setItem("panelApplied", "1")
      restart("Panel wird eingestellt…")
    } else {
      await refresh()
    }
  }

  const titles = [
    ["Wie soll die Matrix heißen?", "Der Name erscheint im Browser, auf der Anmeldeseite und in Home Assistant."],
    ["Welche Panels sind angeschlossen?", "Das lässt sich später unter Einstellungen jederzeit ändern."],
    ["Spotify verbinden", "Dann zeigt die Matrix das Cover von dem, was gerade läuft."],
    ["Alles bereit", ""],
  ]

  return (
    <div className="fixed inset-0 z-50 overflow-y-auto bg-background">
      <div className="mx-auto grid min-h-full w-full max-w-xl content-center gap-6 px-4 py-10">
        <div className="flex items-center gap-3">
          <Logo />
          <span className="font-semibold">Erste Einrichtung</span>
          <span className="flex-1" />
          <span className="tabular text-sm text-muted-foreground">
            Schritt {Math.min(step + 1, STEPS.length)} von {STEPS.length}
          </span>
        </div>
        <Progress value={((step + 1) / STEPS.length) * 100} />
        <Card>
          <CardHeader>
            <CardTitle className="text-xl">{titles[step][0]}</CardTitle>
            {titles[step][1] && <CardDescription>{titles[step][1]}</CardDescription>}
          </CardHeader>
          <CardContent>
            {step === 0 && (
              <form
                className="grid gap-2"
                onSubmit={(e) => {
                  e.preventDefault()
                  next()
                }}
              >
                <Label htmlFor="obName">Name</Label>
                <DeviceNameInput id="obName" value={name ?? state.settings.system.name} onChange={setName} />
              </form>
            )}
            {step === 1 && (
              <div className="grid gap-3">
                <PresetPicker value={chosen} onChange={setPreset} withCustom={currentPreset === "custom"} />
                {chosen === "custom" && <p className="text-sm text-muted-foreground">Deine eigenen Einstellungen bleiben, wie sie sind.</p>}
              </div>
            )}
            {step === 2 && (
              <div className="grid gap-4">
                <div className="flex items-center gap-2 text-sm">
                  Status: <SpotifyPill status={sp} />
                </div>
                <SpotifySetup info={info} reload={load} />
              </div>
            )}
            {step === 3 && (
              <ul className="grid gap-3 text-sm">
                {[
                  `Die Matrix heißt jetzt „${state.settings.system.name}“.`,
                  sessionStorage.getItem(PANEL_KEY)
                    ? "Das Panel wird gleich mit den neuen Einstellungen gestartet."
                    : "Das Panel ist eingestellt.",
                  sp === "ok" ? "Spotify ist verbunden." : "Spotify kannst du jederzeit unter Einstellungen verbinden.",
                  "Updates kommen nachts von selbst.",
                ].map((t) => (
                  <li key={t} className="flex gap-3">
                    <CheckIcon className="mt-0.5 size-4 shrink-0 text-primary" />
                    {t}
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
          <CardFooter className="justify-between gap-2">
            {step > 0 && step < 3 ? (
              <Button variant="ghost" onClick={() => setStep(step - 1)} disabled={busy}>
                Zurück
              </Button>
            ) : (
              <span />
            )}
            {step < 2 && (
              <Button onClick={next} disabled={busy}>
                Weiter
              </Button>
            )}
            {step === 2 && (
              <Button variant={sp === "ok" ? "default" : "outline"} onClick={() => setStep(3)}>
                {sp === "ok" ? "Weiter" : "Später"}
              </Button>
            )}
            {step === 3 && (
              <Button onClick={() => finish()} disabled={busy}>
                Los geht’s
              </Button>
            )}
          </CardFooter>
        </Card>
        {step < 3 && (
          <Button variant="link" className="justify-self-center text-muted-foreground" onClick={() => finish(true)} disabled={busy}>
            Einrichtung überspringen
          </Button>
        )}
      </div>
    </div>
  )
}
