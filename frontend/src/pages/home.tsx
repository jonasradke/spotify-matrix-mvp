import { useEffect, useRef, useState } from "react";
import {
  ChevronRightIcon,
  MusicIcon,
  PauseIcon,
  PlayIcon,
  SkipBackIcon,
  SkipForwardIcon,
  SunDimIcon,
  SunIcon,
} from "lucide-react";

import {
  Dot,
  DisplayErrorAlert,
  PageTitle,
} from "@/components/common";
import { Preview, SCREENS, useLive } from "@/components/preview";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import {
  api,
  FONTS,
  fmtTime,
  IDLE_OPTIONS,
  patchSettings,
  type IdleMode,
  type NowPlaying,
} from "@/lib/api";
import { go } from "@/lib/nav";
import { ChoiceGrid, PetCard, StatsCard } from "@/components/fun";
import { useStore } from "@/lib/store";

/** "What is the Matrix showing, and how do I change it?" The panel itself is the biggest thing. */
export function HomePage() {
  const { state } = useStore();
  const live = useLive();
  const np = useNowPlaying();
  const screen = state?.display_error
    ? "Matrix aus – nur Vorschau"
    : (state?.screen && SCREENS[state.screen]) || "–";
  const subline =
    state?.screen === "now_playing" && np?.track_name
      ? `Zeigt ${np.track_name} von ${np.artist_name}`
      : screen;

  return (
    <>
      <PageTitle description={subline}>Jetzt</PageTitle>
      <div className="grid gap-6">
        <DisplayErrorAlert onCheck={() => go("settings/panel")} />
        <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,34rem)_minmax(0,1fr)] lg:gap-10">
          <div className="relative">
            <Preview />
            <span className="absolute top-5 left-5 inline-flex items-center gap-2 rounded-full bg-black/70 px-2.5 py-1 text-xs font-medium text-muted-foreground">
              <Dot
                tone={live.connected ? "ok" : "muted"}
                pulse={live.connected}
              />
              {live.connected ? "Live" : "Verbinde…"}
            </span>
          </div>
          <div className="grid gap-4">
            <div className="divide-y rounded-2xl bg-card">
              <MusicBlock np={np} />
              <ShowBlock />
              <BrightnessBlock />
            </div>
            <FunCards />
            <LookRow />
          </div>
        </div>
      </div>
    </>
  );
}

/** The pet (when it is shown) and today's music. */
function FunCards() {
  const { state } = useStore();
  if (!state) return null;
  const i = state.settings.idle;
  const { pet, stats } = state.fun;
  const petShown = i.mode === "pet" || (i.mode === "mix" && i.mix.includes("pet"));
  return (
    <>
      {pet && petShown && (
        <div className="rounded-2xl bg-card p-5">
          <PetCard pet={pet} name={i.pet_name} />
        </div>
      )}
      {stats && stats.week_minutes > 0 && (
        <div className="grid gap-3 rounded-2xl bg-card p-5">
          <h2 className="text-sm font-medium">Heute gehört</h2>
          <StatsCard stats={stats} />
        </div>
      )}
    </>
  );
}

function useNowPlaying() {
  const [np, setNp] = useState<NowPlaying | null>(null);
  const at = useRef(0);
  const [, setTick] = useState(0);
  useEffect(() => {
    let stop = false;
    const poll = async () => {
      try {
        const n = await api<NowPlaying>(
          "GET",
          "/api/now_playing",
          undefined,
          true,
        );
        if (stop) return;
        at.current = performance.now();
        setNp(n);
      } catch {
        /* the status chip says it */
      }
    };
    poll();
    const t = setInterval(poll, 3000);
    window.addEventListener("matrix:playback", poll);
    return () => {
      stop = true;
      clearInterval(t);
      window.removeEventListener("matrix:playback", poll);
    };
  }, []);
  useEffect(() => {
    if (!np?.is_playing) return;
    const t = setInterval(() => setTick((x) => x + 1), 500);
    return () => clearInterval(t);
  }, [np?.is_playing]);
  return (
    np && {
      ...np,
      progress_ms: Math.min(
        np.duration_ms,
        np.progress_ms + (np.is_playing ? performance.now() - at.current : 0),
      ),
    }
  );
}

