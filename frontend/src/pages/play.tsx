import { useCallback, useEffect, useRef, useState } from "react";
import {
  ChevronDownIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  ChevronUpIcon,
  RotateCwIcon,
  XIcon,
} from "lucide-react";

import { PageTitle } from "@/components/common";
import { Preview } from "@/components/preview";
import { Button } from "@/components/ui/button";
import type { GameName, GameStatus } from "@/lib/api";
import { cn } from "@/lib/utils";

const GAMES: { id: GameName; name: string; text: string }[] = [
  { id: "snake", name: "Snake", text: "Frucht fressen, wachsen, nicht in die Wand. Gold zählt dreifach." },
  { id: "tetris", name: "Tetris", text: "Reihen füllen. ▲ dreht, ▼ schneller, A lässt fallen." },
];

type Key = "up" | "down" | "left" | "right" | "a";

/** One websocket while the page is open: sends keys, receives score and game over. */
function useGame() {
  const ws = useRef<WebSocket | null>(null);
  const [status, setStatus] = useState<GameStatus | null>(null);
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    let closed = false;
    let retry: ReturnType<typeof setTimeout>;
    const connect = () => {
      const s = new WebSocket(
        `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/game`,
      );
      ws.current = s;
      s.onopen = () => setConnected(true);
      s.onmessage = (e) => setStatus(JSON.parse(e.data));
      s.onclose = (e) => {
        setConnected(false);
        if (e.code === 4401) location.href = "/login";
        else if (!closed) retry = setTimeout(connect, 1500);
      };
    };
    connect();
    return () => {
      closed = true;
      clearTimeout(retry);
      ws.current?.close();
    };
  }, []);

  const send = useCallback((msg: object) => {
    if (ws.current?.readyState === WebSocket.OPEN) ws.current.send(JSON.stringify(msg));
  }, []);
  return { status, connected, send };
}

/** A pad button: fires on touch (no 300 ms delay), repeats while held for moves. */
function PadButton({
  k,
  label,
  onKey,
  repeat = false,
  className,
  children,
}: {
  k: Key;
  label: string;
  onKey: (k: Key) => void;
  repeat?: boolean;
  className?: string;
  children: React.ReactNode;
}) {
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const stop = () => clearTimeout(timer.current);
  useEffect(() => stop, []);
  return (
    <button
      type="button"
      aria-label={label}
      className={cn(
        "flex touch-none items-center justify-center rounded-2xl bg-secondary text-foreground select-none active:bg-foreground active:text-background",
        className,
      )}
      onPointerDown={(e) => {
        e.preventDefault();
        (e.target as HTMLElement).setPointerCapture?.(e.pointerId);
        onKey(k);
        navigator.vibrate?.(8);
        if (repeat) {
          const again = (delay: number) => {
            timer.current = setTimeout(() => {
              onKey(k);
              again(70);
            }, delay);
          };
          again(170);
        }
      }}
      onPointerUp={stop}
      onPointerCancel={stop}
      onPointerLeave={stop}
      onContextMenu={(e) => e.preventDefault()}
    >
      {children}
    </button>
  );
}

export function PlayPage() {
  const { status, connected, send } = useGame();
  const playing = !!status?.game;
  const key = useCallback((k: Key) => send({ key: k }), [send]);

  useEffect(() => {
    if (!playing) return;
    const map: Record<string, Key> = {
      ArrowUp: "up",
      ArrowDown: "down",
      ArrowLeft: "left",
      ArrowRight: "right",
      " ": "a",
      Enter: "a",
      w: "up",
      a: "left",
      s: "down",
      d: "right",
    };
    const on = (e: KeyboardEvent) => {
      const k = map[e.key];
      if (k) {
        e.preventDefault();
        key(k);
      }
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [playing, key]);

  if (!playing) {
    return (
      <>
        <PageTitle description="Auf der Matrix spielen, mit dem Handy als Controller.">
          Spielen
        </PageTitle>
        <div className="grid gap-3 sm:grid-cols-2">
          {GAMES.map((g) => (
            <button
              key={g.id}
              type="button"
              disabled={!connected}
              onClick={() => send({ start: g.id })}
              className="grid gap-2 rounded-xl p-5 text-left ring-1 ring-border transition-shadow hover:ring-input disabled:opacity-50"
            >
              <span className="flex items-baseline justify-between gap-4">
                <span className="text-lg font-semibold">{g.name}</span>
                <span className="figure text-sm text-muted-foreground tabular-nums">
                  Rekord {status?.high[g.id] ?? 0}
                </span>
              </span>
              <span className="text-sm text-muted-foreground">{g.text}</span>
            </button>
          ))}
        </div>
        <p className="mt-6 text-sm text-muted-foreground">
          Solange du spielst, zeigt die Matrix das Spiel – auch über die Musik. Nach 90 Sekunden ohne Taste ist es
          vorbei.
        </p>
      </>
    );
  }

  const name = GAMES.find((g) => g.id === status.game)?.name;
  return (
    <div className="mx-auto grid min-h-[calc(100svh-12rem)] max-w-md content-between gap-5 sm:min-h-0 sm:content-start">
      <div className="flex items-center justify-between gap-4">
        <div className="grid">
          <span className="text-sm text-muted-foreground">{name}</span>
          <span className="figure text-3xl font-semibold tabular-nums">{status.score}</span>
        </div>
        <div className="grid justify-items-end text-sm text-muted-foreground">
          <span className="figure tabular-nums">Rekord {Math.max(status.high[status.game!], status.score)}</span>
          <span className="h-5">
            {status.level !== null && `Level ${status.level} · ${status.lines} Reihen`}
          </span>
        </div>
      </div>
      <Preview className="mx-auto hidden w-full max-w-64 sm:block" />
      <div className="h-6 text-center text-sm font-medium" aria-live="polite">
        {status.over && (status.new_high ? "Neuer Rekord! A spielt nochmal" : "Game over – A spielt nochmal")}
      </div>
      <div className="grid grid-cols-[1fr_auto] items-center gap-6">
        <div className="grid aspect-square w-full max-w-60 grid-cols-3 grid-rows-3 gap-2">
          <PadButton k="up" label="Hoch" onKey={key} className="col-start-2" repeat={status.game === "snake"}>
            {status.game === "tetris" ? <RotateCwIcon className="size-7" /> : <ChevronUpIcon className="size-8" />}
          </PadButton>
          <PadButton k="left" label="Links" onKey={key} repeat className="col-start-1 row-start-2">
            <ChevronLeftIcon className="size-8" />
          </PadButton>
          <PadButton k="right" label="Rechts" onKey={key} repeat className="col-start-3 row-start-2">
            <ChevronRightIcon className="size-8" />
          </PadButton>
          <PadButton k="down" label="Runter" onKey={key} repeat className="col-start-2 row-start-3">
            <ChevronDownIcon className="size-8" />
          </PadButton>
        </div>
        <PadButton k="a" label="A" onKey={key} className="size-24 rounded-full text-2xl font-semibold">
          A
        </PadButton>
      </div>
      <Button variant="ghost" className="justify-self-center" onClick={() => send({ quit: true })}>
        <XIcon /> Beenden
      </Button>
    </div>
  );
}
