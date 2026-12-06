import { useState } from "react";
import { AppleIcon, HeartIcon, PlusIcon, Trash2Icon } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import {
  api,
  COUNTDOWN_ICONS,
  patchSettings,
  type Countdown,
  type PetState,
  type Settings,
  type StatsState,
} from "@/lib/api";
import { useStore } from "@/lib/store";
import { cn } from "@/lib/utils";

/** Tiles to choose from, each with an optional moving preview; one choice or several. */
export function ChoiceGrid<T extends string>({
  label,
  options,
  value,
  onChange,
  image,
  className,
}: {
  label: string;
  options: readonly (readonly [T, string])[];
  value: T | T[];
  onChange: (v: T) => void;
  image?: (id: T) => string | null;
  className?: string;
}) {
  const multi = Array.isArray(value);
  const on = (id: T) => (multi ? value.includes(id) : value === id);
  return (
    <div
      role={multi ? "group" : "radiogroup"}
      aria-label={label}
      className={cn("grid grid-cols-3 gap-2 sm:grid-cols-4 lg:grid-cols-5", className)}
    >
      {options.map(([id, text]) => {
        const src = image?.(id);
        return (
          <button
            key={id}
            type="button"
            role={multi ? "checkbox" : "radio"}
            aria-checked={on(id)}
            onClick={() => onChange(id)}
            className={cn(
              "flex flex-col items-stretch gap-1.5 rounded-xl p-1.5 text-sm ring-1 ring-border transition-shadow hover:ring-input focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
              on(id) && "ring-2 ring-foreground hover:ring-foreground",
            )}
          >
            {image && (
              <span className="block aspect-square w-full overflow-hidden rounded-lg bg-black">
                {src && (
                  <img
                    src={src}
                    alt=""
                    loading="lazy"
                    className="size-full [image-rendering:pixelated]"
                  />
                )}
              </span>
            )}
            <span
              className={cn(
                "truncate px-1 pb-0.5 text-center",
                image ? "" : "py-1.5",
                on(id) ? "font-medium" : "text-muted-foreground",
              )}
            >
              {text}
            </span>
          </button>
        );
      })}
    </div>
  );
}

const MOODS: Record<string, string> = {
  happy: "ist gut gelaunt",
  sleep: "schläft",
  dance: "tanzt noch zur Musik",
  rain: "hat den Schirm aufgespannt",
  hungry: "hat Hunger",
  cold: "friert ein bisschen",
  hot: "schwitzt",
  eat: "isst gerade",
  love: "freut sich",
};

/** The pet: how it is, how full, and buttons to feed and pet it. */
export function PetCard({ pet, name }: { pet: PetState; name: string }) {
  const { refresh } = useStore();
  const act = (a: "feed" | "pet") =>
    api("POST", `/api/pet/${a}`)
      .then(refresh)
      .catch(() => {});
  const full = Math.round((1 - pet.hunger) * 100);
  return (
    <div className="grid gap-4">
      <div className="grid gap-1">
        <p className="text-sm">
          <span className="font-medium">{name}</span>{" "}
          {MOODS[pet.mood ?? "happy"] ?? MOODS.happy}
        </p>
        <p className="text-sm text-muted-foreground">
          {pet.age_days === 0
            ? "Seit heute da"
            : `${pet.age_days} ${pet.age_days === 1 ? "Tag" : "Tage"} alt`}{" "}
          · {pet.meals} Mahlzeiten · {pet.pets}× gestreichelt
        </p>
      </div>
      <div className="grid gap-1.5">
        <div className="flex justify-between text-xs text-muted-foreground">
          <span>Satt</span>
          <span className="figure tabular-nums">{full} %</span>
        </div>
        <div className="h-1.5 overflow-hidden rounded-full bg-secondary">
          <div
            className={cn(
              "h-full rounded-full transition-[width]",
              pet.hungry ? "bg-warning" : "bg-foreground",
            )}
            style={{ width: `${full}%` }}
          />
        </div>
      </div>
      <div className="flex gap-2">
        <Button variant="outline" onClick={() => act("feed")}>
          <AppleIcon /> Füttern
        </Button>
        <Button variant="outline" onClick={() => act("pet")}>
          <HeartIcon /> Streicheln
        </Button>
      </div>
    </div>
  );
}

export const duration = (m: number) =>
  m < 60 ? `${m} min` : `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")} h`;

const WD = ["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"];

