import { useCallback, useEffect, useState } from "react"
import { CheckIcon, CopyIcon, ExternalLinkIcon, InfoIcon } from "lucide-react"
import { toast } from "sonner"

import { Confirm, StatusPill, type Tone } from "@/components/common"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Avatar, AvatarBadge, AvatarFallback, AvatarImage } from "@/components/ui/avatar"
import { Badge } from "@/components/ui/badge"
import { Skeleton } from "@/components/ui/skeleton"
import { Button } from "@/components/ui/button"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { api, type SetupInfo, type SpotifyStatus } from "@/lib/api"
import { useStore } from "@/lib/store"

export const SPOTIFY_STATUS: Record<SpotifyStatus, [string, Tone]> = {
  ok: ["Verbunden", "ok"],
  unlinked: ["Nicht angemeldet", "warn"],
  relink: ["Neu anmelden", "warn"],
  error: ["Spotify nicht erreichbar", "err"],
  unconfigured: ["Nicht eingerichtet", "warn"],
}

export function SpotifyLogo({ className = "size-5" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="#1ed760" aria-hidden>
      <path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm4.6 14.4a.6.6 0 0 1-.9.2c-2.4-1.5-5.4-1.8-9-1a.6.6 0 1 1-.3-1.2c3.9-.9 7.3-.5 10 1.1.3.2.4.6.2.9zm1.2-2.7a.8.8 0 0 1-1 .3c-2.7-1.7-6.9-2.2-10.2-1.2a.8.8 0 0 1-.4-1.5c3.7-1.1 8.4-.6 11.4 1.3.3.2.4.7.2 1.1zm.1-2.8C14.6 9 9.2 8.8 6.1 9.7a.9.9 0 1 1-.5-1.8c3.6-1.1 9.5-.9 13.3 1.4a.9.9 0 0 1-1 1.6z" />
    </svg>
  )
}

/** Loads /api/setup and keeps it fresh while mounted. */
export function useSetupInfo(every = 5000) {
  const [info, setInfo] = useState<SetupInfo | null>(null)
  const load = useCallback(async () => {
    try {
      setInfo(await api<SetupInfo>("GET", "/api/setup", undefined, true))
    } catch {
      /* status chip shows it */
    }
  }, [])
  useEffect(() => {
    load()
    const t = setInterval(load, every)
    return () => clearInterval(t)
  }, [load, every])
  return { info, load }
}

function CopyField({ value }: { value: string }) {
  const [done, setDone] = useState(false)
  return (
    <div className="flex items-center gap-2 rounded-md border bg-muted/40 py-1 pr-1 pl-3">
      <code className="min-w-0 flex-1 truncate font-mono text-sm">{value}</code>
      <Button
        type="button"
        variant="ghost"
        size="sm"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(value)
            setDone(true)
            setTimeout(() => setDone(false), 1500)
          } catch {
            toast.error("Kopieren geht hier nicht – bitte von Hand markieren")
          }
        }}
      >
        {done ? <CheckIcon /> : <CopyIcon />}
        {done ? "Kopiert" : "Kopieren"}
      </Button>
    </div>
  )
}

function Step({ n, children }: { n: number; children: React.ReactNode }) {
  return (
    <li className="grid grid-cols-[1.75rem_minmax(0,1fr)] gap-3">
      <span className="tabular grid size-7 place-items-center rounded-full bg-muted text-sm font-medium">{n}</span>
      <div className="grid gap-3 pt-0.5 text-sm leading-relaxed">{children}</div>
    </li>
  )
}

