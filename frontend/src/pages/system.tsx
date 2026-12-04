import { useCallback, useEffect, useState } from "react"
import { ChevronDownIcon, LifeBuoyIcon, SparklesIcon } from "lucide-react"
import { toast } from "sonner"

import { Confirm, PageTitle, Row, StatusPill, type Tone } from "@/components/common"
import { TrustCard } from "@/components/trust"
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion"
import { Button } from "@/components/ui/button"
import { Card, CardAction, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Separator } from "@/components/ui/separator"
import { Switch } from "@/components/ui/switch"
import { api, patchSettings, type UpdateInfo } from "@/lib/api"
import { useStore } from "@/lib/store"

export function SystemPage() {
  return (
    <>
      <PageTitle description="Gerät, Updates und Zugang.">System</PageTitle>
      <div className="grid items-start gap-6 lg:grid-cols-2">
        <div className="grid gap-6">
          <DeviceCard />
          <UpdateCard />
        </div>
        <div className="grid gap-6">
          <TrustCard />
          <AboutCard />
          <AccessCard />
        </div>
      </div>
    </>
  )
}

export function DeviceNameInput({ value, onChange, id = "devName" }: { value: string; onChange: (v: string) => void; id?: string }) {
  return (
    <Input
      id={id}
      value={value}
      maxLength={32}
      autoComplete="off"
      placeholder="z. B. Wohnzimmer"
      onChange={(e) => onChange(e.target.value)}
    />
  )
}

function DeviceCard() {
  const { state, refresh, restart } = useStore()
  const [name, setName] = useState<string | null>(null)
  if (!state) return null
  const current = state.settings.system.name
  const value = name ?? current
  const saveName = async () => {
    const n = value.trim().replace(/\s+/g, " ")
    if (!n || n === current) return setName(null)
    try {
      await patchSettings({ system: { name: n } })
    } catch {
      return
    }
    await refresh()
    setName(null)
    toast.success("Name gespeichert")
  }
  const SYS: Record<string, [string, string, string, number]> = {
    restart: ["Programm neu starten?", "Die Matrix ist dabei ein paar Sekunden aus.", "Startet neu…", 60],
    reboot: ["Raspberry Pi neu starten?", "Die Matrix ist etwa eine Minute dunkel.", "Pi startet neu…", 180],
    poweroff: ["Raspberry Pi ausschalten?", "Danach muss er durch Aus- und Einstecken wieder gestartet werden.", "Pi wird ausgeschaltet…", 0],
  }
  const run = async (a: string) => {
    try {
      await api("POST", "/api/system", { action: a })
    } catch {
      return
    }
    if (a === "poweroff") toast(SYS[a][2])
    else restart(SYS[a][2], SYS[a][3])
  }
  const facts: [string, string][] = [
    ["Adresse", location.host],
    ...(state.pi_model ? [["Modell", state.pi_model] as [string, string]] : []),
    ["Größe", `${state.size[0]} × ${state.size[1]} LEDs`],
    ["Version", state.commit ? `${state.version} (${state.commit})` : state.version],
  ]
  return (
    <Card>
      <CardHeader>
        <CardTitle>Gerät</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-5">
        <form
          className="grid gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            saveName()
          }}
        >
          <Label htmlFor="devName">Name</Label>
          <div className="flex gap-2">
            <DeviceNameInput value={value} onChange={setName} />
            <Button type="submit" variant="outline" disabled={name === null || name.trim() === current}>
              Speichern
            </Button>
          </div>
          <p className="text-sm text-muted-foreground">Erscheint im Browser und in Home Assistant.</p>
        </form>
        <Separator />
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-6 gap-y-2 text-sm">
          {facts.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="text-muted-foreground">{k}</dt>
              <dd className="tabular truncate text-right">{v}</dd>
            </div>
          ))}
        </dl>
      </CardContent>
      <CardFooter className="flex-wrap gap-2">
        <Button
          variant={state.hello_left > 0 ? "secondary" : "outline"}
          className="w-full"
          onClick={() =>
            api("POST", "/api/hello", { seconds: state.hello_left > 0 ? 0 : 20 })
              .then(refresh)
              .catch(() => {})
          }
        >
          <span className="tabular">{state.hello_left > 0 ? `Startbildschirm ausblenden (${Math.ceil(state.hello_left)} s)` : "Startbildschirm zeigen"}</span>
        </Button>
        {(["restart", "reboot", "poweroff"] as const).map((a) => (
          <Confirm key={a} title={SYS[a][0]} description={SYS[a][1]} action={a === "poweroff" ? "Ausschalten" : "Neu starten"} destructive={a === "poweroff"} onConfirm={() => run(a)}>
            <Button variant={a === "poweroff" ? "destructive" : "outline"} className="flex-1">
              {{ restart: "Programm neu starten", reboot: "Pi neu starten", poweroff: "Ausschalten" }[a]}
            </Button>
          </Confirm>
        ))}
      </CardFooter>
    </Card>
  )
}

