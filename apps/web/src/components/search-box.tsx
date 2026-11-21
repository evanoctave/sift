"use client";

import { useQuery } from "@tanstack/react-query";
import { Command } from "cmdk";
import { CornerDownLeft, History, Loader2, Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, type Schemas } from "@/lib/api";
import { cn } from "@/lib/utils";

export const EXAMPLES = [
  "rtx 3090 under $700 within 30 miles, no mining cards",
  'macbook pro m3 14" 18gb under 1200 local pickup only',
  "ps5 disc edition under $300, sealed",
];

/** The command-style search input. Suggestions (examples, recent searches) open under it on focus. */
export function SearchBox({ initial = "", compact, busy, autoFocus, onSubmit }: { initial?: string; compact?: boolean; busy?: boolean; autoFocus?: boolean; onSubmit: (text: string) => void }) {
  const [text, setText] = useState(initial);
  const [open, setOpen] = useState(false);
  const [example, setExample] = useState(0);
  const navigated = useRef(false);
  const input = useRef<HTMLInputElement>(null);
  const recent = useQuery({ queryKey: ["searches"], queryFn: () => api<Schemas["RecentSearch"][]>("/api/searches") });

  useEffect(() => setText(initial), [initial]);
  useEffect(() => {
    if (compact) return; // the placeholder only cycles on the home screen
    const t = setInterval(() => setExample((i) => (i + 1) % EXAMPLES.length), 3500);
    return () => clearInterval(t);
  }, [compact]);

  function run(value: string) {
    const v = value.trim();
    if (!v) return;
    setText(v);
    setOpen(false);
    input.current?.blur();
    onSubmit(v);
  }

  const recents = (recent.data ?? []).filter((r) => r.text.toLowerCase().includes(text.toLowerCase()) && r.text !== text).slice(0, 4);
  const examples = text ? [] : EXAMPLES;
  const hasList = open && (recents.length > 0 || examples.length > 0);
  const item = "flex cursor-pointer items-center gap-2.5 rounded-md px-2.5 py-2 text-sm text-muted-foreground data-[selected=true]:bg-muted data-[selected=true]:text-foreground";

  return (
    <Command shouldFilter={false} loop label="What are you hunting for?" className="relative w-full" onKeyDown={(e) => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") navigated.current = true;
      if (e.key === "Escape") setOpen(false);
    }}>
      <div
        className={cn(
          "flex items-center gap-2.5 border border-input bg-card transition-[border-color,box-shadow] focus-within:border-ring focus-within:shadow-[0_0_0_3px_color-mix(in_oklab,var(--ring)_22%,transparent)]",
          compact ? "h-9 rounded-lg px-3" : "h-16 rounded-xl px-5",
        )}
      >
        {busy ? <Loader2 className="size-4 shrink-0 animate-spin text-muted-foreground" aria-hidden /> : <Search className={cn("shrink-0 text-muted-foreground", compact ? "size-4" : "size-5")} aria-hidden />}
        <Command.Input
          ref={input}
          id="sift-search"
          value={text}
          onValueChange={(v) => {
            setText(v);
            navigated.current = false;
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 120)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !navigated.current) {
              e.preventDefault(); // Enter runs what was typed unless a suggestion was picked with the arrows
              run(text);
            }
          }}
          autoFocus={autoFocus}
          autoComplete="off"
          spellCheck={false}
          aria-label="What are you hunting for?"
          placeholder={compact ? "Search again…" : EXAMPLES[example]}
          className={cn("min-w-0 flex-1 bg-transparent outline-none placeholder:text-muted-foreground/70", compact ? "text-sm" : "text-lg")}
        />
        {!compact && (
          <button
            type="button"
            onClick={() => run(text)}
            disabled={!text.trim()}
            className="flex h-9 shrink-0 items-center gap-1.5 rounded-lg bg-primary px-3.5 text-sm font-medium text-primary-foreground transition-opacity hover:opacity-90 disabled:opacity-40"
          >
            Search
            <CornerDownLeft className="size-3.5" aria-hidden />
          </button>
        )}
        <kbd className={cn("num shrink-0 rounded border border-border px-1.5 py-0.5 text-[11px] text-muted-foreground max-sm:hidden", !compact && "hidden")}>
          Ctrl K
        </kbd>
      </div>
      <Command.List
        className={cn(
          "absolute inset-x-0 top-full z-40 mt-2 max-h-80 overflow-auto rounded-xl border border-border bg-popover p-1.5 shadow-xl",
          !hasList && "hidden",
        )}
      >
        {recents.length > 0 && (
          <Command.Group heading="Recent" className="[&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-xs [&_[cmdk-group-heading]]:text-muted-foreground">
            {recents.map((r) => (
              <Command.Item key={r.id} value={`recent ${r.text}`} onSelect={() => run(r.text)} className={item}>
                <History className="size-3.5 shrink-0" aria-hidden />
                <span className="truncate">{r.text}</span>
              </Command.Item>
            ))}
          </Command.Group>
        )}
        {examples.length > 0 && (
          <Command.Group heading="Try" className="[&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-xs [&_[cmdk-group-heading]]:text-muted-foreground">
            {examples.map((e) => (
              <Command.Item key={e} value={`example ${e}`} onSelect={() => run(e)} className={item}>
                <Search className="size-3.5 shrink-0" aria-hidden />
                <span className="truncate">{e}</span>
              </Command.Item>
            ))}
          </Command.Group>
        )}
      </Command.List>
    </Command>
  );
}