/** Today's listening and the week as bars. */
export function StatsCard({ stats }: { stats: StatsState }) {
  const most = Math.max(1, ...stats.week.map((d) => d.minutes));
  return (
    <div className="grid gap-4">
      <div className="grid gap-0.5">
        <p className="figure text-2xl font-semibold tracking-tight">
          {stats.minutes ? duration(stats.minutes) : "Noch nichts"}
        </p>
        <p className="text-sm text-muted-foreground">
          {stats.plays} {stats.plays === 1 ? "Song" : "Songs"} heute · {duration(stats.week_minutes)} in 7 Tagen
        </p>
      </div>
      {(stats.top_artist || stats.top_track) && (
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-sm">
          {stats.top_artist && (
            <>
              <dt className="text-muted-foreground">Am meisten</dt>
              <dd className="truncate">{stats.top_artist}</dd>
            </>
          )}
          {stats.top_track && (
            <>
              <dt className="text-muted-foreground">Lieblingssong</dt>
              <dd className="truncate">
                {stats.top_track.track}
                {stats.top_track.plays > 1 && (
                  <span className="text-muted-foreground"> · {stats.top_track.plays}×</span>
                )}
              </dd>
            </>
          )}
        </dl>
      )}
      <div className="grid grid-cols-7 items-end gap-2" aria-label="Minuten Musik der letzten 7 Tage">
        {stats.week.map((d, i) => (
          <div key={d.date} className="grid gap-1.5" title={`${d.minutes} min`}>
            <div className="flex h-16 items-end">
              <div
                className={cn(
                  "w-full rounded-sm",
                  i === stats.week.length - 1 ? "bg-foreground" : "bg-muted-foreground/40",
                )}
                style={{ height: `${Math.max(4, (d.minutes / most) * 100)}%` }}
              />
            </div>
            <span className="text-center text-xs text-muted-foreground">
              {WD[new Date(d.date + "T12:00").getDay()]}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

const today = () => new Date().toISOString().slice(0, 10);

/** Dates to count down to: name, date, icon, every year or once. */
export function CountdownEditor({ settings }: { settings: Settings }) {
  const { refresh } = useStore();
  const items = settings.idle.countdowns;
  const [draft, setDraft] = useState<Countdown | null>(null);
  const save = (list: Countdown[]) =>
    patchSettings({ idle: { countdowns: list } as never })
      .then(refresh)
      .catch(() => {});
  const change = (i: number, p: Partial<Countdown>) =>
    save(items.map((c, j) => (j === i ? { ...c, ...p } : c)));

  return (
    <div className="grid gap-3">
      {items.map((c, i) => (
        <CountdownRow
          key={`${i}-${c.date}-${c.name}`}
          value={c}
          onChange={(p) => change(i, p)}
          onDelete={() => save(items.filter((_, j) => j !== i))}
        />
      ))}
      {draft ? (
        <CountdownRow
          value={draft}
          onChange={(p) => setDraft({ ...draft, ...p })}
          onDelete={() => setDraft(null)}
          onAdd={() => {
            save([...items, draft]);
            setDraft(null);
          }}
        />
      ) : (
        items.length < 8 && (
          <div>
            <Button
              variant="outline"
              onClick={() => setDraft({ name: "", date: today(), icon: "star", yearly: false })}
            >
              <PlusIcon /> Countdown
            </Button>
          </div>
        )
      )}
    </div>
  );
}

function CountdownRow({
  value,
  onChange,
  onDelete,
  onAdd,
}: {
  value: Countdown;
  onChange: (p: Partial<Countdown>) => void;
  onDelete: () => void;
  onAdd?: () => void;
}) {
  return (
    <div className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-2 rounded-xl p-2 ring-1 ring-border sm:grid-cols-[auto_minmax(0,1fr)_10rem_auto_auto]">
      <select
        aria-label="Bild"
        className="h-9 rounded-md bg-secondary px-2 text-base"
        value={value.icon}
        onChange={(e) => onChange({ icon: e.target.value as Countdown["icon"] })}
      >
        {COUNTDOWN_ICONS.map(([id, emoji]) => (
          <option key={id} value={id}>
            {emoji}
          </option>
        ))}
      </select>
      <Input
        aria-label="Name"
        placeholder="Urlaub, Geburtstag…"
        maxLength={24}
        defaultValue={value.name}
        autoFocus={!!onAdd}
        onBlur={(e) => e.target.value !== value.name && onChange({ name: e.target.value })}
        onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
      />
      <Button variant="ghost" size="icon" aria-label="Entfernen" onClick={onDelete} className="sm:order-last">
        <Trash2Icon />
      </Button>
      <Input
        aria-label="Datum"
        type="date"
        className="figure col-span-2 sm:col-span-1"
        defaultValue={value.date}
        onChange={(e) => e.target.value && e.target.value !== value.date && onChange({ date: e.target.value })}
      />
      <label className="flex items-center gap-2 text-sm text-muted-foreground">
        <Switch checked={value.yearly} onCheckedChange={(v) => onChange({ yearly: v })} />
        jährlich
      </label>
      {onAdd && (
        <Button className="col-span-3 sm:col-span-5" onClick={onAdd}>
          Hinzufügen
        </Button>
      )}
    </div>
  );
}