/** Everything to connect Spotify: the app keys, then the login. Used on the Einrichtung page and in the first setup. */
export function SpotifySetup({ info, reload }: { info: SetupInfo | null; reload: () => void }) {
  const { state, refresh } = useStore()
  const [editing, setEditing] = useState(false)
  const [id, setId] = useState<string | null>(null)
  const [secret, setSecret] = useState("")
  const [redirect, setRedirect] = useState<string | null>(null)
  const sp: SpotifyStatus = info?.spotify ?? state?.spotify ?? "unconfigured"
  const c = info?.credentials

  if (!info) return <p className="text-sm text-muted-foreground">Lade…</p>

  const shared = info.shared_app && !info.own_app
  const target = new URL(info.redirect_uri)
  const wrongHost = target.host !== location.host

  const save = async () => {
    const p: Record<string, string> = {
      spotify_client_id: (id ?? c?.spotify_client_id ?? "").trim(),
      spotify_redirect_uri: (redirect ?? c?.spotify_redirect_uri ?? "").trim(),
    }
    if (secret.trim()) p.spotify_client_secret = secret.trim()
    if (!p.spotify_client_id) return toast.error("Bitte die Client ID eintragen")
    try {
      await api("PATCH", "/api/credentials", p)
    } catch {
      return
    }
    setSecret("")
    location.href = "/spotify/login"
  }

  const hostHint = wrongHost && (
    <Alert>
      <AlertTitle>Bitte über die richtige Adresse öffnen</AlertTitle>
      <AlertDescription>
        <p>
          Spotify leitet nach der Anmeldung zu <b className="text-foreground">{target.host}</b> zurück. Öffne die Einrichtung über diese Adresse.
        </p>
        <Button asChild size="sm" variant="outline" className="mt-3">
          <a href={`${target.origin}/#setup`}>{target.host} öffnen</a>
        </Button>
      </AlertDescription>
    </Alert>
  )

  if (!editing && (sp === "ok" || sp === "error")) {
    return (
      <SpotifyAccount
        error={sp === "error"}
        onLogout={() =>
          api("POST", "/spotify/logout")
            .then(() => {
              refresh()
              reload()
            })
            .catch(() => {})
        }
      />
    )
  }

  if (!editing && (sp === "unlinked" || sp === "relink")) {
    return (
      <div className="grid gap-4">
        {hostHint}
        <p className="text-sm text-muted-foreground">
          {shared
            ? "Melde dich mit deinem Spotify-Konto an. Danach zeigt die Matrix das Cover von dem, was du hörst."
            : "Die Zugangsdaten sind gespeichert. Melde dich jetzt mit deinem Spotify-Konto an."}
        </p>
        <Button asChild size="lg" className="justify-self-start">
          <a href="/spotify/login">
            <SpotifyLogo className="size-5 [&_path]:fill-current" /> Mit Spotify anmelden
          </a>
        </Button>
        {shared && (
          <p className="text-sm text-muted-foreground">
            Klappt die Anmeldung nicht? Dann muss dein Spotify-Konto erst für die Matrix freigeschaltet werden – schick dafür die
            E-Mail-Adresse deines Spotify-Kontos an die Person, die dir die Matrix eingerichtet hat.
          </p>
        )}
        <Button variant="link" className="h-auto justify-self-start px-0 text-muted-foreground" onClick={() => setEditing(true)}>
          {shared ? "Eigene Spotify-App verwenden (für Entwickler)" : "Zugangsdaten ändern"}
        </Button>
      </div>
    )
  }

  return (
    <div className="grid gap-5">
      {hostHint}
      <p className="text-sm text-muted-foreground">
        Spotify braucht dafür einmalig eine eigene kleine „App“. Das ist kostenlos und dauert etwa zwei Minuten.
      </p>
      <ol className="grid gap-5">
        <Step n={1}>
          <p>
            Öffne das{" "}
            <a className="inline-flex items-center gap-1 font-medium text-foreground underline underline-offset-4" href="https://developer.spotify.com/dashboard" target="_blank" rel="noopener">
              Spotify Developer Dashboard <ExternalLinkIcon className="size-3.5" />
            </a>
            , melde dich an und klicke auf <b>Create app</b>.
          </p>
        </Step>
        <Step n={2}>
          <p>
            Name und Beschreibung sind egal, z. B. „Matrix“. Trage bei <b>Redirect URIs</b> genau diese Adresse ein:
          </p>
          <CopyField value={info.redirect_uri} />
          <p>
            Wähle bei den APIs <b>Web API</b> aus und speichere.
          </p>
        </Step>
        <Step n={3}>
          <p>
            Öffne in der App die <b>Settings</b> und kopiere <b>Client ID</b> und <b>Client secret</b> hierher:
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="grid gap-2">
              <Label htmlFor="spId">Client ID</Label>
              <Input
                id="spId"
                autoComplete="off"
                spellCheck={false}
                placeholder="32 Zeichen"
                value={id ?? c?.spotify_client_id ?? ""}
                onChange={(e) => setId(e.target.value)}
              />
            </div>
            <div className="grid gap-2">
              <Label htmlFor="spSecret">Client secret (optional)</Label>
              <Input
                id="spSecret"
                type="password"
                autoComplete="off"
                spellCheck={false}
                placeholder={c?.spotify_client_secret ? "•••••••• (gespeichert)" : "leer = Anmeldung mit PKCE"}
                value={secret}
                onChange={(e) => setSecret(e.target.value)}
              />
            </div>
          </div>
        </Step>
        <Step n={4}>
          <p>Speichern und mit deinem Spotify-Konto anmelden.</p>
          <div className="flex flex-wrap gap-2">
            <Button onClick={save}>Speichern und anmelden</Button>
            {sp !== "unconfigured" && (
              <Button variant="ghost" onClick={() => setEditing(false)}>
                Abbrechen
              </Button>
            )}
            {info.shared_app && info.own_app && (
              <Button
                variant="ghost"
                onClick={() =>
                  api("PATCH", "/api/credentials", { spotify_client_id: "", spotify_client_secret: "" })
                    .then(() => {
                      setEditing(false)
                      reload()
                      refresh()
                    })
                    .catch(() => {})
                }
              >
                Gemeinsame App verwenden
              </Button>
            )}
          </div>
        </Step>
      </ol>
      <Collapsible>
        <CollapsibleTrigger asChild>
          <Button variant="link" className="h-auto justify-start px-0 text-muted-foreground">
            Ich öffne die Matrix über eine andere Adresse
          </Button>
        </CollapsibleTrigger>
        <CollapsibleContent className="grid gap-2 pt-2">
          <Label htmlFor="spRedirect">Redirect URI (nur ändern, wenn nötig)</Label>
          <Input
            id="spRedirect"
            spellCheck={false}
            placeholder={`https://${info.web_host}/callback`}
            value={redirect ?? c?.spotify_redirect_uri ?? ""}
            onChange={(e) => setRedirect(e.target.value)}
          />
        </CollapsibleContent>
      </Collapsible>
    </div>
  )
}

