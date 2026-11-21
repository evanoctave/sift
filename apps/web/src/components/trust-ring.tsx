import type { RiskReport } from "@/lib/api";
import { LEVEL } from "@/lib/format";
import { cn } from "@/lib/utils";

const START = 135; // degrees; the dial sweeps 270° clockwise from bottom-left to bottom-right
const SWEEP = 270;

function polar(cx: number, cy: number, r: number, deg: number) {
  const rad = (deg * Math.PI) / 180;
  return [cx + r * Math.cos(rad), cy + r * Math.sin(rad)] as const;
}

function arc(cx: number, cy: number, r: number, from: number, to: number) {
  const [x1, y1] = polar(cx, cy, r, from);
  const [x2, y2] = polar(cx, cy, r, to);
  return `M ${x1.toFixed(2)} ${y1.toFixed(2)} A ${r} ${r} 0 ${to - from > 180 ? 1 : 0} 1 ${x2.toFixed(2)} ${y2.toFixed(2)}`;
}

/** The trust score as an instrument dial: a 270° arc with a tick every 10 points. */
export function TrustRing({ risk, size = 56, className }: { risk?: RiskReport | null; size?: number; className?: string }) {
  const c = size / 2;
  const stroke = Math.max(3, size / 14);
  const r = c - stroke / 2 - size * 0.09;
  const level = risk ? LEVEL[risk.level] : null;
  const score = risk?.trust_score ?? 0;
  const ticks = Array.from({ length: 11 }, (_, i) => START + (SWEEP * i) / 10);
  return (
    <div
      role="img"
      aria-label={risk ? `Trust score ${score} out of 100, ${level!.label}` : "Trust score pending"}
      className={cn("relative shrink-0 rounded-full bg-background/90 backdrop-blur-sm", className)}
      style={{ width: size, height: size }}
    >
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden>
        {ticks.map((deg, i) => {
          const [x1, y1] = polar(c, c, c - 1, deg);
          const [x2, y2] = polar(c, c, c - size * 0.07, deg);
          return <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} stroke="var(--muted-foreground)" strokeWidth={i % 5 ? 0.75 : 1.25} opacity={i % 5 ? 0.5 : 0.9} />;
        })}
        <path d={arc(c, c, r, START, START + SWEEP)} fill="none" stroke="var(--border)" strokeWidth={stroke} strokeLinecap="round" />
        {risk ? (
          score > 0 && (
            <path
              d={arc(c, c, r, START, START + Math.max(SWEEP * (score / 100), 1))}
              fill="none"
              stroke={level!.stroke}
              strokeWidth={stroke}
              strokeLinecap="round"
              style={{ transition: "d 400ms ease-out" }}
            />
          )
        ) : (
          <path
            d={arc(c, c, r, START, START + SWEEP)}
            fill="none"
            stroke="var(--muted-foreground)"
            strokeWidth={stroke}
            strokeDasharray="2 7"
            strokeLinecap="round"
            className="animate-pulse"
          />
        )}
      </svg>
      <span
        className={cn("num absolute inset-0 grid place-items-center font-medium", level?.text ?? "text-muted-foreground")}
        style={{ fontSize: size * 0.32 }}
      >
        {risk ? score : "··"}
      </span>
    </div>
  );
}
