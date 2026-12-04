import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group"
import { Label } from "@/components/ui/label"
import { PRESETS } from "@/lib/api"
import { cn } from "@/lib/utils"

function Grid({ n }: { n: number }) {
  // a tiny drawing of the panel layout: 1 or 2×2 squares
  const side = n === 1 ? 1 : 2
  return (
    <div className="grid size-10 shrink-0 gap-0.5" style={{ gridTemplateColumns: `repeat(${side}, minmax(0, 1fr))` }}>
      {Array.from({ length: side * side }, (_, i) => (
        <span key={i} className="rounded-[3px] bg-primary/80" />
      ))}
    </div>
  )
}

/** Choose how the panel is built. "custom" means the advanced values are used. */
export function PresetPicker({ value, onChange, withCustom = true }: { value: string; onChange: (v: string) => void; withCustom?: boolean }) {
  const options = [
    ...PRESETS.map((p) => ({ id: p.id, label: p.label, detail: p.detail, n: p.id === "single64" ? 1 : 4 })),
    ...(withCustom ? [{ id: "custom", label: "Eigene Einstellungen", detail: "Andere Panels oder Platinen", n: 0 }] : []),
  ]
  return (
    <RadioGroup value={value} onValueChange={onChange} className="grid gap-2">
      {options.map((o) => (
        <Label
          key={o.id}
          htmlFor={`preset-${o.id}`}
          className={cn(
            "flex cursor-pointer items-center gap-4 rounded-lg border p-3 font-normal transition-colors hover:bg-muted/50",
            value === o.id && "border-primary bg-primary/5",
          )}
        >
          {o.n ? <Grid n={o.n} /> : <span className="grid size-10 shrink-0 place-items-center rounded-md bg-muted text-lg text-muted-foreground">…</span>}
          <span className="grid flex-1 gap-0.5">
            <span className="font-medium">{o.label}</span>
            <span className="text-sm text-muted-foreground">{o.detail}</span>
          </span>
          <RadioGroupItem value={o.id} id={`preset-${o.id}`} />
        </Label>
      ))}
    </RadioGroup>
  )
}
