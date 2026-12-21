import { toast } from "sonner";

/** The panel's pixel fonts (matrixd/fonts.py FAMILIES). */
export const FONTS = [
  { id: "modern", name: "Modern" },
  { id: "terminal", name: "Terminal" },
  { id: "terminal_bold", name: "Terminal fett" },
  { id: "classic", name: "Klassisch" },
] as const;
export type FontFamily = (typeof FONTS)[number]["id"];

export type MatrixSettings = {
  rows: number;
  cols: number;
  chain_length: number;
  parallel: number;
  hardware_mapping: string;
  parallel_reversed: boolean;
  gpio_slowdown: number;
  pwm_bits: number;
  pwm_lsb_nanoseconds: number;
  pwm_dither_bits: number;
  limit_refresh_rate_hz: number;
  show_refresh_rate: boolean;
  auto_tune: boolean;
};

export type Settings = {
  display: {
    brightness: number;
    auto_brightness: boolean;
    auto_min: number;
    auto_max: number;
    show_progress: boolean;
    progress_color: string;
    progress_use_accent: boolean;
    font: FontFamily;
    lyrics: boolean;
    lyrics_offset: number;
    up_next: boolean;
    bed_light: boolean;
    panel_gains: number[][];
  };
  idle: {
    mode: IdleMode;
    color: string;
    clock: ClockStyle;
    ambient: AmbientStyle;
    pet_name: string;
    mix: MixItem[];
    mix_minutes: number;
    countdowns: Countdown[];
    countdown_info: boolean;
    rain: boolean;
    quiet_start: string;
    quiet_end: string;
  };
  matrix: MatrixSettings;
  system: {
    name: string;
    onboarded: boolean;
    auto_update: boolean;
    update_hour: number;
    branch: string;
    latitude: number | null;
    longitude: number | null;
    place: string;
  };
};

/** Automatic brightness right now: the value it shows, from what, and how long a manual value holds. */
export type AutoState =
  | { on: false }
  | {
      on: true;
      active: boolean;
      brightness: number;
      source: "ha" | "sun" | null;
      paused_left: number;
      learned: number;
    };

export type IdleMode = "off" | "clock" | "clock_info" | "ambient" | "pet" | "mix";
export type ClockStyle = "digits" | "words" | "analog" | "binary" | "scene";
export type AmbientStyle =
  | "lava"
  | "stars"
  | "life"
  | "fire"
  | "aurora"
  | "plasma"
  | "fireworks"
  | "aquarium"
  | "code"
  | "shuffle";
export type MixItem =
  | "info"
  | "digits"
  | "words"
  | "analog"
  | "binary"
  | "scene"
  | "ambient"
  | "pet"
  | "stats"
  | "countdown";
export type CountdownIcon =
  "star" | "gift" | "plane" | "cake" | "heart" | "tree" | "party";
export type Countdown = {
  name: string;
  date: string;
  icon: CountdownIcon;
  yearly: boolean;
};

export const CLOCK_OPTIONS = [
  ["digits", "Ziffern"],
  ["words", "Wörter"],
  ["analog", "Analog"],
  ["binary", "Binär"],
  ["scene", "Landschaft"],
] as const;

export const AMBIENT_OPTIONS = [
  ["lava", "Lava"],
  ["aurora", "Polarlicht"],
  ["fire", "Feuer"],
  ["aquarium", "Aquarium"],
  ["stars", "Sterne"],
  ["fireworks", "Feuerwerk"],
  ["plasma", "Plasma"],
  ["code", "Code"],
  ["life", "Leben"],
] as const;

export const MIX_OPTIONS = [
  ["info", "Uhr + Info"],
  ["scene", "Landschaft"],
  ["words", "Wörter"],
  ["analog", "Analog"],
  ["digits", "Ziffern"],
  ["binary", "Binär"],
  ["ambient", "Ambient"],
  ["pet", "Haustier"],
  ["stats", "Musik heute"],
  ["countdown", "Countdown"],
] as const;

export const COUNTDOWN_ICONS: readonly (readonly [CountdownIcon, string])[] = [
  ["star", "⭐"],
  ["plane", "✈️"],
  ["gift", "🎁"],
  ["cake", "🎂"],
  ["heart", "❤️"],
  ["tree", "🎄"],
  ["party", "🎉"],
];

/** An animated preview of a look, rendered by the panel. */
export const lookUrl = (kind: "clock" | "ambient" | "idle", id: string, color: string, font: string) =>
  `/api/looks/${kind}/${id}.gif?c=${color.slice(1)}&f=${font}`;

export type PetState = {
  hunger: number;
  hungry: boolean;
  fed: number;
  age_days: number;
  meals: number;
  pets: number;
  mood?: string;
};

export type StatsState = {
  minutes: number;
  plays: number;
  top_artist: string | null;
  top_track: { track: string; artist: string; plays: number } | null;
  week: { date: string; minutes: number }[];
  week_minutes: number;
  week_artists: string[];
};

export type GameName = "snake" | "tetris";
export type GameStatus = {
  game: GameName | null;
  score: number;
  over: boolean;
  level: number | null;
  lines: number | null;
  high: Record<GameName, number>;
  new_high: boolean;
};

export type FunState = {
  pet: PetState | null;
  stats: StatsState | null;
  countdowns: { name: string; icon: CountdownIcon; days: number; date: string }[];
  game: GameStatus | null;
};