function MusicBlock({ np }: { np: NowPlaying | null }) {
  const { state } = useStore();
  const sp = state?.spotify;
  const needsSetup =
    sp === "unconfigured" || sp === "unlinked" || sp === "relink";

  const cmd = async (c: string) => {
    try {
      await api("POST", "/api/playback", { cmd: c });
    } catch {
      return;
    }
    setTimeout(() => window.dispatchEvent(new Event("matrix:playback")), 400);
  };

  if (!np?.track_name) {
    return (
      <div className="flex flex-wrap items-center gap-4 p-5">
        <div className="hidden size-16 shrink-0 place-items-center rounded-xl bg-secondary text-muted-foreground sm:grid">
          <MusicIcon className="size-6" />
        </div>
        <div className="grid min-w-56 flex-1 gap-0.5">
          <p className="font-medium">
            {needsSetup ? "Spotify ist nicht verbunden" : "Gerade läuft nichts"}
          </p>
          <p className="text-sm text-muted-foreground">
            {needsSetup
              ? "Dann zeigt die Matrix das Cover von dem, was du hörst."
              : "Spiel etwas auf Spotify ab – die Matrix zeigt das Cover."}
          </p>
        </div>
        {needsSetup && (
          <Button
            className="max-sm:w-full"
            onClick={() => go("settings/spotify")}
          >
            Verbinden
          </Button>
        )}
      </div>
    );
  }

  const pct = np.duration_ms ? (100 * np.progress_ms) / np.duration_ms : 0;
  const accent =
    np.accent && state?.settings.display.progress_use_accent
      ? np.accent
      : undefined;
  return (
    <div className="grid gap-4 p-5">
      <div className="flex items-center gap-4">
        {np.album_art ? (
          <img
            src={np.album_art}
            alt=""
            className="size-16 shrink-0 rounded-xl object-cover"
          />
        ) : (
          <div className="size-16 shrink-0 rounded-xl bg-secondary" />
        )}
        <div className="grid min-w-0 flex-1 gap-0.5">
          <p className="truncate font-semibold">{np.track_name}</p>
          <p className="truncate text-sm text-muted-foreground">
            {np.artist_name}
          </p>
        </div>
        {np.spotify === "ok" && (
          <div className="flex shrink-0 items-center gap-1">
            <Button
              variant="ghost"
              size="icon"
              aria-label="Zurück"
              onClick={() => cmd("previous")}
            >
              <SkipBackIcon className="fill-current" />
            </Button>
            <Button
              size="icon-lg"
              className="rounded-full"
              aria-label={np.is_playing ? "Pause" : "Wiedergabe"}
              onClick={() => cmd(np.is_playing ? "pause" : "play")}
            >
              {np.is_playing ? (
                <PauseIcon className="fill-current" />
              ) : (
                <PlayIcon className="fill-current" />
              )}
            </Button>
            <Button
              variant="ghost"
              size="icon"
              aria-label="Weiter"
              onClick={() => cmd("next")}
            >
              <SkipForwardIcon className="fill-current" />
            </Button>
          </div>
        )}
      </div>
      <div className="flex items-center gap-3">
        <span className="figure w-10 text-xs text-muted-foreground">
          {fmtTime(np.progress_ms)}
        </span>
        <div className="h-1 flex-1 overflow-hidden rounded-full bg-secondary">
          <div
            className="h-full rounded-full bg-success transition-[width] duration-500 ease-linear"
            style={{ width: `${pct}%`, background: accent }}
          />
        </div>
        <span className="figure w-10 text-right text-xs text-muted-foreground">
          {fmtTime(np.duration_ms)}
        </span>
      </div>
    </div>
  );
}

