import { useEffect, useRef, useSyncExternalStore } from "react";

import { Dot } from "@/components/common";
import { useStore } from "@/lib/store";
import { cn } from "@/lib/utils";

export const SCREENS: Record<string, string> = {
  now_playing: "Zeigt Musik",
  clock: "Zeigt die Uhr",
  clock_info: "Zeigt Uhr, Wetter und Raumklima",
  ambient: "Zeigt bewegte Muster",
  pet: "Zeigt das Haustier",
  mix: "Wechselt ab",
  game: "Spiel läuft",
  off: "Dunkel",
  setup: "Zeigt den Einrichtungs-Code",
  updating: "Update läuft",
  hello: "Zeigt den Startbildschirm",
  test: "Zeigt das Testbild",
  calibrate: "Zeigt die Graufläche zum Angleichen",
};

/* One websocket for the whole page; every <Preview> draws the latest frame. */

type Live = {
  connected: boolean;
  width: number;
  height: number;
  frame: Uint8Array | null;
  seq: number;
};

let live: Live = {
  connected: false,
  width: 64,
  height: 64,
  frame: null,
  seq: 0,
};
const listeners = new Set<() => void>();
let started = false;

function emit(next: Partial<Live>) {
  live = { ...live, ...next };
  listeners.forEach((l) => l());
}

function connect() {
  const ws = new WebSocket(
    `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/preview`,
  );
  ws.binaryType = "arraybuffer";
  ws.onopen = () => emit({ connected: true });
  ws.onmessage = (e) => {
    if (typeof e.data === "string") {
      const m = JSON.parse(e.data);
      emit({ width: m.width, height: m.height });
    } else {
      emit({ frame: new Uint8Array(e.data), seq: live.seq + 1 });
    }
  };
  ws.onclose = (e) => {
    emit({ connected: false });
    if (e.code === 4401) {
      location.href = "/login";
      return;
    }
    setTimeout(connect, 2000);
  };
}

function subscribe(l: () => void) {
  if (!started) {
    started = true;
    connect();
  }
  listeners.add(l);
  return () => listeners.delete(l);
}

export function useLive(): Live {
  return useSyncExternalStore(subscribe, () => live);
}

const SIZE = 768;

export function Preview({ className }: { className?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const { frame, width: W, height: H, seq } = useLive();

  useEffect(() => {
    const c = ref.current;
    if (!c) return;
    const g = c.getContext("2d")!;
    g.fillStyle = "#000";
    g.fillRect(0, 0, SIZE, SIZE);
    const s = SIZE / Math.max(W, H);
    const r = s * 0.42;
    const ox = (SIZE - W * s) / 2;
    const oy = (SIZE - H * s) / 2;
    for (let y = 0; y < H; y++) {
      for (let x = 0; x < W; x++) {
        const i = (y * W + x) * 3;
        const R = frame?.[i] ?? 0;
        const G = frame?.[i + 1] ?? 0;
        const B = frame?.[i + 2] ?? 0;
        g.fillStyle = R | G | B ? `rgb(${R},${G},${B})` : "#0b0b0b";
        g.beginPath();
        g.arc(ox + x * s + s / 2, oy + y * s + s / 2, r, 0, 6.2832);
        g.fill();
      }
    }
  }, [seq, W, H, frame]);

  return (
    <div
      className={cn(
        "overflow-hidden rounded-xl bg-black p-3 ring-1 ring-border",
        className,
      )}
    >
      <canvas
        ref={ref}
        width={SIZE}
        height={SIZE}
        aria-label="Live-Vorschau der Matrix"
        className="block aspect-square w-full"
      />
    </div>
  );
}

/** The live preview with what the panel shows right now underneath: the same everywhere. */
export function LivePreview({ className }: { className?: string }) {
  const { state } = useStore();
  const live = useLive();
  return (
    <div className={cn("grid gap-3", className)}>
      <Preview />
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Dot tone={live.connected ? "ok" : "muted"} pulse={live.connected} />
        <span>{live.connected ? "Live" : "Verbinde…"}</span>
        <span aria-hidden>·</span>
        <span className="truncate">
          {state?.display_error
            ? "Nur Vorschau – die Matrix selbst ist aus"
            : (state?.screen && SCREENS[state.screen]) || state?.screen || "–"}
        </span>
      </div>
    </div>
  );
}
