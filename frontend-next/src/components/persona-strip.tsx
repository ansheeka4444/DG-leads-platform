"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { usePersonas } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { PersonaThumb } from "./persona-table";
import { cn } from "./ui";

/** Every persona with leads, as picture cards (Start here first): the first thing on the Overview. */
export function PersonaStrip() {
  const personas = usePersonas();
  const rank = { "Start here": 0, Later: 1, Caution: 2 } as Record<string, number>;
  const items = [...(personas.data?.items ?? [])]
    .filter((p) => (p.stats?.total ?? 0) > 0)
    .sort((a, b) => (rank[a.priority] ?? 3) - (rank[b.priority] ?? 3) || (b.stats?.total ?? 0) - (a.stats?.total ?? 0));

  return (
    <section className="card p-5">
      <div className="mb-4 flex flex-wrap items-end justify-between gap-2">
        <div>
          <h2 className="font-display text-base font-bold">Leads by persona</h2>
          <p className="text-xs text-muted">
            Every lead gets its persona&apos;s email, WhatsApp text and banner. ★ = Start-here persona. Click one to see its leads.
          </p>
        </div>
        <Link href="/personas/" className="inline-flex items-center gap-1 text-xs font-semibold text-brand hover:underline">
          All 17 personas <ArrowRight size={13} />
        </Link>
      </div>
      {personas.isPending ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          {Array.from({ length: 5 }, (_, i) => (
            <div key={i} className="skeleton h-40" />
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          {items.map((p) => (
            <Link
              key={p.key}
              href={`/leads/?persona=${p.key}&show=all`}
              className={cn(
                "group overflow-hidden rounded-xl border border-border transition hover:-translate-y-0.5 hover:border-brand",
                p.priority === "Start here" && "border-brand/40",
              )}
            >
              <PersonaThumb persona={p.key} label={p.label} className="aspect-[5/3] w-full rounded-none border-0" />
              <div className="p-2.5">
                <div className="flex items-center gap-1 text-sm font-bold group-hover:text-brand">
                  {p.label}
                  {p.priority === "Start here" && <span className="text-brand">★</span>}
                </div>
                <div className="truncate text-[11px] text-muted italic">“{p.headline}”</div>
                <div className="mt-1.5 flex justify-between text-[11px]">
                  <span>
                    <b className="tabular-nums">{formatNumber(p.stats?.total ?? 0)}</b> leads
                  </span>
                  <span className="text-muted">
                    <b className="tabular-nums text-fg">{formatNumber(p.stats?.to_approach ?? 0)}</b> to approach
                  </span>
                </div>
              </div>
            </Link>
          ))}
        </div>
      )}
    </section>
  );
}
