"use client";

import { BarChart3, Table2 } from "lucide-react";
import { useMemo, useState } from "react";
import { formatDay, formatNumber } from "@/lib/format";
import type { InflowDay } from "@/lib/types";
import { cn } from "./ui";

/** Fixed colour per source (follows the entity, never its rank). */
const SOURCE_COLORS: Record<string, string> = {
  "Map discovery": "var(--chart-src-1)",
  "Google Maps": "var(--chart-src-2)",
  "Imported lists": "var(--chart-src-3)",
  "Inbound enquiries": "var(--chart-src-4)",
};

const PLOT_HEIGHT = 160;

function niceMax(value: number) {
  if (value <= 4) return 4;
  const magnitude = 10 ** Math.floor(Math.log10(value));
  const step = [1, 2, 2.5, 5, 10].find((s) => s * magnitude >= value) ?? 10;
  return step * magnitude;
}

const num = (d: InflowDay, key: string) => Number(d[key] ?? 0);

/** Daily totals stacked by series (lead sources, website channels, ...). */
export function TrafficChart({
  series,
  days,
  colors = SOURCE_COLORS,
  unit = "new leads",
}: {
  series: string[];
  days: InflowDay[];
  colors?: Record<string, string>;
  unit?: string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const [asTable, setAsTable] = useState(false);

  const totals = useMemo(
    () => Object.fromEntries(series.map((s) => [s, days.reduce((sum, d) => sum + num(d, s), 0)])),
    [series, days],
  );
  const dayTotal = (d: InflowDay) => series.reduce((sum, s) => sum + num(d, s), 0);
  const max = niceMax(Math.max(0, ...days.map(dayTotal)));
  const ticks = [0, max / 2, max];
  const active = hover !== null ? days[hover] : undefined;
  const grand = Object.values(totals).reduce((a, b) => a + b, 0);

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs" aria-label="Legend">
          {series.map((s) => (
            <li key={s} className="flex items-center gap-1.5 text-muted">
              <span className="size-2.5 rounded-[3px]" style={{ background: colors[s] }} />
              {s}
              <b className="text-fg tabular-nums">{formatNumber(totals[s] ?? 0)}</b>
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
        <div className="max-h-72 overflow-auto rounded-xl border border-border">
          <table className="w-full text-left text-sm">
            <thead className="sticky top-0 bg-surface-2 text-[11px] font-bold tracking-wider text-muted uppercase">
              <tr>
                <th className="px-3 py-2">Day</th>
                {series.map((s) => (
                  <th key={s} className="px-3 py-2 text-right">
                    {s}
                  </th>
                ))}
                <th className="px-3 py-2 text-right">Total</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border tabular-nums">
              {[...days].reverse().map((d) => (
                <tr key={d.day}>
                  <td className="px-3 py-1.5">{formatDay(d.day)}</td>
                  {series.map((s) => (
                    <td key={s} className="px-3 py-1.5 text-right">
                      {formatNumber(num(d, s))}
                    </td>
                  ))}
                  <td className="px-3 py-1.5 text-right font-semibold">{formatNumber(dayTotal(d))}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="grid grid-cols-[auto_1fr] gap-x-2">
          <div className="relative text-right text-[10px] text-muted tabular-nums" style={{ height: PLOT_HEIGHT }}>
            {ticks.map((t) => (
              <span key={t} className="absolute right-0" style={{ bottom: `${(t / max) * 100}%`, transform: "translateY(50%)" }}>
                {formatNumber(t)}
              </span>
            ))}
          </div>
          <div
            className="relative"
            style={{ height: PLOT_HEIGHT }}
            role="img"
            aria-label={`${formatNumber(grand)} ${unit} in the last ${days.length} days`}
            onPointerLeave={() => setHover(null)}
          >
            {ticks.map((t) => (
              <span key={t} className="absolute inset-x-0 h-px bg-chart-grid" style={{ bottom: `${(t / max) * 100}%` }} />
            ))}
            <div className="absolute inset-0 flex gap-[2px]">
              {days.map((d, i) => {
                const total = dayTotal(d);
                return (
                  <button
                    key={d.day}
                    type="button"
                    aria-label={`${formatDay(d.day)}: ${formatNumber(total)} ${unit}`}
                    onPointerEnter={() => setHover(i)}
                    onFocus={() => setHover(i)}
                    onBlur={() => setHover(null)}
                    className={cn("flex h-full flex-1 flex-col-reverse items-center rounded-sm outline-none", hover === i && "bg-surface-2/70")}
                  >
                    {/* stacked from the baseline; 2px surface gap between segments; rounded top only */}
                    {series.map((s, si) => {
                      const v = num(d, s);
                      if (!v) return null;
                      const isTop = series.slice(si + 1).every((later) => !num(d, later));
                      return (
                        <span
                          key={s}
                          className={cn("w-full max-w-[14px] transition-[height] duration-500", isTop && "rounded-t-[4px]", hover !== null && hover !== i && "opacity-60")}
                          style={{
                            height: `${Math.max(2, (v / max) * 100)}%`,
                            background: colors[s],
                            marginTop: isTop ? 0 : 2,
                          }}
                        />
                      );
                    })}
                  </button>
                );
              })}
            </div>

            {active && hover !== null && (
              <div
                className="pointer-events-none absolute top-0 z-10 min-w-44 rounded-xl border border-border bg-surface px-3 py-2 text-xs shadow-lg"
                style={{ left: `${((hover + 0.5) / days.length) * 100}%`, transform: `translateX(${hover > days.length / 2 ? "calc(-100% - 8px)" : "8px"})` }}
              >
                <p className="mb-1 font-semibold text-muted">{formatDay(active.day)}</p>
                {series.map((s) => (
                  <p key={s} className="flex items-center gap-2">
                    <span className="size-2 rounded-[2px]" style={{ background: colors[s] }} />
                    <span className="text-muted">{s}</span>
                    <b className="ml-auto tabular-nums">{formatNumber(num(active, s))}</b>
                  </p>
                ))}
                <p className="mt-1 flex border-t border-border pt-1 font-semibold">
                  Total <span className="ml-auto tabular-nums">{formatNumber(dayTotal(active))}</span>
                </p>
              </div>
            )}
          </div>
          <span />
          <div className="mt-1 flex justify-between text-[10px] text-muted">
            <span>{days[0] && formatDay(days[0].day)}</span>
            <span>{days.at(-1) && formatDay(days.at(-1)!.day)}</span>
          </div>
        </div>
      )}
    </div>
  );
}
