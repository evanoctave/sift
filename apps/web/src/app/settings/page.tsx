"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { AppHeader } from "@/components/app-header";
import { Slider } from "@/components/ui/slider";
import { api, type Schemas } from "@/lib/api";
import { PLATFORM_LABEL } from "@/lib/format";
import { cn } from "@/lib/utils";

type Weights = Schemas["WeightsOut"];
const FAMILY_LABEL: Record<string, string> = { item: "The item", price: "Price", text: "Wording", images: "Photos", seller: "Seller", history: "History we recorded" };
const STATUS: Record<string, { label: string; cls: string }> = {
  ok: { label: "Working", cls: "text-trusted" },
  degraded: { label: "Degraded", cls: "text-caution" },
  not_configured: { label: "Not set up", cls: "text-muted-foreground" },
};
const name = (id: string) => id.replaceAll("_", " ").replace(/^\w/, (c) => c.toUpperCase());

function Card({ title, children, hint }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <section className="rounded-xl border border-border bg-card p-5">
      <h2 className="text-base font-semibold">{title}</h2>
      {hint && <p className="mt-1 max-w-2xl text-sm leading-relaxed text-muted-foreground">{hint}</p>}
      <div className="mt-4">{children}</div>
    </section>
  );
}

function Line({ label, ok, children }: { label: string; ok: boolean | null; children: React.ReactNode }) {
  return (
    <li className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-2.5">
      <span className="w-40 shrink-0 text-sm font-medium">{label}</span>
      <span className={cn("w-24 shrink-0 text-sm", ok === null ? "text-muted-foreground" : ok ? "text-trusted" : "text-caution")}>{ok === null ? "Off" : ok ? "Ready" : "Missing"}</span>
      <span className="min-w-0 flex-1 text-[13px] leading-relaxed text-muted-foreground">{children}</span>
    </li>
  );
}

const Env = ({ children }: { children: string }) => <code className="num rounded bg-muted px-1 py-0.5 text-[12px] text-foreground">{children}</code>;

function WeightsEditor({ data }: { data: Weights }) {
  const qc = useQueryClient();
  const [draft, setDraft] = useState<Record<string, number>>({});
  const save = useMutation({
    mutationFn: () => api<Weights>("/api/settings/weights", { method: "PUT", body: JSON.stringify({ weights: draft }) }),
    onSuccess: (fresh) => {
      qc.setQueryData(["weights"], fresh);
      setDraft({});
    },
  });
  const dirty = Object.keys(draft).length;
  return (
    <div>
      <p className="mb-4 text-sm text-muted-foreground">
        A listing starts at <span className="num text-foreground">{data.base}</span>. Each signal that fires takes its points away; reassuring signals (negative numbers) add points. Any critical signal caps the
        score at <span className="num text-foreground">{data.critical_cap}</span>.
      </p>
      <div className="grid gap-x-10 gap-y-6 lg:grid-cols-2">
        {Object.keys(FAMILY_LABEL).map((family) => (
          <fieldset key={family}>
            <legend className="mb-2 text-sm font-semibold">{FAMILY_LABEL[family]}</legend>
            <ul className="space-y-3">
              {data.signals
                .filter((s) => s.family === family)
                .map((s) => {
                  const value = draft[s.id] ?? s.weight;
                  return (
                    <li key={s.id}>
                      <div className="flex items-baseline justify-between gap-3 text-[13px]">
                        <label htmlFor={`w-${s.id}`} className={cn(s.severity === "critical" && "text-risk")}>
                          {name(s.id)}
                          {s.severity === "critical" && " (critical)"}
                        </label>
                        <span className={cn("num", s.id in draft && "text-accent-ink")}>{value}</span>
                      </div>
                      <Slider
                        id={`w-${s.id}`}
                        aria-label={`${name(s.id)} weight`}
                        className="mt-1.5"
                        min={-20}
                        max={50}
                        step={1}
                        value={[value]}
                        onValueChange={(v) => {
                          const n = Array.isArray(v) ? v[0] : v;
                          setDraft((d) => {
                            const next = { ...d, [s.id]: n };
                            if (n === s.weight) delete next[s.id];
                            return next;
                          });
                        }}
                      />
                    </li>
                  );
                })}
            </ul>
          </fieldset>
        ))}
      </div>
      <div className="sticky bottom-4 mt-6 flex items-center gap-3 rounded-lg border border-border bg-popover px-4 py-3 shadow-lg">
        <span className="flex-1 text-sm text-muted-foreground">
          {save.isError ? <span className="text-risk">{save.error.message}</span> : dirty ? `${dirty} unsaved change${dirty === 1 ? "" : "s"}. Saving rewrites weights.yaml.` : save.isSuccess ? "Saved. New scans use these weights." : "Drag a slider to change how much a signal counts."}
        </span>
        <button type="button" disabled={!dirty} onClick={() => setDraft({})} className="h-8 rounded-md px-3 text-sm text-muted-foreground hover:text-foreground disabled:invisible">
          Discard
        </button>
        <button type="button" disabled={!dirty || save.isPending} onClick={() => save.mutate()} className="h-8 rounded-md bg-primary px-3.5 text-sm font-medium text-primary-foreground disabled:opacity-40">
          Save weights
        </button>
      </div>
    </div>
  );
}

