"use client";

import { Table2, BarChart3 } from "lucide-react";
import { useMemo, useState } from "react";
import { formatDay, formatNumber } from "@/lib/format";
import { cn } from "./ui";

interface Day {
  day: string;
  APPROACH: number;
  RESPONSE: number;
}

const SERIES = [
  { key: "APPROACH", label: "Approaches", color: "bg-chart-approach" },
  { key: "RESPONSE", label: "Responses", color: "bg-chart-response" },
] as const;

const PLOT_HEIGHT = 140;

/** Clean axis maximum: 1, 2, 5 × 10^n at or above the data max. */
function niceMax(value: number) {
  if (value <= 4) return 4;
  const magnitude = 10 ** Math.floor(Math.log10(value));
  const step = [1, 2, 5, 10].find((s) => s * magnitude >= value) ?? 10;
  return step * magnitude;
}

/** Approaches vs responses per day for the last 30 days (grouped columns). */
export function ActivityChart({ days }: { days: Day[] }) {
  const [hover, setHover] = useState<number | null>(null);
  const [asTable, setAsTable] = useState(false);

  const totals = useMemo(
    () => ({
      APPROACH: days.reduce((sum, d) => sum + d.APPROACH, 0),
      RESPONSE: days.reduce((sum, d) => sum + d.RESPONSE, 0),
    }),
    [days],
  );
  const max = niceMax(Math.max(0, ...days.map((d) => Math.max(d.APPROACH, d.RESPONSE))));
  const ticks = [0, max / 2, max];
  const active = hover !== null ? days[hover] : undefined;

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <ul className="flex flex-wrap gap-4 text-xs" aria-label="Legend">
          {SERIES.map((s) => (
            <li key={s.key} className="flex items-center gap-1.5 text-muted">
              <span className={cn("size-2.5 rounded-[3px]", s.color)} />
              {s.label}
              <b className="text-fg">{formatNumber(totals[s.key])}</b>
            </li>
          ))}
        </ul>
        <button
          type="button"
          onClick={() => setAsTable((v) => !v)}
          className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-semibold text-muted hover:bg-surface-2 hover:text-fg"
          aria-pressed={asTable}
        >
          {asTable ? <BarChart3 size={13} /> : <Table2 size={13} />} {asTable ? "Chart" : "Table"}
        </button>
      </div>

      {asTable ? (
        <div className="max-h-64 overflow-auto rounded-xl border border-border">
          <table className="w-full text-left text-sm">
            <thead className="sticky top-0 bg-surface-2 text-[11px] font-bold tracking-wider text-muted uppercase">
              <tr>
                <th className="px-3 py-2">Day</th>
                <th className="px-3 py-2 text-right">Approaches</th>
                <th className="px-3 py-2 text-right">Responses</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border tabular-nums">
              {[...days].reverse().map((d) => (
                <tr key={d.day}>
                  <td className="px-3 py-1.5">{formatDay(d.day)}</td>
                  <td className="px-3 py-1.5 text-right">{d.APPROACH}</td>
                  <td className="px-3 py-1.5 text-right">{d.RESPONSE}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="grid grid-cols-[auto_1fr] gap-x-2">
          {/* y-axis */}
          <div className="relative text-right text-[10px] text-muted tabular-nums" style={{ height: PLOT_HEIGHT }}>
            {ticks.map((t) => (
              <span key={t} className="absolute right-0" style={{ bottom: `${(t / max) * 100}%`, transform: "translateY(50%)" }}>
                {formatNumber(t)}
              </span>
            ))}
          </div>

          {/* plot */}
          <div
            className="relative"
            style={{ height: PLOT_HEIGHT }}
            role="img"
            aria-label={`Last 30 days: ${totals.APPROACH} approaches and ${totals.RESPONSE} responses`}
            onPointerLeave={() => setHover(null)}
          >
            {ticks.map((t) => (
              <span key={t} className="absolute inset-x-0 h-px bg-chart-grid" style={{ bottom: `${(t / max) * 100}%` }} />
            ))}
            <div className="absolute inset-0 flex">
              {days.map((d, i) => (
                <button
                  key={d.day}
                  type="button"
                  aria-label={`${formatDay(d.day)}: ${d.APPROACH} approaches, ${d.RESPONSE} responses`}
                  onPointerEnter={() => setHover(i)}
                  onFocus={() => setHover(i)}
                  onBlur={() => setHover(null)}
                  className={cn("flex h-full flex-1 items-end justify-center gap-[2px] rounded-sm outline-none", hover === i && "bg-surface-2/70")}
                >
                  {SERIES.map((s) => (
                    <span
                      key={s.key}
                      className={cn("w-full max-w-[8px] rounded-t-[4px] transition-[height] duration-500", s.color, hover !== null && hover !== i && "opacity-60")}
                      style={{ height: d[s.key] ? `${Math.max(2, (d[s.key] / max) * 100)}%` : 0 }}
                    />
                  ))}
                </button>
              ))}
            </div>

            {active && hover !== null && (
              <div
                className="pointer-events-none absolute top-0 z-10 min-w-36 rounded-xl border border-border bg-surface px-3 py-2 text-xs shadow-lg"
                style={{ left: `${((hover + 0.5) / days.length) * 100}%`, transform: `translateX(${hover > days.length / 2 ? "calc(-100% - 8px)" : "8px"})` }}
              >
                <p className="mb-1 font-semibold text-muted">{formatDay(active.day)}</p>
                {SERIES.map((s) => (
                  <p key={s.key} className="flex items-center gap-2">
                    <span className={cn("h-0.5 w-3 rounded", s.color)} />
                    <b className="tabular-nums">{active[s.key]}</b>
                    <span className="text-muted">{s.label.toLowerCase()}</span>
                  </p>
                ))}
              </div>
            )}
          </div>

          {/* x-axis */}
          <span />
          <div className="mt-1.5 flex justify-between text-[10px] text-muted">
            <span>{formatDay(days[0]?.day)}</span>
            <span>{formatDay(days[Math.floor(days.length / 2)]?.day)}</span>
            <span>Today</span>
          </div>
        </div>
      )}
    </div>
  );
}