export function useUpdate() {
  const [u, setU] = useState<UpdateInfo | null>(null)
  const [checking, setChecking] = useState(false)
  const load = useCallback(async (check = false) => {
    setChecking(check)
    try {
      let next = await api<UpdateInfo>(check ? "POST" : "GET", check ? "/api/update/check" : "/api/update", undefined, !check)
      if (!check && !next.available && !next.check_error && next.managed) {
        setChecking(true)
        next = await api<UpdateInfo>("POST", "/api/update/check", undefined, true)
      }
      setU(next)
    } catch {
      /* toast shown */
    } finally {
      setChecking(false)
    }
  }, [])
  useEffect(() => {
    load()
  }, [load])
  return { u, setU, load, checking }
}

function UpdateCard() {
  const { state, refresh, restart } = useStore()
  const { u, setU, load, checking } = useUpdate()
  const [branch, setBranch] = useState<string | null>(null)
  if (!state) return null

  let pill: [string, Tone] = ["–", "muted"]
  let text = "Suche nach Updates…"
  const a = u?.available
  if (u?.pending) {
    pill = ["Läuft", "warn"]
    text = "Das Update wird installiert. Die Matrix startet gleich neu."
  } else if (u && !u.managed) {
    pill = ["Entwicklung", "muted"]
    text = "Diese Installation wird nicht über GitHub aktualisiert."
  } else if (u?.check_error) {
    pill = ["Unbekannt", "warn"]
    text = u.check_error
  } else if (a && a.behind > 0) {
    pill = ["Update verfügbar", "warn"]
    text = a.behind === 1 ? "Eine Neuerung ist verfügbar:" : `${a.behind} Neuerungen sind verfügbar:`
  } else if (a) {
    pill = ["Aktuell", "ok"]
    text = "Die Matrix ist auf dem neuesten Stand."
  }
  if (checking) text = "Suche nach Updates…"
  const failed = u?.last && u.last.state === "failed" && Date.now() / 1000 - u.last.at < 86400

  const install = async () => {
    try {
      setU(await api<UpdateInfo>("POST", "/api/update/install"))
    } catch {
      return
    }
    restart("Update wird installiert…", 900)
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Updates</CardTitle>
        <CardAction>
          <StatusPill tone={pill[1]}>{pill[0]}</StatusPill>
        </CardAction>
      </CardHeader>
      <CardContent className="grid gap-4">
        <p className="text-sm text-muted-foreground">{text}</p>
        {!checking && a && a.behind > 0 && a.changes.length > 0 && (
          <ul className="grid list-disc gap-1 pl-5 text-sm">
            {a.changes.slice(0, 8).map((c, i) => (
              <li key={i}>{c}</li>
            ))}
          </ul>
        )}
        {failed && <p className="text-sm text-destructive">Letztes Update: {u!.last!.message}.</p>}
        <div className="flex flex-wrap gap-2">
          {a && a.behind > 0 && !u?.pending && (
            <Confirm title="Update jetzt installieren?" description="Die Matrix ist dabei kurz aus." action="Installieren" onConfirm={install}>
              <Button>Jetzt aktualisieren</Button>
            </Confirm>
          )}
          <Button variant="outline" disabled={checking} onClick={() => load(true)}>
            Nach Updates suchen
          </Button>
        </div>
        <Separator />
        <Row label="Nachts automatisch installieren" htmlFor="autoUp">
          <Switch
            id="autoUp"
            checked={state.settings.system.auto_update}
            onCheckedChange={(v) => patchSettings({ system: { auto_update: v } }).then(refresh).catch(() => {})}
          />
        </Row>
        <Collapsible>
          <CollapsibleTrigger asChild>
            <Button variant="ghost" className="w-full justify-between px-2 text-muted-foreground">
              Update-Kanal
              <ChevronDownIcon />
            </Button>
          </CollapsibleTrigger>
          <CollapsibleContent className="grid gap-2 pt-3">
            <Label htmlFor="branch">Branch auf GitHub</Label>
            <Input
              id="branch"
              spellCheck={false}
              placeholder="main"
              value={branch ?? state.settings.system.branch}
              onChange={(e) => setBranch(e.target.value)}
              onBlur={() => {
                if (branch === null) return
                const b = branch.trim() || "main"
                setBranch(null)
                if (b !== state.settings.system.branch)
                  patchSettings({ system: { branch: b } })
                    .then(refresh)
                    .then(() => load(true))
                    .catch(() => {})
              }}
            />
            <p className="text-sm text-muted-foreground">
              Nur zum Testen ändern. Standard ist <b className="text-foreground">main</b>.
            </p>
          </CollapsibleContent>
        </Collapsible>
      </CardContent>
    </Card>
  )
}

