import { useState } from "react";
import { MinusIcon, PlusIcon } from "lucide-react";

import {
  ColorSwatch,
  PageTitle,
  Row,
  Section,
  Segmented,
} from "@/components/common";
import { ChoiceGrid, CountdownEditor, PetCard } from "@/components/fun";
import { LivePreview } from "@/components/preview";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Switch } from "@/components/ui/switch";
import {
  AMBIENT_OPTIONS,
  CLOCK_OPTIONS,
  FONTS,
  IDLE_OPTIONS,
  lookUrl,
  MIX_OPTIONS,
  patchSettings,
  type DeepPartial,
  type FontFamily,
  type Info,
  type Settings,
} from "@/lib/api";
import { useStore } from "@/lib/store";
import { cn } from "@/lib/utils";

/** Weather and room climate as one line each, or what is missing. */
function InfoStatus({ info, ha }: { info: Info; ha: boolean }) {
  const w = info.weather;
  const r = info.room;
  const num = (v: number, d = 0) =>
    v.toLocaleString("de-DE", {
      maximumFractionDigits: d,
      minimumFractionDigits: d,
    });
  const weather =
    w.temp !== undefined
      ? `${num(w.temp)}°${w.high !== undefined && w.low !== undefined ? ` · ${num(w.high)}/${num(w.low)}°` : ""}`
      : null;
  const room =
    r.temp !== undefined || r.co2 !== undefined
      ? [
          r.temp !== undefined && `${num(r.temp, 1)}°`,
          r.humidity !== undefined && `${num(r.humidity)} %`,
          r.co2 !== undefined && `CO₂ ${num(r.co2)} ppm`,
        ]
          .filter(Boolean)
          .join(" · ")
      : null;
  const missing = ha
    ? "Keine Daten von Home Assistant"
    : "Kommt von Home Assistant (nicht verbunden)";
  return (
    <div className="grid gap-1 text-sm">
      <p>
        <span className="text-muted-foreground">Wetter: </span>
        {weather ?? <span className="text-muted-foreground">{missing}</span>}
      </p>
      <p>
        <span className="text-muted-foreground">Raum: </span>
        {room ?? <span className="text-muted-foreground">{missing}</span>}
      </p>
    </div>
  );
}

/** Lyrics timing: earlier for speakers with a delay (Bluetooth), in 0.1 s steps. */
function LyricsOffset({
  value,
  onChange,
}: {
  value: number;
  onChange: (v: number) => void;
}) {
  const [local, setLocal] = useState<number | null>(null);
  const v = local ?? value;
  const step = (d: number) => {
    const next = Math.max(-3000, Math.min(3000, v + d));
    setLocal(next);
    onChange(next);
  };
  const text =
    v === 0
      ? "genau"
      : `${(Math.abs(v) / 1000).toLocaleString("de-DE", { minimumFractionDigits: 1 })} s ${v > 0 ? "früher" : "später"}`;
  return (
    <Row
      label="Songtext-Timing"
      hint="Mit Bluetooth-Boxen kommt der Ton später: dann den Text später stellen."
    >
      <div className="flex items-center gap-1">
        {/* a timeline: earlier on the left, later on the right */}
        <Button
          variant="outline"
          size="sm"
          aria-label="Text 0,1 s früher"
          onClick={() => step(100)}
        >
          <MinusIcon /> früher
        </Button>
        {/* fixed width: the buttons do not move when the text changes */}
        <span className="figure w-24 text-center text-sm tabular-nums">
          {text}
        </span>
        <Button
          variant="outline"
          size="sm"
          aria-label="Text 0,1 s später"
          onClick={() => step(-100)}
        >
          später <PlusIcon />
        </Button>
      </div>
    </Row>
  );
}

function PetName({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <Row label="Name">
      <Input
        aria-label="Name des Haustiers"
        className="w-40"
        maxLength={12}
        defaultValue={value}
        key={value}
        onBlur={(e) => e.target.value.trim() && e.target.value !== value && onChange(e.target.value.trim())}
        onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
      />
    </Row>
  );
}

