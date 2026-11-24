"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play, Trash2 } from "lucide-react";
import Link from "next/link";
import { AppHeader } from "@/components/app-header";
import { Switch } from "@/components/ui/switch";
import { api, type Schemas } from "@/lib/api";
import { ago, money, PLATFORM_LABEL } from "@/lib/format";
import { cn } from "@/lib/utils";

type Watchlist = Schemas["WatchlistOut"];
const INTERVALS = [10, 15, 30, 60, 180, 360, 720, 1440];
const every = (m: number) => (m < 60 ? `${m} min` : m < 1440 ? `${m / 60} h` : "day");
const field = "h-8 rounded-md border border-border bg-background px-2 text-sm";

function describe(q: Watchlist["query"]): string {
  const parts = [(q.keywords ?? []).join(" ")];
  if (q.max_price != null) parts.push(`under ${money(q.max_price)}`);
  if (q.radius_miles) parts.push(`within ${q.radius_miles} mi of ${q.location ?? "you"}`);
  if (q.exclude?.length) parts.push(`no ${q.exclude.join(", no ")}`);
  if (q.platforms && q.platforms.length < 3) parts.push(`on ${q.platforms.map((p) => PLATFORM_LABEL[p]).join(" and ")}`);
  return parts.filter(Boolean).join(", ");
}