/** Weather and room climate from Home Assistant; a part is empty when it is missing or old. */
export type Info = {
  weather: {
    temp?: number;
    condition?: string;
    high?: number;
    low?: number;
    night?: boolean;
  };
  room: { temp?: number; humidity?: number; co2?: number };
};

/** What the Matrix shows when no music plays. */
export const IDLE_OPTIONS = [
  ["clock", "Uhr"],
  ["clock_info", "Uhr + Info"],
  ["ambient", "Ambient"],
  ["pet", "Haustier"],
  ["mix", "Abwechselnd"],
  ["off", "Dunkel"],
] as const;

export type SpotifyStatus =
  "ok" | "unlinked" | "relink" | "error" | "unconfigured";

export type AppState = {
  version: string;
  commit: string;
  updating: boolean;
  display_error: string | null;
  screen: string | null;
  on: boolean;
  ha: boolean;
  info: Info;
  auto: AutoState;
  /** rain warning: is the place known, and the forecast in words (null = none yet) */
  rain: { place: boolean; text: string | null };
  spotify: SpotifyStatus;
  settings: Settings;
  size: [number, number];
  pi_model: string | null;
  hello_left: number;
  test_left: number;
  calibrate_left: number;
  tuning: Partial<Record<keyof MatrixSettings, number>>;
  refresh: { lowest_hz?: number; median_hz?: number; error?: string };
  fun: FunState;
};

export type NowPlaying = {
  is_playing: boolean;
  track_name: string | null;
  artist_name: string | null;
  album_name?: string | null;
  album_art: string | null;
  accent?: string | null;
  progress_ms: number;
  duration_ms: number;
  spotify: SpotifyStatus;
};

export type SetupInfo = {
  web_host: string;
  redirect_uri: string;
  credentials: {
    spotify_client_id: string;
    spotify_client_secret: boolean;
    spotify_redirect_uri: string;
    mqtt_enabled: boolean;
    mqtt_host: string;
    mqtt_port: number;
    mqtt_user: string;
    mqtt_password: boolean;
  } | null;
  spotify: SpotifyStatus;
  mqtt: string;
  mqtt_node: string | null;
  shared_app: boolean;
  own_app: boolean;
  ca_fingerprint: string | null;
};

export type UpdateInfo = {
  managed: boolean;
  current?: string | null;
  available?: {
    sha: string;
    behind: number;
    changes: string[];
    checked_at: number;
  } | null;
  check_error?: string | null;
  last?: {
    state: string;
    message?: string;
    at: number;
    from?: string;
    to?: string;
  } | null;
  pending?: boolean;
  branch?: string;
};

export class ApiError extends Error {}

/** Calls the panel's API. Errors are shown as a toast unless `silent`; 401 goes to the login page. */
export async function api<T = unknown>(
  method: string,
  path: string,
  body?: unknown,
  silent = false,
): Promise<T> {
  let r: Response;
  try {
    r = await fetch(path, {
      method,
      credentials: "same-origin",
      cache: "no-store",
      headers:
        body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("offline");
  }
  if (r.status === 401) {
    location.href = "/login";
    throw new ApiError("401");
  }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const d = (data as { detail?: unknown }).detail;
    const msg =
      typeof d === "string"
        ? d
        : Array.isArray(d)
          ? "Ungültige Eingabe"
          : `Fehler ${r.status}`;
    if (!silent) toast.error(msg);
    throw new ApiError(msg);
  }
  return data as T;
}

export type DeepPartial<T> = {
  [K in keyof T]?: T[K] extends object ? DeepPartial<T[K]> : T[K];
};

export const patchSettings = (p: DeepPartial<Settings>) =>
  api<Settings>("PATCH", "/api/settings", p);

export const fmtTime = (ms: number) => {
  const t = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")}`;
};

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** After a restart, reboot or update: wait until the panel answers again, then reload the page. */
export async function waitForRestart(maxSeconds = 60): Promise<boolean> {
  await sleep(3000);
  for (let i = 0; i < maxSeconds; i++) {
    try {
      const h = await fetch("/health", { cache: "no-store" });
      if (h.ok) {
        const st = await fetch("/api/state", { cache: "no-store" })
          .then((r) => r.json())
          .catch(() => null);
        if (!st || !st.updating) {
          location.reload();
          return true;
        }
      }
    } catch {
      /* still down */
    }
    await sleep(1000);
  }
  return false;
}

export type PanelPreset = {
  id: string;
  label: string;
  detail: string;
  values: Partial<MatrixSettings>;
};

export const PRESETS: PanelPreset[] = [
  {
    id: "single64",
    label: "1 Panel 64 × 64",
    detail: "Ein Panel auf einem Adafruit-HAT",
    values: {
      rows: 64,
      cols: 64,
      chain_length: 1,
      parallel: 1,
      hardware_mapping: "adafruit-hat-pwm",
      parallel_reversed: false,
    },
  },
  {
    id: "quad128",
    label: "4 Panels 128 × 128",
    detail: "Zwei Ketten mit je zwei Panels",
    values: {
      rows: 64,
      cols: 64,
      chain_length: 2,
      parallel: 2,
      hardware_mapping: "regular",
      parallel_reversed: true,
    },
  },
];

export function presetOf(m: MatrixSettings): string {
  for (const p of PRESETS) {
    if (
      Object.entries(p.values).every(
        ([k, v]) => m[k as keyof MatrixSettings] === v,
      )
    )
      return p.id;
  }
  return "custom";
}
