"use client";

import { Bar, BarChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis } from "recharts";
import type { Market } from "@/lib/api";
import { money } from "@/lib/format";

type Bin = { mid: number; from: number; to: number; count: number };

export function bins(prices: number[], lo: number, hi: number, n = 12): Bin[] {
  const width = (hi - lo) / n || 1;
  const out: Bin[] = Array.from({ length: n }, (_, i) => ({
    from: lo + i * width,
    to: lo + (i + 1) * width,
    mid: lo + (i + 0.5) * width,
    count: 0,
  }));
  for (const p of prices) out[Math.min(n - 1, Math.max(0, Math.floor((p - lo) / width)))].count += 1;
  return out;
}

function Tip({ active, payload }: { active?: boolean; payload?: { payload: Bin }[] }) {
  if (!active || !payload?.length) return null;
  const b = payload[0].payload;
  return (
    <div className="rounded-md border border-border bg-popover px-2.5 py-1.5 text-xs shadow-md">
      <span className="num">
        {money(b.from)} to {money(b.to)}
      </span>
      <span className="ml-2 text-muted-foreground">
        {b.count} listing{b.count === 1 ? "" : "s"}
      </span>
    </div>
  );
}

/** Where this listing's price sits in the market: a histogram of comparable prices with the
 *  middle half shaded, the median dashed, and this listing as the one accent-coloured line. */
export function MarketChart({ market, price }: { market: Market; price: number | null }) {
  const all = [...market.prices, market.p25, market.p75, ...(price ? [price] : [])];
  const pad = (Math.max(...all) - Math.min(...all)) * 0.08 || 20;
  const lo = Math.max(0, Math.min(...all) - pad);
  const hi = Math.max(...all) + pad;
  const data = bins(market.prices, lo, hi);
  const ratio = price ? Math.round((price / market.median) * 100) : null;

  return (
    <figure>
      <div className="h-32" role="img" aria-label={`Price distribution of ${market.n} comparable listings`}>
        {market.prices.length > 0 ? (
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 18, right: 8, bottom: 0, left: 8 }} barCategoryGap={2}>
              <XAxis
                dataKey="mid"
                type="number"
                domain={[lo, hi]}
                tickCount={5}
                tickFormatter={(v: number) => money(v)}
                tick={{ fontSize: 11, fill: "var(--muted-foreground)" }}
                axisLine={{ stroke: "var(--border)" }}
                tickLine={false}
              />
              <ReferenceArea x1={market.p25} x2={market.p75} fill="var(--muted-foreground)" fillOpacity={0.12} />
              <Bar dataKey="count" fill="var(--muted-foreground)" fillOpacity={0.55} radius={[4, 4, 0, 0]} isAnimationActive={false} />
              <ReferenceLine x={market.median} stroke="var(--foreground)" strokeDasharray="3 3" strokeOpacity={0.7} />
              {price != null && <ReferenceLine x={price} stroke="var(--accent-ink)" strokeWidth={2} />}
              <Tooltip content={<Tip />} cursor={{ fill: "var(--muted)", fillOpacity: 0.4 }} />
            </BarChart>
          </ResponsiveContainer>
        ) : (
          <p className="grid h-full place-items-center text-sm text-muted-foreground">Manual price, no sample to chart.</p>
        )}
      </div>
      <figcaption className="mt-2 space-y-1 text-[13px] leading-relaxed text-muted-foreground">
        {price != null && (
          <p className="text-foreground">
            <span className="mr-1.5 inline-block h-3 w-0.5 translate-y-0.5 bg-accent-ink" aria-hidden />
            This listing: <span className="num">{money(price)}</span>, {ratio}% of the median.
          </p>
        )}
        <p>
          <span className="mr-1.5 inline-block w-3 translate-y-[-3px] border-t border-dashed border-foreground/70" aria-hidden />
          Median <span className="num text-foreground">{money(market.median)}</span>, middle half{" "}
          <span className="num text-foreground">{money(market.p25)}</span> to <span className="num text-foreground">{money(market.p75)}</span>.
        </p>
        <p>
          {market.n > 0 ? `From ${market.n} ${market.source}.` : `Source: ${market.source}.`} {market.item}
        </p>
      </figcaption>
    </figure>
  );
}