const IDLE_HINT: Record<IdleMode, string> = {
  clock: "Läuft Musik, zeigt die Matrix das Cover – sonst die Uhr.",
  clock_info:
    "Läuft Musik, zeigt die Matrix das Cover – sonst Uhr, Wetter und Raumklima.",
  ambient:
    "Läuft Musik, zeigt die Matrix das Cover – sonst ruhige, bewegte Muster.",
  pet: "Läuft Musik, zeigt die Matrix das Cover – sonst lebt hier dein Haustier.",
  mix: "Läuft Musik, zeigt die Matrix das Cover – sonst wechseln sich deine Lieblingsbilder ab.",
  off: "Läuft Musik, zeigt die Matrix das Cover – sonst bleibt sie dunkel.",
};

/** One switch for the whole panel, and what it shows when no music plays. */
function ShowBlock() {
  const { state, refresh } = useStore();
  const [pending, setPending] = useState<boolean | null>(null);
  if (!state) return null;
  const on = pending ?? state.on;
  const idle = state.settings.idle.mode;
  const setOn = async (v: boolean) => {
    setPending(v);
    try {
      await api("POST", "/api/power", { on: v });
      await refresh();
    } catch {
      /* toast shown */
    }
    setPending(null);
  };
  return (
    <div className="grid gap-4 p-5">
      <div className="flex items-center justify-between gap-4">
        <div className="grid gap-0.5">
          <h2 className="text-sm font-medium" id="powerLabel">
            Matrix an
          </h2>
          <p className="text-sm text-muted-foreground">
            {on
              ? IDLE_HINT[idle]
              : "Die Matrix bleibt dunkel, auch wenn Musik läuft."}
          </p>
        </div>
        <Switch
          aria-labelledby="powerLabel"
          checked={on}
          onCheckedChange={setOn}
        />
      </div>
      {on && (
        <div className="grid gap-2">
          <h3 className="text-sm text-muted-foreground">Ohne Musik</h3>
          <ChoiceGrid
            label="Ohne Musik"
            value={idle}
            options={IDLE_OPTIONS}
            className="grid-cols-3 sm:grid-cols-3 lg:grid-cols-3"
            onChange={(v) =>
              patchSettings({ idle: { mode: v } })
                .then(refresh)
                .catch(() => {})
            }
          />
        </div>
      )}
    </div>
  );
}

