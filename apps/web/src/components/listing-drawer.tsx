"use client";

import { useQuery } from "@tanstack/react-query";
import { Copy, ExternalLink, Sparkles } from "lucide-react";
import { useState } from "react";
import { PlatformBadge } from "@/components/listing-card";
import { MarketChart } from "@/components/market-chart";
import { TrustRing } from "@/components/trust-ring";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "@/components/ui/sheet";
import type { Item } from "@/hooks/use-search";
import { api, imageUrl, type Market, type RiskReport, type Schemas, type Signal } from "@/lib/api";
import { ago, evidenceQuotes, LEVEL, money, PLATFORM_LABEL } from "@/lib/format";
import { cn } from "@/lib/utils";

type Detail = Schemas["ListingDetail"];
const FAMILIES: { key: Signal["family"]; label: string }[] = [
  { key: "item", label: "The item" },
  { key: "price", label: "Price" },
  { key: "text", label: "Wording" },
  { key: "images", label: "Photos" },
  { key: "seller", label: "Seller" },
  { key: "history", label: "History we recorded" },
];
const DOT: Record<string, string> = { critical: "bg-risk", high: "bg-risk", med: "bg-caution", low: "bg-muted-foreground", info: "bg-trusted" };
const MARK: Record<string, string> = { critical: "bg-risk/25", high: "bg-risk/20", med: "bg-caution/20", low: "bg-muted", info: "bg-trusted/15" };

function Section({ title, children, aside }: { title: string; children: React.ReactNode; aside?: React.ReactNode }) {
  return (
    <section className="border-t border-border px-5 py-5 sm:px-6">
      <div className="mb-3 flex items-baseline justify-between gap-3">
        <h3 className="text-sm font-semibold">{title}</h3>
        {aside}
      </div>
      {children}
    </section>
  );
}

/** Description with every phrase quoted as evidence highlighted in its signal's colour. */
export function Highlighted({ text, risk }: { text: string; risk?: RiskReport | null }) {
  const lower = text.toLowerCase();
  const ranges: { start: number; end: number; severity: string }[] = [];
  for (const { quote, severity } of evidenceQuotes(risk)) {
    const start = lower.indexOf(quote.toLowerCase());
    if (start >= 0 && !ranges.some((r) => start < r.end && start + quote.length > r.start)) ranges.push({ start, end: start + quote.length, severity });
  }
  ranges.sort((a, b) => a.start - b.start);
  const parts: React.ReactNode[] = [];
  let at = 0;
  for (const r of ranges) {
    parts.push(text.slice(at, r.start));
    parts.push(
      <mark key={r.start} className={cn("rounded-sm px-0.5 text-foreground", MARK[r.severity])}>
        {text.slice(r.start, r.end)}
      </mark>,
    );
    at = r.end;
  }
  parts.push(text.slice(at));
  return <p className="whitespace-pre-line text-sm leading-relaxed text-foreground/90">{parts}</p>;
}

