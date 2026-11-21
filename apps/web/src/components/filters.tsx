"use client";

import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { type Filters, NO_FILTERS, PLATFORM_LABEL } from "@/lib/format";
import { cn } from "@/lib/utils";

const CONDITIONS = ["new", "used", "refurb", "parts"];
const toggle = (list: string[], v: string) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);

function Checks({ legend, options, value, onChange, label }: { legend: string; options: string[]; value: string[]; onChange: (v: string[]) => void; label?: (o: string) => string }) {
  return (
    <fieldset>
      <legend className="mb-2 text-sm font-medium">{legend}</legend>
      <div className="flex flex-wrap gap-1.5">
        {options.map((o) => (
          <label
            key={o}
            className={cn(
              "flex h-8 cursor-pointer items-center rounded-md border border-border px-2.5 text-sm text-muted-foreground transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-ring",
              value.includes(o) && "border-foreground/40 bg-muted text-foreground",
            )}
          >
            <input type="checkbox" className="sr-only" checked={value.includes(o)} onChange={() => onChange(toggle(value, o))} />
            {label ? label(o) : o}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

/** Client-side filters over the streamed results. Used in the desktop rail and in the mobile sheet. */
export function FilterPanel({ value, onChange, platforms }: { value: Filters; onChange: (f: Filters) => void; platforms: string[] }) {
  const active = JSON.stringify(value) !== JSON.stringify(NO_FILTERS);
  return (
    <div className="flex flex-col gap-6">
      <div>
        <div className="mb-3 flex items-baseline justify-between">
          <label htmlFor="min-trust" className="text-sm font-medium">
            Minimum trust
          </label>
          <span className="num text-sm text-muted-foreground">{value.minTrust}</span>
        </div>
        <Slider id="min-trust" aria-label="Minimum trust score" min={0} max={100} step={5} value={[value.minTrust]} onValueChange={(v) => onChange({ ...value, minTrust: Array.isArray(v) ? v[0] : v })} />
      </div>
      <label className="flex cursor-pointer items-center justify-between gap-3 text-sm font-medium">
        Hide high-risk listings
        <Switch checked={value.hideHighRisk} onCheckedChange={(c) => onChange({ ...value, hideHighRisk: c })} />
      </label>
      <Checks legend="Platform" options={platforms} value={value.platforms} onChange={(platforms) => onChange({ ...value, platforms })} label={(p) => PLATFORM_LABEL[p] ?? p} />
      <Checks legend="Condition" options={CONDITIONS} value={value.conditions} onChange={(conditions) => onChange({ ...value, conditions })} label={(c) => c[0].toUpperCase() + c.slice(1)} />
      <button type="button" disabled={!active} onClick={() => onChange(NO_FILTERS)} className="self-start rounded-md text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline disabled:invisible">
        Clear filters
      </button>
    </div>
  );
}