function BrightnessBlock() {
  const { state, refresh } = useStore();
  const [bri, setBri] = useState<number | null>(null);
  const [locating, setLocating] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  if (!state) return null;
  const d = state.settings.display;
  const sys = state.settings.system;
  const auto = state.auto;
  const automatic = auto.on && auto.active;
  const shown = automatic ? auto.brightness : d.brightness;
  const value = bri ?? shown;
  const send = (v: number) =>
    patchSettings({ display: { brightness: v } }).catch(() => {});
  const setAuto = (v: boolean) =>
    patchSettings({ display: { auto_brightness: v } })
      .then(refresh)
      .catch(() => {});
  const resume = () =>
    api("POST", "/api/brightness/auto")
      .then(refresh)
      .catch(() => {});
  const forget = () =>
    api("POST", "/api/brightness/forget")
      .then(refresh)
      .catch(() => {});
  const locate = () => {
    if (!navigator.geolocation) return;
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (p) =>
        patchSettings({
          system: {
            latitude: Math.round(p.coords.latitude * 100) / 100,
            longitude: Math.round(p.coords.longitude * 100) / 100,
            place: "",
          },
        })
          .then(refresh)
          .catch(() => {})
          .finally(() => setLocating(false)),
      () => setLocating(false),
      { maximumAge: 86400000, timeout: 15000 },
    );
  };
  let hint: React.ReactNode = null;
  if (auto.on && !auto.active) {
    hint = (
      <>
        Von Hand eingestellt und gemerkt, noch{" "}
        {Math.max(1, Math.ceil(auto.paused_left / 60))} min.{" "}
        <button
          type="button"
          className="underline underline-offset-2"
          onClick={resume}
        >
          Wieder automatisch
        </button>
      </>
    );
  } else if (auto.on && auto.source === "ha") {
    hint = "Folgt Tageslicht und Raumlicht aus Home Assistant.";
  } else if (auto.on) {
    const placed = sys.latitude !== null && sys.longitude !== null;
    hint = (
      <>
        Folgt dem Sonnenstand
        {state.info.weather.condition ? " und dem Wetter" : ""}
        {placed ? (sys.place ? ` (${sys.place.split(",")[0]}).` : ".") : " (Standort: Mitte Deutschlands)."}{" "}
        {"geolocation" in navigator && (
          <button
            type="button"
            className="underline underline-offset-2"
            onClick={locate}
            disabled={locating}
          >
            {locating
              ? "Suche Standort…"
              : placed
                ? "Standort neu übernehmen"
                : "Standort übernehmen"}
          </button>
        )}
      </>
    );
  }
  if (auto.on && auto.active && auto.learned > 0) {
    hint = (
      <>
        {hint} Merkt sich, wie du es einstellst.{" "}
        <button type="button" className="underline underline-offset-2" onClick={forget}>
          Vergessen
        </button>
      </>
    );
  }
  return (
    <div className="grid gap-3 p-5">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-sm font-medium" id="briLabel">
          Helligkeit{" "}
          <span className="figure ml-1 inline-block w-[5ch] text-muted-foreground">{value} %</span>
        </h2>
        <label className="flex items-center gap-2 text-sm text-muted-foreground">
          Automatisch
          <Switch checked={d.auto_brightness} onCheckedChange={setAuto} />
        </label>
      </div>
      <div className="flex items-center gap-3">
        <SunDimIcon className="size-4 shrink-0 text-muted-foreground" />
        <Slider
          aria-labelledby="briLabel"
          min={1}
          max={100}
          value={[value]}
          onValueChange={([v]) => {
            setBri(v);
            clearTimeout(timer.current);
            timer.current = setTimeout(() => send(v), 80);
          }}
          onValueCommit={([v]) => {
            clearTimeout(timer.current);
            send(v)
              .then(refresh)
              .finally(() => setBri(null));
          }}
        />
        <SunIcon className="size-4 shrink-0 text-muted-foreground" />
      </div>
      {/* always there and two lines high: switching or a changing countdown moves nothing */}
      <p className="min-h-8 text-xs text-muted-foreground">
        {hint ??
          "Fest eingestellt. Mit „Automatisch“ folgt sie Tageslicht und Raumlicht."}
      </p>
    </div>
  );
}

/** The look in one line, and the way to change it. */
function LookRow() {
  const { state } = useStore();
  if (!state) return null;
  const { display: d, idle: i } = state.settings;
  const font = FONTS.find((f) => f.id === d.font)?.name ?? d.font;
  const quiet = state.ha
    ? "Nachts: Home Assistant"
    : i.quiet_start !== i.quiet_end
      ? `Nachtruhe ${i.quiet_start}–${i.quiet_end}`
      : "Keine Nachtruhe";
  return (
    <button
      type="button"
      onClick={() => go("display")}
      className="flex items-center gap-4 rounded-2xl bg-card p-5 text-left transition-colors hover:bg-secondary focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
    >
      <span
        className="size-4 shrink-0 rounded-full ring-1 ring-border"
        style={{ background: i.color }}
        aria-hidden
      />
      <span className="grid min-w-0 flex-1 gap-0.5">
        <span className="text-sm font-medium">Aussehen anpassen</span>
        <span className="truncate text-sm text-muted-foreground">
          Schrift {font} · {quiet}
        </span>
      </span>
      <ChevronRightIcon className="size-4 shrink-0 text-muted-foreground" />
    </button>
  );
}