function Row({ w, channels }: { w: Watchlist; channels: string[] }) {
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: ["watchlists"] });
  const patch = useMutation({
    mutationFn: (body: Schemas["WatchlistPatch"]) => api<Watchlist>(`/api/watchlists/${w.id}`, { method: "PATCH", body: JSON.stringify(body) }),
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: () => api<void>(`/api/watchlists/${w.id}`, { method: "DELETE" }), onSuccess: refresh });
  const run = useMutation({ mutationFn: () => api<Watchlist>(`/api/watchlists/${w.id}/run`, { method: "POST" }), onSuccess: refresh });

  return (
    <li className={cn("rounded-xl border border-border bg-card p-4 sm:p-5", !w.enabled && "opacity-70")}>
      <div className="flex items-start gap-4">
        <div className="min-w-0 flex-1">
          <h2 className="truncate text-base font-semibold">{w.name}</h2>
          <p className="mt-0.5 text-sm text-muted-foreground">{describe(w.query)}</p>
        </div>
        <label className="flex shrink-0 items-center gap-2 text-sm text-muted-foreground">
          {w.enabled ? "On" : "Paused"}
          <Switch checked={w.enabled} onCheckedChange={(enabled) => patch.mutate({ enabled })} aria-label={`${w.enabled ? "Pause" : "Resume"} ${w.name}`} />
        </label>
      </div>

      <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
        <div>
          <dt className="text-xs text-muted-foreground">New in last run</dt>
          <dd className={cn("num mt-0.5 text-lg", w.new_matches > 0 && "text-accent-ink")}>{w.new_matches}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Matches so far</dt>
          <dd className="num mt-0.5 text-lg">{w.total_matches}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Last run</dt>
          <dd className="mt-0.5 text-sm">{w.last_run ? ago(w.last_run) : "not yet"}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Notifies</dt>
          <dd className="mt-0.5 text-sm">{w.channels.length ? w.channels.join(", ") : "nowhere yet"}</dd>
        </div>
      </dl>
      {w.last_error && <p className="mt-3 rounded-md border border-caution/40 bg-caution/8 px-2.5 py-1.5 text-[13px]">Last run failed: {w.last_error}</p>}

      <div className="mt-4 flex flex-wrap items-end gap-x-4 gap-y-3 border-t border-border pt-4">
        <label className="text-xs text-muted-foreground">
          Check every
          <select value={w.interval_min} onChange={(e) => patch.mutate({ interval_min: Number(e.target.value) })} className={cn(field, "mt-1 block")}>
            {[...new Set([...INTERVALS, w.interval_min])].sort((a, b) => a - b).map((m) => (
              <option key={m} value={m}>
                {every(m)}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs text-muted-foreground">
          Minimum trust
          <input type="number" min={0} max={100} step={5} defaultValue={w.min_trust} onBlur={(e) => Number(e.target.value) !== w.min_trust && patch.mutate({ min_trust: Number(e.target.value) })} className={cn(field, "num mt-1 block w-20")} />
        </label>
        <label className="text-xs text-muted-foreground">
          Max price
          <input type="number" min={1} placeholder="any" defaultValue={w.max_price ?? ""} onBlur={(e) => patch.mutate({ max_price: e.target.value ? Number(e.target.value) : null })} className={cn(field, "num mt-1 block w-24")} />
        </label>
        <fieldset className="text-xs text-muted-foreground">
          <legend>Notify through</legend>
          <div className="mt-1 flex h-8 items-center gap-3 text-sm text-foreground">
            {channels.length === 0 && (
              <Link href="/settings" className="text-muted-foreground underline underline-offset-4">
                Set up a channel in Settings
              </Link>
            )}
            {channels.map((c) => (
              <label key={c} className="flex items-center gap-1.5 capitalize">
                <input
                  type="checkbox"
                  checked={w.channels.includes(c)}
                  onChange={(e) => patch.mutate({ channels: e.target.checked ? [...w.channels, c] : w.channels.filter((x) => x !== c) })}
                  className="size-4 accent-[var(--ring)]"
                />
                {c}
              </label>
            ))}
          </div>
        </fieldset>
        <div className="ml-auto flex gap-2">
          <button type="button" onClick={() => run.mutate()} disabled={run.isPending} className="flex h-8 items-center gap-1.5 rounded-md border border-border px-2.5 text-sm hover:border-foreground/30 disabled:opacity-60">
            <Play className="size-3.5" aria-hidden />
            {run.isPending ? "Running" : "Run now"}
          </button>
          <button
            type="button"
            onClick={() => window.confirm(`Delete the watchlist “${w.name}”?`) && remove.mutate()}
            aria-label={`Delete ${w.name}`}
            className="grid size-8 place-items-center rounded-md border border-border text-muted-foreground hover:border-risk/50 hover:text-risk"
          >
            <Trash2 className="size-3.5" />
          </button>
        </div>
      </div>
      {(patch.isError || run.isError || remove.isError) && <p className="mt-2 text-[13px] text-risk">{(patch.error ?? run.error ?? remove.error)?.message}</p>}
    </li>
  );
}

export default function WatchlistsPage() {
  const lists = useQuery({ queryKey: ["watchlists"], queryFn: () => api<Watchlist[]>("/api/watchlists"), refetchInterval: 30_000 });
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api<Schemas["SettingsOut"]>("/api/settings") });
  return (
    <>
      <AppHeader />
      <main className="mx-auto max-w-3xl animate-rise px-4 pb-24 pt-8 sm:px-6">
        <h1 className="text-2xl font-semibold tracking-tight">Watchlists</h1>
        <p className="mt-1.5 max-w-xl text-sm leading-relaxed text-muted-foreground">
          Saved searches that re-run on a schedule. You are only told about listings that are new, at or above your trust floor and within your price.
        </p>
        {settings.data && !settings.data.scheduler_enabled && (
          <p className="mt-4 rounded-lg border border-caution/40 bg-caution/8 px-3 py-2 text-sm">The scheduler is off (SCHEDULER_ENABLED=false), so watchlists only run when you press Run now.</p>
        )}
        {lists.isError && <p className="mt-6 text-sm text-risk">Could not load watchlists: {lists.error.message}</p>}
        {lists.data?.length === 0 && (
          <div className="mt-8 rounded-xl border border-dashed border-border px-6 py-14 text-center">
            <h2 className="text-lg font-semibold">No watchlists yet</h2>
            <p className="mx-auto mt-2 max-w-sm text-sm leading-relaxed text-muted-foreground">Run a search, then press “Watch this search” above the results to save it here.</p>
            <Link href="/" className="mt-4 inline-flex h-9 items-center rounded-lg bg-primary px-4 text-sm font-medium text-primary-foreground">
              Start a search
            </Link>
          </div>
        )}
        <ul className="mt-6 space-y-4">
          {lists.data?.map((w) => (
            <Row key={w.id} w={w} channels={settings.data?.notify_channels ?? []} />
          ))}
        </ul>
      </main>
    </>
  );
}