function AboutCard() {
  const [news, setNews] = useState<{ changes: string[]; at: number | null } | null>(null)
  useEffect(() => {
    api<{ changes: string[]; at: number | null }>("GET", "/api/update/news", undefined, true)
      .then(setNews)
      .catch(() => {})
  }, [])
  const HELP: [string, string][] = [
    ["Die Matrix zeigt kein Cover", "Prüfe unter Einrichtung, ob Spotify „Verbunden“ zeigt. Cover erscheinen nur, wenn wirklich etwas läuft."],
    ["Streifen oder Flackern", "Unter Einrichtung → Panel die Bauart prüfen. Bei Flackern die GPIO-Verzögerung um 1 erhöhen."],
    ["Die Seite ist nicht erreichbar", "Die Matrix kurz vom Strom nehmen. Nach etwa einer Minute ist sie wieder da."],
    ["Passwort vergessen", "Über SSH die Datei /var/lib/matrixd/auth.json löschen. Danach zeigt die Matrix einen neuen Code."],
  ]
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <SparklesIcon className="size-4 text-primary" /> Neu in dieser Version
        </CardTitle>
        {news?.at && <CardDescription>Installiert am {new Date(news.at * 1000).toLocaleDateString("de-DE")}</CardDescription>}
      </CardHeader>
      <CardContent className="grid gap-5">
        {news && news.changes.length > 0 ? (
          <ul className="grid list-disc gap-1 pl-5 text-sm">
            {news.changes.slice(0, 8).map((c, i) => (
              <li key={i}>{c}</li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">Nach dem nächsten Update steht hier, was sich geändert hat.</p>
        )}
        <Separator />
        <div className="grid gap-3">
          <p className="flex items-center gap-2 text-sm font-medium">
            <LifeBuoyIcon className="size-4 text-muted-foreground" /> Hilfe
          </p>
          <Accordion type="single" collapsible className="-mt-1">
            {HELP.map(([q, a]) => (
              <AccordionItem key={q} value={q} className="border-b-0">
                <AccordionTrigger className="py-2 font-normal">{q}</AccordionTrigger>
                <AccordionContent className="text-muted-foreground">{a}</AccordionContent>
              </AccordionItem>
            ))}
          </Accordion>
        </div>
      </CardContent>
    </Card>
  )
}

function AccessCard() {
  const [open, setOpen] = useState(false)
  const [cur, setCur] = useState("")
  const [nw, setNw] = useState("")
  const [nw2, setNw2] = useState("")
  const save = async () => {
    if (nw.length < 8) return toast.error("Mindestens 8 Zeichen")
    if (nw !== nw2) return toast.error("Die neuen Passwörter sind nicht gleich")
    try {
      await api("POST", "/api/password", { current: cur, new: nw })
    } catch {
      return
    }
    setCur("")
    setNw("")
    setNw2("")
    setOpen(false)
    toast.success("Passwort geändert")
  }
  return (
    <Card>
      <CardHeader>
        <CardTitle>Zugang</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4">
        <Collapsible open={open} onOpenChange={setOpen}>
          <CollapsibleTrigger asChild>
            <Button variant="ghost" className="w-full justify-between px-2">
              Passwort ändern
              <ChevronDownIcon className={open ? "rotate-180 transition-transform" : "transition-transform"} />
            </Button>
          </CollapsibleTrigger>
          <CollapsibleContent>
            <form
              className="grid gap-4 pt-3"
              onSubmit={(e) => {
                e.preventDefault()
                save()
              }}
            >
              <div className="grid gap-2">
                <Label htmlFor="pwOld">Aktuelles Passwort</Label>
                <Input id="pwOld" type="password" autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)} />
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="grid gap-2">
                  <Label htmlFor="pwNew">Neues Passwort</Label>
                  <Input id="pwNew" type="password" autoComplete="new-password" minLength={8} value={nw} onChange={(e) => setNw(e.target.value)} />
                </div>
                <div className="grid gap-2">
                  <Label htmlFor="pwNew2">Wiederholen</Label>
                  <Input id="pwNew2" type="password" autoComplete="new-password" minLength={8} value={nw2} onChange={(e) => setNw2(e.target.value)} />
                </div>
              </div>
              <div className="flex items-center justify-between gap-3">
                <span className="text-sm text-muted-foreground">Andere Geräte werden danach abgemeldet.</span>
                <Button type="submit">Speichern</Button>
              </div>
            </form>
          </CollapsibleContent>
        </Collapsible>
        <Separator />
        <form method="post" action="/logout" className="flex items-center justify-between gap-3">
          <span className="text-sm text-muted-foreground">Auf diesem Gerät abmelden.</span>
          <Button type="submit" variant="outline">
            Abmelden
          </Button>
        </form>
        <div className="flex items-center justify-between gap-3">
          <span className="text-sm text-muted-foreground">Überall abmelden, z. B. wenn ein Handy verloren ging.</span>
          <Button
            variant="ghost"
            onClick={() =>
              api("POST", "/api/logout-all")
                .then(() => (location.href = "/login"))
                .catch(() => {})
            }
          >
            Überall abmelden
          </Button>
        </div>
      </CardContent>
    </Card>
  )
}
