import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { fontsReady } from "@/lib/fonts-ready";
import { Gamepad2Icon, PaletteIcon, RadioIcon, Settings2Icon } from "lucide-react";
import { toast } from "sonner";

import "./index.css";
import { Dot, Logo, useStatus } from "@/components/common";
import { Onboarding } from "@/components/onboarding";
import { Toaster } from "@/components/ui/sonner";
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { go } from "@/lib/nav";
import { registerServiceWorker } from "@/lib/pwa";
import { StoreProvider, useStore } from "@/lib/store";
import { cn } from "@/lib/utils";
import { DisplayPage } from "@/pages/display";
import { HomePage } from "@/pages/home";
import { PlayPage } from "@/pages/play";
import { SettingsPage } from "@/pages/settings";

/** Four places: what is on now, how it looks, games, everything else. */
const TABS = [
  { id: "home", label: "Jetzt", icon: RadioIcon },
  { id: "display", label: "Anzeige", icon: PaletteIcon },
  { id: "play", label: "Spielen", icon: Gamepad2Icon },
  { id: "settings", label: "Einstellungen", icon: Settings2Icon },
] as const;
type Tab = (typeof TABS)[number]["id"];
export type Route = { tab: Tab; area: string | null };

// links from earlier versions (bookmarks, the onboarding, redirects)
const LEGACY: Record<string, string> = {
  start: "",
  setup: "settings/spotify",
  system: "settings/device",
};

function parse(): Route {
  let h = location.hash.slice(1);
  if (h in LEGACY) h = LEGACY[h];
  const [tab, area] = h.split("/");
  if (tab === "display") return { tab: "display", area: null };
  if (tab === "play") return { tab: "play", area: null };
  if (tab === "settings") return { tab: "settings", area: area || null };
  return { tab: "home", area: null };
}

// messages from redirects (login, Spotify) arrive as query parameters
const q = new URLSearchParams(location.search);
const spotifyResult = q.get("spotify");
const welcome = q.get("welcome");
if (q.toString())
  history.replaceState(null, "", location.pathname + location.hash);

function StatusChip() {
  const s = useStatus();
  if (s.tone === "ok") return null; // all good: nothing to say
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          onClick={() => s.error && go("settings/panel")}
          className={cn(
            "inline-flex h-7 items-center gap-2 rounded-full border px-3 text-xs font-medium whitespace-nowrap",
            s.error
              ? "cursor-pointer border-destructive/40 text-destructive"
              : "cursor-default text-muted-foreground",
          )}
          aria-live="polite"
        >
          <Dot tone={s.tone} pulse={s.tone === "warn"} />
          {s.text}
        </button>
      </TooltipTrigger>
      {s.tip && <TooltipContent className="max-w-xs">{s.tip}</TooltipContent>}
    </Tooltip>
  );
}

function App() {
  const { state } = useStore();
  const [route, setRoute] = useState<Route>(parse);

  useEffect(() => {
    const on = () => setRoute(parse());
    window.addEventListener("hashchange", on);
    window.addEventListener("popstate", on);
    window.addEventListener("matrix:route", on);
    return () => {
      window.removeEventListener("hashchange", on);
      window.removeEventListener("popstate", on);
      window.removeEventListener("matrix:route", on);
    };
  }, []);
  useEffect(() => {
    if (spotifyResult === "ok") toast.success("Spotify ist verbunden");
    else if (spotifyResult) toast.error("Spotify-Anmeldung hat nicht geklappt");
    if (welcome) toast.success("Eingerichtet – willkommen!");
  }, []);

  const needsSpotify =
    state && ["unconfigured", "unlinked", "relink"].includes(state.spotify);
  const badge: Partial<Record<Tab, boolean>> = {
    settings: !!needsSpotify || !!state?.display_error,
  };

  if (state && !state.settings.system.onboarded) return <Onboarding />;

  return (
    <div className="min-h-svh pb-24 md:pb-12">
      <header className="sticky top-0 z-40 border-b bg-background">
        <div className="mx-auto flex h-14 max-w-6xl items-center gap-3 px-4 md:px-6">
          <a
            href="/"
            onClick={(e) => (e.preventDefault(), go("home"))}
            className="flex min-w-0 items-center gap-2.5"
          >
            <Logo className="size-7" />
            <span className="truncate font-semibold tracking-tight">
              {state?.settings.system.name ?? "Matrix"}
            </span>
          </a>
          <StatusChip />
          <span className="flex-1" />
          <nav
            className="hidden items-center gap-1 md:flex"
            aria-label="Bereiche"
          >
            {TABS.map((t) => (
              <button
                key={t.id}
                onClick={() => go(t.id)}
                aria-current={route.tab === t.id ? "page" : undefined}
                className={cn(
                  "relative rounded-full px-3.5 py-1.5 text-sm font-medium text-muted-foreground transition-colors hover:text-foreground",
                  route.tab === t.id && "bg-secondary text-foreground",
                )}
              >
                {t.label}
                {badge[t.id] && (
                  <span
                    className="absolute top-1 right-1.5 size-1.5 rounded-full bg-warning"
                    aria-label="braucht Aufmerksamkeit"
                  />
                )}
              </button>
            ))}
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-6 md:px-6 md:py-10">
        {route.tab === "home" && <HomePage />}
        {route.tab === "display" && <DisplayPage />}
        {route.tab === "play" && <PlayPage />}
        {route.tab === "settings" && <SettingsPage area={route.area} />}
      </main>

      <nav
        className="fixed inset-x-0 bottom-0 z-40 grid grid-cols-4 border-t bg-background pb-[env(safe-area-inset-bottom)] md:hidden"
        aria-label="Bereiche"
      >
        {TABS.map((t) => (
          <button
            key={t.id}
            onClick={() => go(t.id)}
            aria-current={route.tab === t.id ? "page" : undefined}
            className={cn(
              "relative flex min-h-14 flex-col items-center justify-center gap-1 text-[11px] font-medium text-muted-foreground",
              route.tab === t.id && "text-foreground",
            )}
          >
            <t.icon
              className="size-5"
              strokeWidth={route.tab === t.id ? 2.2 : 1.75}
            />
            {t.label}
            {badge[t.id] && (
              <span className="absolute top-2 left-[calc(50%+9px)] size-1.5 rounded-full bg-warning" />
            )}
          </button>
        ))}
      </nav>
    </div>
  );
}

registerServiceWorker();

fontsReady().then(() =>
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <StoreProvider>
        <TooltipProvider delayDuration={300}>
          <App />
          <Toaster />
        </TooltipProvider>
      </StoreProvider>
    </StrictMode>,
  ),
);
