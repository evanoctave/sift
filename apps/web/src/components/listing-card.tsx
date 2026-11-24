"use client";

import { Crosshair, ImageOff, MapPin, Truck } from "lucide-react";
import { TrustRing } from "@/components/trust-ring";
import type { Item } from "@/hooks/use-search";
import { imageUrl, type Signal } from "@/lib/api";
import { ago, money, PLATFORM_LABEL, SEVERITY_CLASS } from "@/lib/format";
import { cn } from "@/lib/utils";

export function RiskChip({ signal, className }: { signal: Signal; className?: string }) {
  return (
    <span className={cn("inline-flex h-6 max-w-full items-center truncate rounded border px-1.5 text-[11.5px] leading-none", SEVERITY_CLASS[signal.severity], className)}>
      <span className="truncate">{signal.title}</span>
    </span>
  );
}

export function PlatformBadge({ platform, className }: { platform: string; className?: string }) {
  return (
    <span className={cn("rounded border border-border bg-background/85 px-1.5 py-0.5 text-[11px] font-medium text-foreground backdrop-blur-sm", className)}>
      {PLATFORM_LABEL[platform] ?? platform}
    </span>
  );
}

function Photo({ item, className }: { item: Item; className?: string }) {
  const src = item.listing.images[0];
  return (
    <div className={cn("relative overflow-hidden bg-muted", className)}>
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element -- remote marketplace CDNs, sizes unknown
        <img src={imageUrl(src)} alt="" loading="lazy" decoding="async" className="size-full object-cover transition-transform duration-500 ease-out group-hover:scale-105" />
      ) : (
        <div className="grid size-full place-items-center text-muted-foreground">
          <ImageOff className="size-6" aria-hidden />
        </div>
      )}
    </div>
  );
}

function Meta({ item }: { item: Item }) {
  const l = item.listing;
  return (
    <div className="flex h-5 items-center gap-2.5 overflow-hidden whitespace-nowrap text-xs text-muted-foreground sm:gap-3">
      {l.distance_miles != null && (
        <span className="flex items-center gap-1">
          <MapPin className="size-3" aria-hidden />
          <span className="num">{Math.round(l.distance_miles)}</span> mi
        </span>
      )}
      {l.shipping && (
        <span className="flex items-center gap-1 max-sm:hidden">
          <Truck className="size-3" aria-hidden />
          Ships
        </span>
      )}
      <span>{ago(l.posted_at ?? l.first_seen)}</span>
      {item.match && (
        <span className={cn("ml-auto flex items-center gap-1", item.match.score < 60 && "text-caution")} title="How well this matches what you asked for">
          <Crosshair className="size-3" aria-hidden />
          <span className="sr-only">Match</span>
          <span className="num">{item.match.score}%</span>
        </span>
      )}
    </div>
  );
}

/** Warnings first (worst first); if there are none, the most reassuring signal. */
export function topSignals(item: Item, n = 2): Signal[] {
  const signals = item.risk?.signals ?? [];
  const warnings = signals.filter((s) => s.weight > 0);
  return (warnings.length ? warnings : signals.filter((s) => s.weight < 0)).slice(0, n);
}

/** Every region has a fixed size whether or not the score has arrived, so streaming never shifts layout. */
export function ListingCard({ item, view, onOpen }: { item: Item; view: "grid" | "list"; onOpen: () => void }) {
  const l = item.listing;
  const chips = topSignals(item);
  const label = `${l.title}, ${money(l.price)}${item.risk ? `, trust ${item.risk.trust_score}` : ""}. Open details`;
  const shell = "group relative w-full rounded-xl border border-border bg-card text-left transition-[translate,scale,box-shadow,border-color] duration-200 ease-out hover:-translate-y-1 hover:border-foreground/25 hover:shadow-xl hover:shadow-black/15 active:scale-[0.985]";

  if (view === "list") {
    return (
      <button type="button" onClick={onOpen} aria-label={label} className={cn(shell, "flex items-center gap-3 p-2.5 sm:gap-4")}>
        <Photo item={item} className="size-16 shrink-0 rounded-lg sm:size-20" />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <PlatformBadge platform={l.platform} />
            <h3 className="truncate text-sm font-medium">{l.title}</h3>
          </div>
          <div className="mt-1.5 flex h-6 flex-wrap gap-1.5 overflow-hidden">
            {chips.map((s) => (
              <RiskChip key={s.id} signal={s} />
            ))}
          </div>
          <div className="mt-1.5">
            <Meta item={item} />
          </div>
        </div>
        <div className="num w-20 shrink-0 text-right text-lg font-medium sm:w-24">{money(l.price, l.currency)}</div>
        <TrustRing risk={item.risk} size={48} />
      </button>
    );
  }

  return (
    <button type="button" onClick={onOpen} aria-label={label} className={cn(shell, "flex flex-col overflow-hidden")}>
      <div className="relative w-full">
        <Photo item={item} className="aspect-[4/3] w-full" />
        <PlatformBadge platform={l.platform} className="absolute left-2.5 top-2.5" />
        <TrustRing risk={item.risk} size={56} className="absolute -bottom-6 right-3 ring-1 ring-border" />
      </div>
      <div className="flex w-full flex-col gap-2 p-3.5 pt-3">
        <div className="num pr-16 text-[22px] font-medium leading-7">{money(l.price, l.currency)}</div>
        <h3 className="line-clamp-2 h-10 text-sm leading-5 text-foreground/90">{l.title}</h3>
        <div className="flex h-6 flex-wrap gap-x-1.5 gap-y-2 overflow-hidden">
          {chips.map((s) => (
            <RiskChip key={s.id} signal={s} />
          ))}
          {!item.risk && <span className="h-6 w-28 animate-pulse rounded bg-muted" />}
        </div>
        <Meta item={item} />
      </div>
    </button>
  );
}

export function CardSkeleton({ view }: { view: "grid" | "list" }) {
  if (view === "list") return <div className="h-[106px] animate-pulse rounded-xl border border-border bg-card" />;
  return (
    <div className="overflow-hidden rounded-xl border border-border bg-card">
      <div className="aspect-[4/3] animate-pulse bg-muted" />
      <div className="space-y-2 p-3.5 pt-3">
        <div className="h-7 w-24 animate-pulse rounded bg-muted" />
        <div className="h-10 animate-pulse rounded bg-muted" />
        <div className="h-6 w-32 animate-pulse rounded bg-muted" />
        <div className="h-5" />
      </div>
    </div>
  );
}
