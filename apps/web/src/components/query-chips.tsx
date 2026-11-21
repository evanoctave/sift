"use client";

import { useState } from "react";
import { Plus, X } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import type { StructuredQuery } from "@/lib/api";
import { cn } from "@/lib/utils";

export const PLATFORM_LABEL: Record<string, string> = { ebay: "eBay", offerup: "OfferUp", facebook: "Facebook" };
const CONDITIONS = ["new", "used", "refurb", "parts"] as const;
const PLATFORMS = ["ebay", "offerup", "facebook"];

const chip =
  "inline-flex h-8 items-center gap-1.5 rounded-full border border-border bg-card px-3 text-[13px] text-foreground " +
  "transition-colors hover:border-foreground/30 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring";
const field =
  "h-8 w-full rounded-md border border-border bg-background px-2 text-sm focus-visible:outline-2 focus-visible:outline-ring";

function Chip({ label, value, muted, children }: { label: string; value: string; muted?: boolean; children: (close: () => void) => React.ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger className={cn(chip, muted && "border-dashed text-muted-foreground")} aria-label={`${label}: ${value}. Edit`}>
        <span className="text-muted-foreground">{label}</span>
        <span className="font-mono">{value}</span>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-64">
        {children(() => setOpen(false))}
      </PopoverContent>
    </Popover>
  );
}

function Form({ onApply, children }: { onApply: (data: FormData) => void; children: React.ReactNode }) {
  return (
    <form
      className="flex flex-col gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        onApply(new FormData(e.currentTarget));
      }}
    >
      {children}
      <button className="h-8 rounded-md bg-primary text-sm font-medium text-primary-foreground hover:bg-primary/85">Apply</button>
    </form>
  );
}

const num = (v: FormDataEntryValue | null) => (v === null || v === "" ? null : Number(v));
const toggle = <T,>(list: T[], v: T) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);

/** The parsed query as editable chips. Any edit calls onChange with the full new query. */
export function QueryChips({ query, onChange, disabled }: { query: StructuredQuery; onChange: (q: StructuredQuery) => void; disabled?: boolean }) {
  const set = (patch: Partial<StructuredQuery>) => onChange({ ...query, ...patch });
  const price =
    query.min_price != null && query.max_price != null
      ? `$${query.min_price}–$${query.max_price}`
      : query.max_price != null
        ? `≤ $${query.max_price}`
        : query.min_price != null
          ? `≥ $${query.min_price}`
          : "any";
  const platforms = query.platforms ?? PLATFORMS;
  const conditions = query.condition ?? [];
  const excludes = query.exclude ?? [];

  return (
    <div className={cn("flex flex-wrap items-center gap-2", disabled && "pointer-events-none opacity-60")} aria-label="Parsed query">
      <Chip label="Item" value={(query.keywords ?? []).join(" ") || "—"}>
        {(close) => (
          <Form
            onApply={(f) => {
              set({ keywords: String(f.get("keywords")).split(/\s+/).filter(Boolean), canonical_item: null, category_hint: null });
              close();
            }}
          >
            <label className="text-xs text-muted-foreground" htmlFor="chip-keywords">Search words</label>
            <input id="chip-keywords" name="keywords" defaultValue={(query.keywords ?? []).join(" ")} className={field} autoFocus />
          </Form>
        )}
      </Chip>

      <Chip label="Price" value={price} muted={price === "any"}>
        {(close) => (
          <Form
            onApply={(f) => {
              set({ min_price: num(f.get("min")), max_price: num(f.get("max")) });
              close();
            }}
          >
            <div className="grid grid-cols-2 gap-2">
              <label className="text-xs text-muted-foreground">
                Min $
                <input name="min" type="number" min={0} defaultValue={query.min_price ?? ""} className={cn(field, "mt-1 font-mono")} />
              </label>
              <label className="text-xs text-muted-foreground">
                Max $
                <input name="max" type="number" min={0} defaultValue={query.max_price ?? ""} className={cn(field, "mt-1 font-mono")} autoFocus />
              </label>
            </div>
          </Form>
        )}
      </Chip>

      <Chip label="Within" value={`${query.radius_miles ?? "any"} mi · ${query.location ?? "anywhere"}`}>
        {(close) => (
          <Form
            onApply={(f) => {
              set({ radius_miles: num(f.get("radius")), location: String(f.get("location")) || null });
              close();
            }}
          >
            <label className="text-xs text-muted-foreground">
              Radius (miles)
              <input name="radius" type="number" min={1} max={500} defaultValue={query.radius_miles ?? ""} className={cn(field, "mt-1 font-mono")} />
            </label>
            <label className="text-xs text-muted-foreground">
              City or ZIP
              <input name="location" defaultValue={query.location ?? ""} className={cn(field, "mt-1")} />
            </label>
          </Form>
        )}
      </Chip>

      <Chip label="Condition" value={conditions.join(", ") || "any"} muted={!conditions.length}>
        {() => (
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Condition">
            {CONDITIONS.map((c) => (
              <button
                key={c}
                type="button"
                aria-pressed={conditions.includes(c)}
                onClick={() => {
                  const next = toggle(conditions, c);
                  set({ condition: next.length ? next : null });
                }}
                className={cn(chip, "capitalize", conditions.includes(c) && "border-primary bg-primary/15")}
              >
                {c}
              </button>
            ))}
          </div>
        )}
      </Chip>

      <Chip label="On" value={platforms.length === 3 ? "all" : platforms.map((p) => PLATFORM_LABEL[p]).join(", ")}>
        {() => (
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Platforms">
            {PLATFORMS.map((p) => (
              <button
                key={p}
                type="button"
                aria-pressed={platforms.includes(p)}
                onClick={() => {
                  const next = toggle(platforms, p);
                  if (next.length) set({ platforms: PLATFORMS.filter((x) => next.includes(x)) });
                }}
                className={cn(chip, platforms.includes(p) && "border-primary bg-primary/15")}
              >
                {PLATFORM_LABEL[p]}
              </button>
            ))}
          </div>
        )}
      </Chip>

      <button
        type="button"
        aria-pressed={!!query.pickup_only}
        onClick={() => set({ pickup_only: query.pickup_only ? null : true })}
        className={cn(chip, query.pickup_only ? "border-primary bg-primary/15" : "border-dashed text-muted-foreground")}
      >
        Pickup only
      </button>

      {excludes.map((term) => (
        <span key={term} className={cn(chip, "pr-1.5")}>
          <span className="text-muted-foreground">No</span>
          <span className="font-mono">{term}</span>
          <button
            type="button"
            aria-label={`Remove exclusion ${term}`}
            onClick={() => set({ exclude: excludes.filter((t) => t !== term) })}
            className="rounded-full p-0.5 text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
          >
            <X className="size-3.5" />
          </button>
        </span>
      ))}
      <Chip label="" value="Exclude" muted>
        {(close) => (
          <Form
            onApply={(f) => {
              const term = String(f.get("term")).trim().toLowerCase();
              if (term && !excludes.includes(term)) set({ exclude: [...excludes, term] });
              close();
            }}
          >
            <label className="text-xs text-muted-foreground" htmlFor="chip-exclude">
              <Plus className="mr-1 inline size-3" />
              Hide listings mentioning
            </label>
            <input id="chip-exclude" name="term" placeholder="mining, parts, box only…" className={field} autoFocus />
          </Form>
        )}
      </Chip>
    </div>
  );
}
