import type { Market, RiskReport } from "@/lib/api";
import type { Item } from "@/hooks/use-search";

export const PLATFORM_LABEL: Record<string, string> = { ebay: "eBay", offerup: "OfferUp", facebook: "Facebook" };

export const money = (n: number | null | undefined, currency = "USD") =>
  n == null ? "—" : new Intl.NumberFormat("en-US", { style: "currency", currency, maximumFractionDigits: 0 }).format(n);

export function ago(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "";
  const mins = Math.max(0, Math.round((now - new Date(iso).getTime()) / 60000));
  if (mins < 60) return `${Math.max(mins, 1)}m ago`;
  if (mins < 60 * 48) return `${Math.round(mins / 60)}h ago`;
  return `${Math.round(mins / 1440)}d ago`;
}

export const LEVEL: Record<RiskReport["level"], { label: string; text: string; stroke: string; bg: string }> = {
  trusted: { label: "Trusted", text: "text-trusted", stroke: "var(--trusted)", bg: "bg-trusted/12" },
  ok: { label: "OK", text: "text-okay", stroke: "var(--okay)", bg: "bg-okay/12" },
  caution: { label: "Caution", text: "text-caution", stroke: "var(--caution)", bg: "bg-caution/12" },
  high_risk: { label: "High risk", text: "text-risk", stroke: "var(--risk)", bg: "bg-risk/12" },
};

export const SEVERITY_CLASS: Record<string, string> = {
  critical: "border-risk/50 bg-risk/12 text-risk",
  high: "border-risk/40 bg-risk/8 text-risk",
  med: "border-caution/40 bg-caution/10 text-caution",
  low: "border-border bg-muted text-muted-foreground",
  info: "border-trusted/30 bg-trusted/8 text-trusted",
};

export type SortKey = "deal" | "trust" | "price" | "newest" | "distance";
export const SORTS: { key: SortKey; label: string }[] = [
  { key: "deal", label: "Best deal" },
  { key: "trust", label: "Trust" },
  { key: "price", label: "Price" },
  { key: "newest", label: "Newest" },
  { key: "distance", label: "Distance" },
];

/** Best deal = how far under market the price is, discounted by trust and by how well it matches. */
export function dealScore(item: Item, market?: Market | null): number {
  const price = item.listing.price;
  if (!price || !item.risk) return -1;
  const trust = item.risk.trust_score / 100;
  const match = (item.match?.score ?? 100) / 100;
  const value = market ? market.median / price : 1000 / (1000 + price);
  return Math.min(value, 2) * trust * trust * match;
}

export function sortItems(items: Item[], key: SortKey, market?: Market | null): Item[] {
  const by = <T,>(f: (i: Item) => T, dir = 1) => (a: Item, b: Item) => (f(a) < f(b) ? -dir : f(a) > f(b) ? dir : 0);
  const cmp: Record<SortKey, (a: Item, b: Item) => number> = {
    deal: by((i) => dealScore(i, market), -1),
    trust: by((i) => i.risk?.trust_score ?? -1, -1),
    price: by((i) => i.listing.price ?? Infinity),
    newest: by((i) => i.listing.posted_at ?? i.listing.first_seen, -1),
    distance: by((i) => i.listing.distance_miles ?? Infinity),
  };
  return [...items].sort(cmp[key]);
}

export type Filters = { minTrust: number; platforms: string[]; hideHighRisk: boolean; conditions: string[] };
export const NO_FILTERS: Filters = { minTrust: 0, platforms: [], hideHighRisk: false, conditions: [] };

export function applyFilters(items: Item[], f: Filters): Item[] {
  return items.filter((i) => {
    if (f.platforms.length && !f.platforms.includes(i.listing.platform)) return false;
    if (f.conditions.length && !f.conditions.includes(i.listing.condition ?? "")) return false;
    if (!i.risk) return f.minTrust === 0; // unscored cards stay visible until a trust floor is set
    if (i.risk.trust_score < f.minTrust) return false;
    return !(f.hideHighRisk && i.risk.level === "high_risk");
  });
}

/** Pulls the quoted phrases out of signal evidence so the description can highlight them. */
export function evidenceQuotes(risk: RiskReport | null | undefined): { quote: string; severity: string }[] {
  const out: { quote: string; severity: string }[] = [];
  for (const s of risk?.signals ?? []) {
    for (const m of s.evidence.matchAll(/“([^”]+)”/g)) {
      const quote = m[1].replace(/^…|…$/g, "").trim();
      if (quote.length >= 4) out.push({ quote, severity: s.severity });
    }
  }
  return out;
}