function Breakdown({ risk }: { risk: RiskReport }) {
  if (!risk.signals.length) return <p className="text-sm text-muted-foreground">Nothing was flagged. The score is the neutral baseline.</p>;
  return (
    <div className="space-y-4">
      {FAMILIES.map(({ key, label }) => {
        const signals = risk.signals.filter((s) => s.family === key);
        if (!signals.length) return null;
        return (
          <div key={key}>
            <h4 className="mb-1.5 text-xs text-muted-foreground">{label}</h4>
            <ul className="divide-y divide-border rounded-lg border border-border">
              {signals.map((s) => (
                <li key={s.id} className="flex gap-3 px-3 py-2.5">
                  <span className={cn("mt-1.5 size-2 shrink-0 rounded-full", DOT[s.severity])} aria-hidden />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-baseline justify-between gap-3">
                      <span className="text-sm font-medium">{s.title}</span>
                      <span className={cn("num shrink-0 text-xs", s.weight > 0 ? "text-muted-foreground" : "text-trusted")} title="Points this takes from (or adds to) the trust score">
                        {s.weight > 0 ? `−${s.weight}` : s.weight < 0 ? `+${-s.weight}` : "0"}
                      </span>
                    </div>
                    <p className="mt-0.5 text-[13px] leading-relaxed text-muted-foreground">{s.evidence}</p>
                    <span className="sr-only">Severity {s.severity}.</span>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </div>
  );
}

function Gallery({ detail, fallback }: { detail?: Detail; fallback: string[] }) {
  const images = detail?.images ?? fallback.map((url) => ({ url, also_in: [] }));
  const [index, setIndex] = useState(0);
  const current = images[Math.min(index, images.length - 1)];
  if (!current) return <div className="grid aspect-[4/3] place-items-center bg-muted text-sm text-muted-foreground">This listing has no photos.</div>;
  const elsewhere = current.also_in.filter((m) => !m.same_seller);
  return (
    <div>
      <div className="relative aspect-[4/3] bg-muted">
        {/* eslint-disable-next-line @next/next/no-img-element -- remote marketplace CDNs */}
        <img src={imageUrl(current.url)} alt={`Photo ${index + 1} of ${images.length}`} className="size-full object-contain" />
        {elsewhere.length > 0 && (
          <div className="absolute inset-x-3 bottom-3 flex items-start gap-2 rounded-lg border border-risk/50 bg-background/92 px-3 py-2 text-[13px] backdrop-blur-sm">
            <Copy className="mt-0.5 size-3.5 shrink-0 text-risk" aria-hidden />
            <span>
              Same photo in{" "}
              <span className="font-medium">
                “{elsewhere[0].title}” on {PLATFORM_LABEL[elsewhere[0].platform] ?? elsewhere[0].platform}
              </span>
              {elsewhere[0].removed && " (since removed)"}, from a different seller
              {elsewhere.length > 1 && `, and ${elsewhere.length - 1} more`}.
            </span>
          </div>
        )}
      </div>
      {images.length > 1 && (
        <div className="flex gap-2 overflow-x-auto px-5 py-3 sm:px-6" role="tablist" aria-label="Photos">
          {images.map((img, i) => (
            <button
              key={img.url}
              type="button"
              role="tab"
              aria-selected={i === index}
              aria-label={`Photo ${i + 1}${img.also_in.some((m) => !m.same_seller) ? ", also used by another seller" : ""}`}
              onClick={() => setIndex(i)}
              className={cn("relative size-14 shrink-0 overflow-hidden rounded-md border-2", i === index ? "border-primary" : "border-transparent opacity-70 hover:opacity-100")}
            >
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={imageUrl(img.url)} alt="" className="size-full object-cover" />
              {img.also_in.some((m) => !m.same_seller) && <span className="absolute right-0.5 top-0.5 size-2.5 rounded-full border border-background bg-risk" aria-hidden />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function SellerPanel({ detail }: { detail: Detail }) {
  const d = detail.seller;
  if (!d) return <p className="text-sm text-muted-foreground">The platform did not return a seller profile for this listing.</p>;
  const s = d.seller;
  const facts: [string, React.ReactNode][] = [
    ["Joined", s.joined ? new Date(s.joined).toLocaleDateString(undefined, { year: "numeric", month: "short" }) : "not shown"],
    ["Rating", s.feedback_pct != null ? `${s.feedback_pct}% positive` : s.rating != null ? `${s.rating.toFixed(1)} of 5` : "none yet"],
    ["Ratings", s.rating_count != null ? s.rating_count.toLocaleString() : "not shown"],
    ["Active listings", s.active_listings ?? "not shown"],
    ["Location", s.location ?? "not shown"],
  ];
  const snaps = d.snapshots;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium">{s.name ?? "Unnamed seller"}</span>
        {s.badges.map((b) => (
          <span key={b} className="rounded border border-trusted/30 bg-trusted/8 px-1.5 py-0.5 text-[11px] text-trusted">
            {b}
          </span>
        ))}
      </div>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3">
        {facts.map(([k, v]) => (
          <div key={k}>
            <dt className="text-xs text-muted-foreground">{k}</dt>
            <dd className="num mt-0.5 text-sm">{v}</dd>
          </div>
        ))}
      </dl>
      <div>
        <h4 className="mb-1.5 text-xs text-muted-foreground">What we have recorded about this seller, first seen {ago(d.first_seen)}</h4>
        {snaps.length > 1 ? (
          <table className="w-full text-left text-[13px]">
            <thead className="text-xs text-muted-foreground">
              <tr>
                <th className="py-1 font-normal">Seen</th>
                <th className="py-1 font-normal">Rating</th>
                <th className="py-1 font-normal">Ratings</th>
                <th className="py-1 font-normal">Listings</th>
              </tr>
            </thead>
            <tbody className="num">
              {snaps.map((x) => (
                <tr key={x.seen_at} className="border-t border-border">
                  <td className="py-1.5">{new Date(x.seen_at).toLocaleDateString(undefined, { month: "short", day: "numeric" })}</td>
                  <td>{x.rating ?? "—"}</td>
                  <td>{x.rating_count ?? "—"}</td>
                  <td>{x.active_listings ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="text-[13px] text-muted-foreground">One scan so far. Changes will show here as this seller is seen again.</p>
        )}
      </div>
      {d.listings.length > 1 && (
        <div>
          <h4 className="mb-1.5 text-xs text-muted-foreground">Their listings we have seen</h4>
          <ul className="space-y-1 text-[13px]">
            {d.listings.slice(0, 6).map((l) => (
              <li key={l.id} className="flex justify-between gap-3">
                <span className={cn("truncate", l.removed_at && "text-muted-foreground line-through")}>{l.title}</span>
                <span className="num shrink-0 text-muted-foreground">
                  {money(l.price)}
                  {l.removed_at && " removed"}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export function ListingDrawer({ item, searchId, market, onClose }: { item: Item | null; searchId: string | null; market?: Market | null; onClose: () => void }) {
  const id = item?.listing.id;
  const detail = useQuery({
    queryKey: ["listing", id, searchId, item?.risk?.trust_score],
    queryFn: () => api<Detail>(`/api/listings/${encodeURIComponent(id!)}${searchId ? `?search_id=${searchId}` : ""}`),
    enabled: !!id,
  });
  const l = detail.data?.listing ?? item?.listing;
  const risk = item?.risk ?? detail.data?.risk;
  const match = item?.match ?? detail.data?.match;
  const level = risk ? LEVEL[risk.level] : null;
  const ref = detail.data?.market ?? market ?? null;

  return (
    <Sheet open={!!item} onOpenChange={(open) => !open && onClose()}>
      <SheetContent side="right" className="w-full gap-0 overflow-y-auto p-0 data-[side=right]:w-full data-[side=right]:sm:max-w-[560px]">
        {l && (
          <>
            <div key={l.id}>
              <Gallery detail={detail.data} fallback={l.images} />
            </div>
            <div className="px-5 pb-5 pt-4 sm:px-6">
              <div className="flex items-start gap-4">
                <div className="min-w-0 flex-1">
                  <div className="mb-2 flex items-center gap-2 text-xs text-muted-foreground">
                    <PlatformBadge platform={l.platform} />
                    <span>{ago(l.posted_at ?? l.first_seen)}</span>
                    {l.location && <span className="truncate">{l.location}</span>}
                  </div>
                  <SheetTitle className="text-lg font-semibold leading-snug">{l.title}</SheetTitle>
                  <div className="num mt-2 text-3xl font-medium">{money(l.price, l.currency)}</div>
                </div>
                <div className="flex shrink-0 flex-col items-center gap-1 pt-6">
                  <TrustRing risk={risk} size={76} />
                  <span className={cn("text-xs font-medium", level?.text)}>{level?.label ?? "Scoring"}</span>
                </div>
              </div>
              <SheetDescription className="mt-3 text-[13px] text-muted-foreground">
                {match ? (
                  <>
                    Matches your search <span className="num text-foreground">{match.score}%</span>
                    {match.notes.length > 0 && `: ${match.notes.join("; ")}`}.
                  </>
                ) : (
                  "Checking how well this matches your search."
                )}
              </SheetDescription>
              {risk && risk.hard_flags.length > 0 && (
                <p className="mt-3 rounded-lg border border-risk/50 bg-risk/10 px-3 py-2 text-[13px] text-foreground">
                  <span className="font-medium text-risk">Score capped at 25.</span> {risk.hard_flags.join(". ")}. No other signal can raise it.
                </p>
              )}
              {risk?.llm_summary && (
                <div className="mt-3 flex gap-2.5 rounded-lg bg-muted/60 px-3 py-2.5 text-[13px] leading-relaxed text-foreground/90">
                  <Sparkles className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" aria-hidden />
                  <p>
                    {risk.llm_summary}
                    {risk.llm_adjustment !== 0 && (
                      <span className="text-muted-foreground">
                        {" "}
                        The AI review moved the score by <span className="num">{risk.llm_adjustment > 0 ? "+" : "−"}{Math.abs(risk.llm_adjustment)}</span>.
                      </span>
                    )}
                  </p>
                </div>
              )}
              <a
                href={l.url}
                target="_blank"
                rel="noreferrer noopener"
                className="mt-4 flex h-10 items-center justify-center gap-2 rounded-lg bg-primary text-sm font-medium text-primary-foreground hover:opacity-90"
              >
                Open on {PLATFORM_LABEL[l.platform] ?? l.platform}
                <ExternalLink className="size-3.5" aria-hidden />
              </a>
            </div>

            <Section title="Why this score">{risk ? <Breakdown risk={risk} /> : <p className="text-sm text-muted-foreground">Still fetching the listing and seller pages.</p>}</Section>

            <Section title="Description">
              {l.description ? <Highlighted text={l.description} risk={risk} /> : <p className="text-sm text-muted-foreground">The seller wrote no description.</p>}
            </Section>

            {ref && (
              <Section title="Price against the market">
                <MarketChart market={ref} price={l.price} />
              </Section>
            )}

            <Section title="Seller">{detail.data ? <SellerPanel detail={detail.data} /> : <p className="text-sm text-muted-foreground">Loading seller.</p>}</Section>

            {detail.data && detail.data.price_history.length > 1 && (
              <Section title="Price history">
                <ol className="num flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
                  {detail.data.price_history.map((p, i) => (
                    <li key={p.seen_at} className="flex items-center gap-2">
                      {i > 0 && <span className="text-muted-foreground" aria-hidden>then</span>}
                      <span>{money(p.price)}</span>
                      <span className="text-xs text-muted-foreground">{new Date(p.seen_at).toLocaleDateString(undefined, { month: "short", day: "numeric" })}</span>
                    </li>
                  ))}
                </ol>
              </Section>
            )}
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}
