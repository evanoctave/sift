"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, LayoutGroup, motion } from "framer-motion";
import { BellPlus, Check, LayoutGrid, List, SlidersHorizontal } from "lucide-react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";
import { AppHeader } from "@/components/app-header";
import { FilterPanel } from "@/components/filters";
import { CardSkeleton, ListingCard } from "@/components/listing-card";
import { degradedMessages, PlatformPills } from "@/components/platform-pills";
import { QueryChips } from "@/components/query-chips";
import { EXAMPLES, SearchBox } from "@/components/search-box";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { useSearch } from "@/hooks/use-search";
import { api, type Schemas, type StructuredQuery } from "@/lib/api";
import { applyFilters, type Filters, money, NO_FILTERS, SORTS, type SortKey, sortItems } from "@/lib/format";
import { cn } from "@/lib/utils";

// The drawer pulls in the chart library; load it only when a listing is first opened.
const ListingDrawer = dynamic(() => import("@/components/listing-drawer").then((m) => m.ListingDrawer), { ssr: false });

function SearchPage() {
  const router = useRouter();
  const params = useSearchParams();
  const searchId = params.get("s");
  const search = useSearch(searchId);
  const queryClient = useQueryClient();
  const [sort, setSort] = useState<SortKey>("deal");
  const [view, setView] = useState<"grid" | "list">("grid");
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const [openId, setOpenIdRaw] = useState<string | null>(null);
  const [drawerUsed, setDrawerUsed] = useState(false);
  const setOpenId = (id: string | null) => {
    if (id) setDrawerUsed(true); // keep it mounted afterwards so the close animation can play
    setOpenIdRaw(id);
  };

  const start = useMutation({
    mutationFn: (body: { text: string; query?: StructuredQuery }) => api<Schemas["SearchCreated"]>("/api/search", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: (res) => {
      setOpenId(null);
      router.push(`/?s=${res.search_id}`);
      void queryClient.invalidateQueries({ queryKey: ["searches"] });
    },
  });
  const watch = useMutation({
    mutationFn: () =>
      api<Schemas["WatchlistOut"]>("/api/watchlists", {
        method: "POST",
        body: JSON.stringify({ name: search.text, query: search.query, max_price: search.query?.max_price ?? null }),
      }),
  });

  const all = useMemo(() => search.order.map((id) => search.items[id]), [search.order, search.items]);
  const hidden = all.filter((i) => i.match?.hidden_reason);
  const candidates = all.filter((i) => !i.match?.hidden_reason);
  const visible = useMemo(() => sortItems(applyFilters(candidates, filters), sort, search.market), [candidates, filters, sort, search.market]);
  const filteredOut = candidates.length - visible.length;
  const streaming = search.status === "streaming";
  const degraded = degradedMessages(search.platforms);
  const box = <SearchBox initial={search.text ?? ""} compact={!!searchId} busy={start.isPending || streaming} autoFocus={!searchId} onSubmit={(text) => start.mutate({ text })} />;

  return (
    <LayoutGroup>
      <AppHeader>
        {searchId && (
          <motion.div layoutId="search" className="mx-auto max-w-2xl">
            {box}
          </motion.div>
        )}
      </AppHeader>

      {!searchId ? (
        <main className="mx-auto flex min-h-[calc(100dvh-3.5rem)] max-w-2xl flex-col justify-center px-4 pb-32 sm:px-6">
          <h1 className="mb-7 animate-rise text-balance text-4xl sm:text-[3.25rem] sm:leading-[1.05]">
            What are you <em className="text-accent-ink">hunting</em> for?
          </h1>
          <motion.div layoutId="search">{box}</motion.div>
          <p className="mt-4 animate-rise text-sm leading-relaxed text-muted-foreground [animation-delay:180ms]">
            Say it the way you would to a friend: the item, your budget, how far you will drive and what you do not want. Sift searches eBay, OfferUp and Facebook
            Marketplace together and checks every listing for scam signs.
          </p>
          <ul className="mt-6 flex flex-col items-start gap-1.5">
            {EXAMPLES.map((e, i) => (
              <li key={e} className="animate-rise" style={{ animationDelay: `${270 + i * 70}ms` }}>
                <button type="button" onClick={() => start.mutate({ text: e })} className="rounded-md text-left text-sm text-muted-foreground underline-offset-4 transition-[color,translate] duration-200 hover:translate-x-1 hover:text-foreground hover:underline">
                  {e}
                </button>
              </li>
            ))}
          </ul>
          {start.isError && <ApiDown message={start.error.message} />}
        </main>
      ) : (
        <main className="mx-auto max-w-[1400px] px-4 pb-24 pt-4 sm:px-6">
          <h1 className="sr-only">Results for {search.text}</h1>
          <div className="min-h-8">{search.query && <QueryChips query={search.query} disabled={start.isPending} onChange={(query) => start.mutate({ text: search.text ?? "", query })} />}</div>

          <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-3 border-b border-border pb-4">
            <PlatformPills platforms={search.platforms} />
            <div className="ml-auto flex flex-wrap items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => watch.mutate()}
                disabled={!search.query || watch.isPending || watch.isSuccess}
                className="flex h-8 items-center gap-1.5 whitespace-nowrap rounded-md border border-border px-2.5 text-sm hover:border-foreground/30 disabled:opacity-70"
              >
                {watch.isSuccess ? <Check className="size-3.5 text-trusted" aria-hidden /> : <BellPlus className="size-3.5" aria-hidden />}
                {watch.isSuccess ? "Watching" : "Watch this search"}
              </button>
              <label className="sr-only" htmlFor="sort">
                Sort by
              </label>
              <select id="sort" value={sort} onChange={(e) => setSort(e.target.value as SortKey)} className="h-8 rounded-md border border-border bg-card px-2 text-sm">
                {SORTS.map((s) => (
                  <option key={s.key} value={s.key}>
                    {s.label}
                  </option>
                ))}
              </select>
              <div className="flex rounded-md border border-border p-0.5" role="group" aria-label="Layout">
                {(["grid", "list"] as const).map((v) => (
                  <button key={v} type="button" aria-pressed={view === v} aria-label={`${v} view`} onClick={() => setView(v)} className={cn("grid size-7 place-items-center rounded text-muted-foreground", view === v && "bg-muted text-foreground")}>
                    {v === "grid" ? <LayoutGrid className="size-3.5" /> : <List className="size-3.5" />}
                  </button>
                ))}
              </div>
              <Sheet>
                <SheetTrigger className="flex h-8 items-center gap-1.5 rounded-md border border-border px-2.5 text-sm lg:hidden">
                  <SlidersHorizontal className="size-3.5" aria-hidden />
                  Filters
                </SheetTrigger>
                <SheetContent side="bottom" className="max-h-[85dvh] overflow-y-auto p-5">
                  <SheetTitle className="mb-4 text-base">Filters</SheetTitle>
                  <FilterPanel value={filters} onChange={setFilters} platforms={Object.keys(search.platforms)} />
                </SheetContent>
              </Sheet>
            </div>
          </div>
          {watch.isSuccess && (
            <p className="mt-3 text-sm text-muted-foreground">
              Saved. It re-runs every 30 minutes and flags new listings with trust 70 or higher.{" "}
              <Link href="/watchlists" className="text-foreground underline underline-offset-4">
                Edit in Watchlists
              </Link>
            </p>
          )}
          {watch.isError && <p className="mt-3 text-sm text-risk">Could not save the watchlist: {watch.error.message}</p>}
          {degraded.map((d) => (
            <p key={d.name} className="mt-3 rounded-lg border border-caution/40 bg-caution/8 px-3 py-2 text-sm">
              <span className="font-medium text-caution">{d.name} is degraded.</span> {d.message}. Results from the other platforms are unaffected.{" "}
              <Link href="/settings" className="underline underline-offset-4">
                Check Settings
              </Link>
            </p>
          ))}

          <div className="mt-5 flex gap-8">
            <aside className="sticky top-20 hidden w-52 shrink-0 self-start lg:block" aria-label="Filters">
              <FilterPanel value={filters} onChange={setFilters} platforms={Object.keys(search.platforms)} />
            </aside>
            <section className="min-w-0 flex-1" aria-label="Listings" aria-busy={streaming}>
              <p className="mb-3 h-5 text-sm text-muted-foreground" aria-live="polite">
                {search.status === "error"
                  ? ""
                  : streaming
                    ? `${candidates.length} found so far`
                    : `${visible.length} listing${visible.length === 1 ? "" : "s"}${filteredOut ? `, ${filteredOut} more behind your filters` : ""}${
                        search.market ? `. Market median ${money(search.market.median)}` : ""
                      }`}
              </p>

              {search.status === "error" && <ApiDown message={search.error ?? ""} />}

              <div className={view === "grid" ? "grid grid-cols-2 gap-3 sm:grid-cols-[repeat(auto-fill,minmax(228px,1fr))] sm:gap-4" : "flex flex-col gap-2.5"}>
                <AnimatePresence initial={false}>
                  {visible.map((item) => (
                    <motion.div key={item.listing.id} initial={{ opacity: 0, y: 14, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ type: "spring", stiffness: 260, damping: 24 }}>
                      <ListingCard item={item} view={view} onOpen={() => setOpenId(item.listing.id)} />
                    </motion.div>
                  ))}
                </AnimatePresence>
                {streaming && all.length === 0 && Array.from({ length: 8 }, (_, i) => <CardSkeleton key={i} view={view} />)}
              </div>

              {search.status === "done" && visible.length === 0 && (
                <div className="rounded-xl border border-dashed border-border px-6 py-14 text-center">
                  <h2 className="text-lg font-semibold">{candidates.length ? "Your filters hide every result" : "Nothing matched this search"}</h2>
                  <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-muted-foreground">
                    {candidates.length
                      ? `${candidates.length} listings were found. Lower the minimum trust or clear the filters to see them.`
                      : hidden.length
                        ? `${hidden.length} listings were found but your own exclusions or price limit removed them. Open the list below, or loosen a chip above.`
                        : "Try a higher price limit, a wider radius, or fewer words. Editing any chip above runs the search again."}
                  </p>
                  {candidates.length > 0 && (
                    <button type="button" onClick={() => setFilters(NO_FILTERS)} className="mt-4 h-9 rounded-lg bg-primary px-4 text-sm font-medium text-primary-foreground">
                      Clear filters
                    </button>
                  )}
                </div>
              )}

              {hidden.length > 0 && (
                <details className="mt-8 rounded-xl border border-border">
                  <summary className="cursor-pointer rounded-xl px-4 py-3 text-sm">
                    <span className="num font-medium">{hidden.length}</span> hidden by your filters
                  </summary>
                  <ul className="divide-y divide-border border-t border-border">
                    {hidden.map((i) => (
                      <li key={i.listing.id}>
                        <button type="button" onClick={() => setOpenId(i.listing.id)} className="flex w-full items-baseline gap-3 px-4 py-2.5 text-left text-sm hover:bg-muted/50">
                          <span className="num w-16 shrink-0">{money(i.listing.price)}</span>
                          <span className="min-w-0 flex-1">
                            <span className="block truncate">{i.listing.title}</span>
                            <span className="block truncate text-[13px] text-muted-foreground">{i.match?.hidden_reason}</span>
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </section>
          </div>
        </main>
      )}

      {(openId || drawerUsed) && <ListingDrawer item={openId ? (search.items[openId] ?? null) : null} searchId={searchId} market={search.market} onClose={() => setOpenId(null)} />}
    </LayoutGroup>
  );
}

function ApiDown({ message }: { message: string }) {
  return (
    <div className="mt-6 rounded-xl border border-risk/40 bg-risk/8 px-4 py-3 text-sm" role="alert">
      <p className="font-medium text-risk">The Sift API is not answering.</p>
      <p className="mt-1 text-muted-foreground">
        {message} Start it with <code className="num rounded bg-muted px-1 py-0.5 text-foreground">make api</code> and search again.
      </p>
    </div>
  );
}

export default function Home() {
  return (
    <Suspense>
      <SearchPage />
    </Suspense>
  );
}
