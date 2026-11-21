import { AlertTriangle, Check, Loader2 } from "lucide-react";
import type { PlatformState } from "@/hooks/use-search";
import { PLATFORM_LABEL } from "@/lib/format";
import { cn } from "@/lib/utils";

/** One pill per platform: a live count while scanning, the final count, or "degraded" with the reason. */
export function PlatformPills({ platforms }: { platforms: Record<string, PlatformState> }) {
  return (
    <ul className="flex flex-wrap items-center gap-2" aria-label="Platform progress" aria-live="polite">
      {Object.entries(platforms).map(([name, p]) => (
        <li
          key={name}
          title={p.message ?? undefined}
          className={cn(
            "flex h-7 items-center gap-1.5 rounded-full border px-2.5 text-[13px]",
            p.status === "error" ? "border-caution/50 bg-caution/10 text-caution" : "border-border text-muted-foreground",
          )}
        >
          {p.status === "scanning" && <Loader2 className="size-3 animate-spin" aria-hidden />}
          {p.status === "done" && <Check className="size-3 text-trusted" aria-hidden />}
          {p.status === "error" && <AlertTriangle className="size-3" aria-hidden />}
          <span className="font-medium text-foreground">{PLATFORM_LABEL[name] ?? name}</span>
          {p.status === "error" ? (
            <span>degraded{p.count > 0 && <span className="num"> ({p.count})</span>}</span>
          ) : (
            <span className="num">{p.status === "scanning" && p.count === 0 ? "scanning" : p.count}</span>
          )}
          {p.mock && <span className="rounded bg-muted px-1 text-[11px]">demo data</span>}
        </li>
      ))}
    </ul>
  );
}

export function degradedMessages(platforms: Record<string, PlatformState>): { name: string; message: string }[] {
  return Object.entries(platforms)
    .filter(([, p]) => p.status === "error")
    .map(([name, p]) => ({ name: PLATFORM_LABEL[name] ?? name, message: p.message ?? "no details" }));
}