export default function SettingsPage() {
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api<Schemas["SettingsOut"]>("/api/settings") });
  const health = useQuery({ queryKey: ["health"], queryFn: () => api<Schemas["AdapterHealth"][]>("/api/adapters/health") });
  const weights = useQuery({ queryKey: ["weights"], queryFn: () => api<Weights>("/api/settings/weights") });
  const test = useMutation({ mutationFn: (channel: string) => api<{ detail: string }>("/api/settings/notify-test", { method: "POST", body: JSON.stringify({ channel }) }) });
  const s = settings.data;

  return (
    <>
      <AppHeader />
      <main className="mx-auto max-w-5xl animate-rise space-y-5 px-4 pb-24 pt-8 sm:px-6">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Settings</h1>
          <p className="mt-1.5 text-sm text-muted-foreground">
            Keys and channels are read from the <Env>.env</Env> file at the repo root. Edit it and restart the API to change them.
          </p>
        </div>
        {settings.isError && (
          <p className="rounded-lg border border-risk/40 bg-risk/8 px-3 py-2 text-sm" role="alert">
            The Sift API is not answering: {settings.error.message}
          </p>
        )}

        <Card title="Marketplaces" hint={s?.adapter_mode === "mock" ? "Running on demo data (ADAPTER_MODE=mock). Set ADAPTER_MODE=live in .env to search the real marketplaces." : "Searching the real marketplaces."}>
          <ul className="divide-y divide-border">
            {(health.data ?? []).map((h) => (
              <li key={h.platform} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-2.5">
                <span className="w-40 shrink-0 text-sm font-medium">{PLATFORM_LABEL[h.platform] ?? h.platform}</span>
                <span className={cn("w-24 shrink-0 text-sm", STATUS[h.status].cls)}>{STATUS[h.status].label}</span>
                <span className="min-w-0 flex-1 text-[13px] leading-relaxed text-muted-foreground">
                  {h.detail}
                  {h.mock && " (demo data)"}
                </span>
              </li>
            ))}
            {health.isLoading && <li className="py-2.5 text-sm text-muted-foreground">Checking each marketplace.</li>}
          </ul>
          {s && (
            <div className="mt-4 rounded-lg bg-muted/50 px-3.5 py-3 text-[13px] leading-relaxed">
              <p className="font-medium text-foreground">Facebook login: {s.fb_profile_exists ? "a saved browser profile exists" : "not logged in yet"}</p>
              <p className="mt-1 text-muted-foreground">
                Facebook Marketplace needs a logged-in browser. Run <Env>make fb-login</Env>, sign in by hand in the window that opens, then close it. The session is kept in <Env>{s.fb_profile_dir}</Env>. If Facebook
                logs you out or shows a checkpoint, this adapter reports Degraded here; run the command again. Sift never tries to get around a CAPTCHA or a block.
              </p>
            </div>
          )}
        </Card>

        {s && (
          <Card title="Keys and AI">
            <ul className="divide-y divide-border">
              <Line label="eBay API keys" ok={s.ebay_keys_set}>
                {s.ebay_keys_set ? "Client ID and secret are set." : <>Set <Env>EBAY_CLIENT_ID</Env> and <Env>EBAY_CLIENT_SECRET</Env> (free, from developer.ebay.com, Production keyset).</>}
              </Line>
              <Line label="AI provider" ok={s.llm_provider === "none" ? null : s.llm_enabled}>
                {s.llm_provider === "none" ? (
                  "Off. Parsing uses the built-in rules and listings get no written summary. Everything else works."
                ) : (
                  <>
                    {s.llm_provider === "anthropic" ? "Anthropic API" : "Local endpoint"}. Parsing with <Env>{s.llm_fast_model}</Env>, listing reviews with <Env>{s.llm_strong_model}</Env>
                    {s.llm_vision ? ", photos included" : ", photos not sent"}.{s.llm_provider === "anthropic" && !s.anthropic_key_set && " ANTHROPIC_API_KEY is missing."}
                  </>
                )}
              </Line>
              {s.llm_last_error && (
                <Line label="Last AI error" ok={false}>
                  {s.llm_last_error}
                </Line>
              )}
              <Line label="Default area" ok>
                {s.default_radius_miles} miles around {s.default_location}
              </Line>
            </ul>
          </Card>
        )}

        {s && (
          <Card title="Notifications" hint="Where watchlists send new matches. Pick the channels per watchlist on the Watchlists page.">
            <ul className="divide-y divide-border">
              {[
                { id: "ntfy", label: "ntfy", env: "NTFY_URL" },
                { id: "discord", label: "Discord webhook", env: "DISCORD_WEBHOOK_URL" },
                { id: "email", label: "Email (SMTP)", env: "SMTP_HOST, SMTP_TO" },
              ].map((c) => {
                const on = s.notify_channels.includes(c.id);
                return (
                  <li key={c.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5">
                    <span className="w-40 shrink-0 text-sm font-medium">{c.label}</span>
                    <span className={cn("w-24 shrink-0 text-sm", on ? "text-trusted" : "text-muted-foreground")}>{on ? "Ready" : "Not set up"}</span>
                    <span className="min-w-0 flex-1 text-[13px] text-muted-foreground">
                      {on ? "Configured." : <>Set <Env>{c.env}</Env> in .env.</>}
                    </span>
                    {on && (
                      <button type="button" onClick={() => test.mutate(c.id)} disabled={test.isPending} className="h-8 rounded-md border border-border px-2.5 text-sm hover:border-foreground/30">
                        Send a test
                      </button>
                    )}
                  </li>
                );
              })}
            </ul>
            {test.isSuccess && <p className="mt-2 text-sm text-trusted">{test.data.detail}</p>}
            {test.isError && <p className="mt-2 text-sm text-risk">Test failed: {test.error.message}</p>}
          </Card>
        )}

        <Card title="Risk weights">{weights.data ? <WeightsEditor data={weights.data} /> : <p className="text-sm text-muted-foreground">{weights.isError ? weights.error.message : "Loading weights."}</p>}</Card>
      </main>
    </>
  );
}
