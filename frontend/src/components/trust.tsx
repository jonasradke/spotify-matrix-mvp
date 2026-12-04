import { useState } from "react"
import { DownloadIcon, ShieldCheckIcon } from "lucide-react"

import { StatusPill } from "@/components/common"
import { useSetupInfo } from "@/components/spotify"
import { Button } from "@/components/ui/button"
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { platform, promptInstall, usePwa } from "@/lib/pwa"

const STEPS: Record<string, { label: string; steps: string[] }> = {
  ios: {
    label: "iPhone",
    steps: [
      "Diese Seite in Safari öffnen und oben auf „Zertifikat laden“ tippen, dann „Erlauben“.",
      "Einstellungen öffnen → oben „Profil geladen“ → Installieren (Code eingeben) → Installieren.",
      "Einstellungen → Allgemein → Info → ganz unten Zertifikatsvertrauenseinstellungen → den Schalter für die Matrix einschalten.",
      "Diese Seite neu laden. Danach: Teilen → „Zum Home-Bildschirm“.",
    ],
  },
  android: {
    label: "Android",
    steps: [
      "Oben auf „Zertifikat laden“ tippen.",
      "Einstellungen → Sicherheit → Weitere Sicherheitseinstellungen → Verschlüsselung & Anmeldedaten → Zertifikat installieren → CA-Zertifikat → „Trotzdem installieren“ → die geladene Datei wählen. (Der genaue Weg unterscheidet sich je nach Hersteller – sonst in den Einstellungen nach „Zertifikat“ suchen.)",
      "Chrome ganz schließen und diese Seite neu öffnen. Danach im Menü „App installieren“.",
    ],
  },
  windows: {
    label: "Windows",
    steps: [
      "Oben auf „Zertifikat laden“ klicken und die Datei öffnen.",
      "Zertifikat installieren → Aktueller Benutzer → „Alle Zertifikate in folgendem Speicher speichern“ → Durchsuchen → Vertrauenswürdige Stammzertifizierungsstellen → Fertig stellen → Ja.",
      "Den Browser ganz schließen und diese Seite neu öffnen.",
    ],
  },
  mac: {
    label: "Mac",
    steps: [
      "Oben auf „Zertifikat laden“ klicken und die Datei öffnen – sie landet in der Schlüsselbundverwaltung.",
      "Dort das Zertifikat „Matrix …“ doppelklicken → Vertrauen → „Bei Verwendung dieses Zertifikats“: Immer vertrauen.",
      "Den Browser ganz schließen und diese Seite neu öffnen.",
    ],
  },
}

/** Install the Matrix's own certificate authority, so the browser trusts it and the app (PWA) works. */
export function TrustCard() {
  const { trust, canInstall, installed } = usePwa()
  const { info } = useSetupInfo(60000)
  const [tab, setTab] = useState<string>(() => {
    const p = platform()
    return p === "other" ? "windows" : p
  })
  const trusted = trust === "trusted"
  const https = location.protocol === "https:"

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <ShieldCheckIcon className="size-4 text-primary" /> Sichere Verbindung und App
        </CardTitle>
        <CardDescription>
          {trusted
            ? "Dieses Gerät vertraut der Matrix: keine Warnung mehr, und sie lässt sich als App installieren."
            : "Einmal pro Gerät das Zertifikat der Matrix installieren. Danach gibt es keine Warnung mehr, und die Matrix lässt sich als App installieren."}
        </CardDescription>
        <CardAction>
          {trust === "checking" ? null : trusted ? (
            <StatusPill tone="ok">{installed ? "Als App installiert" : "Vertrauenswürdig"}</StatusPill>
          ) : (
            <StatusPill tone="warn">Nicht installiert</StatusPill>
          )}
        </CardAction>
      </CardHeader>
      <CardContent className="grid gap-4">
        {trusted ? (
          !installed && (
            <div className="grid gap-3 text-sm">
              {canInstall ? (
                <Button className="justify-self-start" onClick={promptInstall}>
                  Als App installieren
                </Button>
              ) : (
                <p className="text-muted-foreground">
                  {platform() === "ios"
                    ? "In Safari: Teilen → „Zum Home-Bildschirm“."
                    : "Im Browser-Menü: „App installieren“ bzw. „Zum Startbildschirm hinzufügen“."}
                </p>
              )}
            </div>
          )
        ) : (
          <>
            <Button asChild className="justify-self-start">
              <a href="/ca.crt" download>
                <DownloadIcon /> Zertifikat laden
              </a>
            </Button>
            <Tabs value={tab} onValueChange={setTab}>
              <TabsList className="w-full">
                {Object.entries(STEPS).map(([k, v]) => (
                  <TabsTrigger key={k} value={k}>
                    {v.label}
                  </TabsTrigger>
                ))}
              </TabsList>
              {Object.entries(STEPS).map(([k, v]) => (
                <TabsContent key={k} value={k}>
                  <ol className="grid list-decimal gap-2 pt-2 pl-5 text-sm leading-relaxed">
                    {v.steps.map((s) => (
                      <li key={s}>{s}</li>
                    ))}
                  </ol>
                </TabsContent>
              ))}
            </Tabs>
            {!https && <p className="text-sm text-muted-foreground">Öffne die Matrix dafür über https://.</p>}
          </>
        )}
        {info?.ca_fingerprint && (
          <Collapsible>
            <CollapsibleTrigger asChild>
              <Button variant="link" className="h-auto justify-start px-0 text-muted-foreground">
                Ist das wirklich meine Matrix?
              </Button>
            </CollapsibleTrigger>
            <CollapsibleContent className="grid gap-2 pt-2 text-sm text-muted-foreground">
              <p>
                Das Zertifikat gilt nur für Adressen auf <b className="text-foreground">.local</b> – es kann keine anderen Websites
                ausweisen. Sein Fingerabdruck (SHA-256), zum Vergleichen beim Installieren:
              </p>
              <code className="rounded-md bg-muted px-2 py-1.5 font-mono text-xs break-all">{info.ca_fingerprint}</code>
            </CollapsibleContent>
          </Collapsible>
        )}
      </CardContent>
    </Card>
  )
}