export function SpotifyPill({ status }: { status: SpotifyStatus }) {
  const [t, k] = SPOTIFY_STATUS[status] ?? ["–", "muted"]
  return <StatusPill tone={k}>{t}</StatusPill>
}

type Profile = { name: string; image: string | null; product: string | null; url: string | null }

/** The signed-in Spotify account: picture, name, plan, and what to do with it. */
function SpotifyAccount({ error, onLogout }: { error: boolean; onLogout: () => void }) {
  const [profile, setProfile] = useState<Profile | null | undefined>(undefined)
  useEffect(() => {
    api<{ profile: Profile | null }>("GET", "/api/spotify/profile", undefined, true)
      .then((r) => setProfile(r.profile))
      .catch(() => setProfile(null))
  }, [])
  const initials = (profile?.name ?? "")
    .split(/\s+/)
    .map((w) => w[0])
    .join("")
    .slice(0, 2)
    .toUpperCase()

  return (
    <div className="grid gap-4">
      <div className="flex items-center gap-4 rounded-lg border bg-muted/30 p-4">
        {profile === undefined ? (
          <Skeleton className="size-12 rounded-full" />
        ) : (
          <Avatar className="size-12">
            {profile?.image && <AvatarImage src={profile.image} alt="" />}
            <AvatarFallback className="text-base">{initials || <SpotifyLogo />}</AvatarFallback>
            <AvatarBadge className="size-5 bg-background ring-background">
              <SpotifyLogo className="size-5" />
            </AvatarBadge>
          </Avatar>
        )}
        <div className="grid min-w-0 flex-1 gap-1">
          {profile === undefined ? (
            <Skeleton className="h-5 w-32" />
          ) : (
            <p className="truncate font-semibold">{profile?.name || "Spotify-Konto"}</p>
          )}
          <div className="flex flex-wrap items-center gap-1.5">
            {error ? <StatusPill tone="err">Spotify nicht erreichbar</StatusPill> : <StatusPill tone="ok">Verbunden</StatusPill>}
            {profile?.product === "premium" && <Badge variant="outline">Premium</Badge>}
            {profile?.product === "free" && <Badge variant="outline">Free</Badge>}
          </div>
        </div>
        {profile?.url && (
          <Button variant="ghost" size="icon" asChild>
            <a href={profile.url} target="_blank" rel="noopener" aria-label="Profil auf Spotify öffnen">
              <ExternalLinkIcon />
            </a>
          </Button>
        )}
      </div>
      {profile?.product === "free" && (
        <Alert>
          <InfoIcon />
          <AlertDescription>
            Das Cover zeigt die Matrix auch mit Spotify Free. Pause und Titel wechseln geht über die Matrix nur mit Premium.
          </AlertDescription>
        </Alert>
      )}
      <p className="text-sm text-muted-foreground">Die Matrix zeigt automatisch das Cover von dem, was dieses Konto gerade hört.</p>
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="outline" asChild>
          <a href="/spotify/login">Anderes Konto</a>
        </Button>
        <Confirm
          title="Spotify trennen?"
          description="Die Matrix zeigt danach keine Cover mehr, bis du dich wieder anmeldest."
          action="Trennen"
          destructive
          onConfirm={onLogout}
        >
          <Button variant="destructive">Trennen</Button>
        </Confirm>
      </div>
    </div>
  )
}