/** How the Matrix looks. Every control saves itself; the preview beside it shows the result. */
export function DisplayPage() {
  const { state, refresh } = useStore();
  const [lastQuiet, setLastQuiet] = useState({ start: "22:00", end: "07:00" });
  if (!state) return null;
  const { display: d, idle: i } = state.settings;
  const save = (p: DeepPartial<Settings>) =>
    patchSettings(p)
      .then(refresh)
      .catch(() => {});
  const quietOn = i.quiet_start !== i.quiet_end;
  const look = (kind: "clock" | "ambient" | "idle", id: string) =>
    lookUrl(kind, id, i.color, d.font);

  return (
    <>
      <PageTitle description="Wie die Matrix aussieht. Änderungen gelten sofort.">
        Anzeige
      </PageTitle>
      <div className="grid items-start gap-10 xl:grid-cols-[minmax(0,1fr)_18rem]">
        <div>
          <Section
            title="Musik"
            description="Das Cover füllt die Matrix, darunter läuft der Fortschritt des Songs."
          >
            <Row label="Fortschrittsbalken" htmlFor="showProg">
              <Switch
                id="showProg"
                checked={d.show_progress}
                onCheckedChange={(v) => save({ display: { show_progress: v } })}
              />
            </Row>
            {d.show_progress && (
              <Row
                label="Farbe des Balkens"
                hint={d.progress_use_accent ? "Passend zum Cover" : undefined}
              >
                <div className="flex items-center gap-3">
                  <Segmented
                    label="Farbe des Balkens"
                    value={d.progress_use_accent ? "cover" : "own"}
                    options={[
                      ["cover", "Cover"],
                      ["own", "Eigene"],
                    ]}
                    onChange={(v) =>
                      save({ display: { progress_use_accent: v === "cover" } })
                    }
                  />
                  {!d.progress_use_accent && (
                    <ColorSwatch
                      value={d.progress_color}
                      label="Farbe des Balkens"
                      onChange={(v) => save({ display: { progress_color: v } })}
                    />
                  )}
                </div>
              </Row>
            )}
            <Row
              label="Songtext"
              htmlFor="lyrics"
              hint="Die Zeile, die gerade gesungen wird, unten im Bild. Texte von lrclib.net."
            >
              <Switch
                id="lyrics"
                checked={d.lyrics}
                onCheckedChange={(v) => save({ display: { lyrics: v } })}
              />
            </Row>
            {d.lyrics && (
              <LyricsOffset
                value={d.lyrics_offset}
                onChange={(v) => save({ display: { lyrics_offset: v } })}
              />
            )}
            <Row
              label="Als Nächstes"
              htmlFor="upNext"
              hint="In den letzten 10 Sekunden eines Songs: der nächste aus der Warteschlange."
            >
              <Switch
                id="upNext"
                checked={d.up_next}
                onCheckedChange={(v) => save({ display: { up_next: v } })}
              />
            </Row>
            <Row
              label="Bettlicht passt zur Musik"
              htmlFor="bedLight"
              hint={
                state.ha
                  ? "Home Assistant färbt das Bettlicht in der Farbe des Covers, solange Musik läuft."
                  : "Braucht Home Assistant: es färbt das Bettlicht in der Farbe des Covers."
              }
            >
              <Switch
                id="bedLight"
                checked={d.bed_light}
                onCheckedChange={(v) => save({ display: { bed_light: v } })}
              />
            </Row>
          </Section>

          <Section
            title="Ohne Musik"
            description="Was die Matrix zeigt, wenn keine Musik läuft. Die Bilder zeigen, wie es auf den LEDs aussieht."
          >
            <ChoiceGrid
              label="Ohne Musik"
              value={i.mode}
              options={IDLE_OPTIONS}
              className="grid-cols-3 sm:grid-cols-3 lg:grid-cols-3"
              image={(m) =>
                m === "clock"
                  ? look("clock", i.clock)
                  : m === "clock_info"
                    ? look("idle", "clock_info")
                    : m === "ambient"
                      ? look("ambient", i.ambient === "shuffle" ? "aurora" : i.ambient)
                      : m === "pet"
                        ? look("idle", "pet")
                        : m === "mix"
                          ? look("clock", "scene")
                          : null
              }
              onChange={(v) => save({ idle: { mode: v } })}
            />
            {i.mode === "clock" && (
              <div className="grid gap-2">
                <h3 className="text-sm font-medium">Zifferblatt</h3>
                <ChoiceGrid
                  label="Zifferblatt"
                  value={i.clock}
                  options={CLOCK_OPTIONS}
                  image={(c) => look("clock", c)}
                  onChange={(v) => save({ idle: { clock: v } })}
                />
                <p className="text-sm text-muted-foreground">
                  Die Landschaft folgt der Sonne und dem Wetter von Home Assistant.
                </p>
              </div>
            )}
            {i.mode === "clock_info" && (
              <InfoStatus info={state.info} ha={state.ha} />
            )}
            {(i.mode === "clock_info" || i.mode === "pet" || i.mode === "mix" ||
              (i.mode === "clock" && i.clock === "scene")) && (
              <Row
                label="Regenwarnung"
                htmlFor="rain"
                hintLines={2}
                hint={
                  !i.rain
                    ? "Regenradar des Deutschen Wetterdienstes: auf 1 km und 5 Minuten genau, 2 Stunden voraus."
                    : !state.rain.place
                      ? "Braucht den Standort: unter Helligkeit „Standort übernehmen“ oder von Home Assistant."
                      : (state.rain.text ?? "Lädt das Regenradar…")
                }
              >
                <Switch
                  id="rain"
                  checked={i.rain}
                  onCheckedChange={(v) => save({ idle: { rain: v } })}
                />
              </Row>
            )}
            {i.mode === "ambient" && (
              <div className="grid gap-2">
                <h3 className="text-sm font-medium">Muster</h3>
                <ChoiceGrid
                  label="Muster"
                  value={i.ambient}
                  options={[...AMBIENT_OPTIONS, ["shuffle", "Alle im Wechsel"]] as const}
                  image={(a) => (a === "shuffle" ? null : look("ambient", a))}
                  onChange={(v) => save({ idle: { ambient: v } })}
                />
              </div>
            )}
            {i.mode === "pet" && state.fun.pet && (
              <>
                <PetName value={i.pet_name} onChange={(v) => save({ idle: { pet_name: v } })} />
                <PetCard pet={state.fun.pet} name={i.pet_name} />
              </>
            )}
            {i.mode === "mix" && (
              <div className="grid gap-3">
                <h3 className="text-sm font-medium">Im Wechsel</h3>
                <ChoiceGrid
                  label="Im Wechsel"
                  value={i.mix}
                  options={MIX_OPTIONS}
                  onChange={(v) =>
                    save({
                      idle: {
                        mix: (i.mix.includes(v)
                          ? i.mix.length > 1
                            ? i.mix.filter((x) => x !== v)
                            : i.mix
                          : MIX_OPTIONS.map(([id]) => id).filter((id) => id === v || i.mix.includes(id))) as never,
                      },
                    })
                  }
                />
                <Row label="Jedes Bild">
                  <Segmented
                    label="Jedes Bild"
                    value={String(i.mix_minutes)}
                    options={[
                      ["1", "1 min"],
                      ["5", "5 min"],
                      ["15", "15 min"],
                      ["60", "1 h"],
                    ]}
                    onChange={(v) => save({ idle: { mix_minutes: Number(v) } })}
                  />
                </Row>
              </div>
            )}
            {i.mode !== "off" && (
              <Row label={i.mode === "ambient" ? "Farbe" : i.mode === "pet" ? "Farbe (auch das Haustier)" : "Farbe der Uhr"}>
                <ColorSwatch
                  value={i.color}
                  label="Farbe der Uhr"
                  onChange={(v) => save({ idle: { color: v } })}
                />
              </Row>
            )}
          </Section>

          <Section
            title="Countdowns"
            description="Tage bis zum Urlaub, Geburtstag oder Konzert. Der nächste steht auf Uhr + Info; im Wechsel gibt es ihn groß, am Tag selbst mit Feuerwerk."
          >
            <CountdownEditor settings={state.settings} />
            {i.countdowns.length > 0 && (
              <Row label="Auf Uhr + Info zeigen" htmlFor="cdInfo" hint="Ab 100 Tagen vorher">
                <Switch
                  id="cdInfo"
                  checked={i.countdown_info}
                  onCheckedChange={(v) => save({ idle: { countdown_info: v } })}
                />
              </Row>
            )}
          </Section>

          <Section
            title="Schrift"
            description="Für Uhr, Datum und Text. Die Bilder zeigen sie so, wie sie auf den LEDs aussieht."
          >
            <RadioGroup
              aria-label="Schrift"
              className="grid grid-cols-2 gap-3 sm:grid-cols-4"
              value={d.font}
              onValueChange={(v) =>
                save({ display: { font: v as FontFamily } })
              }
            >
              {FONTS.map((f) => (
                <Label
                  key={f.id}
                  htmlFor={`font-${f.id}`}
                  className={cn(
                    "flex cursor-pointer flex-col items-stretch gap-2 rounded-xl p-1.5 font-normal ring-1 ring-border transition-shadow hover:ring-input",
                    d.font === f.id &&
                      "ring-2 ring-foreground hover:ring-foreground",
                  )}
                >
                  <RadioGroupItem
                    id={`font-${f.id}`}
                    value={f.id}
                    className="sr-only"
                  />
                  <img
                    src={`/api/fonts/${f.id}.png`}
                    alt=""
                    width={64}
                    height={64}
                    className="aspect-square w-full rounded-lg bg-black [image-rendering:pixelated]"
                  />
                  <span
                    className={cn(
                      "pb-1 text-center text-sm",
                      d.font === f.id ? "font-medium" : "text-muted-foreground",
                    )}
                  >
                    {f.name}
                  </span>
                </Label>
              ))}
            </RadioGroup>
          </Section>

          {state.ha ? (
            <Section
              title="Nachtruhe"
              description="Home Assistant ist verbunden und schaltet die Matrix aus, wenn du schläfst (Nicht stören)."
            >
              {quietOn && (
                <p className="text-sm text-muted-foreground">
                  Zusätzlich ist die Matrix von {i.quiet_start} bis{" "}
                  {i.quiet_end} Uhr dunkel.{" "}
                  <button
                    type="button"
                    className="underline underline-offset-4"
                    onClick={() =>
                      save({
                        idle: { quiet_start: "00:00", quiet_end: "00:00" },
                      })
                    }
                  >
                    Abschalten
                  </button>
                </p>
              )}
            </Section>
          ) : (
            <Section
              title="Nachtruhe"
              description="Nachts bleibt die Matrix dunkel. Läuft Musik, wird sie trotzdem gezeigt."
            >
              <Row label="Nachts ausschalten" htmlFor="quietOn">
                <Switch
                  id="quietOn"
                  checked={quietOn}
                  onCheckedChange={(v) => {
                    if (!v)
                      setLastQuiet({ start: i.quiet_start, end: i.quiet_end });
                    save({
                      idle: v
                        ? {
                            quiet_start: lastQuiet.start,
                            quiet_end: lastQuiet.end,
                          }
                        : { quiet_start: "00:00", quiet_end: "00:00" },
                    });
                  }}
                />
              </Row>
              {quietOn && (
                <div className="grid grid-cols-2 gap-4">
                  <div className="grid gap-2">
                    <Label htmlFor="qStart">Von</Label>
                    <Input
                      id="qStart"
                      type="time"
                      className="figure"
                      defaultValue={i.quiet_start}
                      key={`s${i.quiet_start}`}
                      onBlur={(e) =>
                        e.target.value &&
                        e.target.value !== i.quiet_start &&
                        save({ idle: { quiet_start: e.target.value } })
                      }
                    />
                  </div>
                  <div className="grid gap-2">
                    <Label htmlFor="qEnd">Bis</Label>
                    <Input
                      id="qEnd"
                      type="time"
                      className="figure"
                      defaultValue={i.quiet_end}
                      key={`e${i.quiet_end}`}
                      onBlur={(e) =>
                        e.target.value &&
                        e.target.value !== i.quiet_end &&
                        save({ idle: { quiet_end: e.target.value } })
                      }
                    />
                  </div>
                </div>
              )}
            </Section>
          )}
        </div>
        <LivePreview className="sticky top-24 hidden xl:grid" />
      </div>
    </>
  );
}
