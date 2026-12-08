"use client";

import { AlertTriangle, ArrowRight, ChevronRight } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { useFunnel } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { cn } from "./ui";

interface Stage {
  key: string;
  label: string;
  hint: string;
  count: number;
  href: string;
}

/** What to do when this step is the funnel's biggest drop. */
const FIX: Record<string, { text: string; href: string }> = {
  qualified: { text: "Most leads are not sugar / jaggery buyers: find more bakeries, mithai makers and wholesalers", href: "/discovery/" },
  reachable: { text: "Qualified leads without a phone or email: run the website scan or add contacts", href: "/discovery/" },
  contacted: { text: "Reachable buyers nobody has contacted yet: start with today's first calls", href: "/leads/?next_step=first_call&stage=all&show=all" },
  replied: { text: "Few replies to email: call or WhatsApp the leads that got 2+ emails", href: "/leads/?next_step=call&stage=all&show=all" },
  interested: { text: "Replies are not followed up: answer every reply within a day and mark the outcome", href: "/leads/?next_step=reply&stage=all&show=all" },
  converted: { text: "Interested buyers without an order: send samples / price list and fix a follow-up date", href: "/leads/?stage=REVERTED&outcome=INTERESTED&show=all" },
};

function stageLinks(persona: string) {
  const p = persona ? `&persona=${persona}` : "";
  return {
    discovered: `/leads/?stage=all&show=all${p}`,
    qualified: `/leads/?stage=all&show=all&sort=fit${p}`,
    reachable: `/leads/?stage=all${p}`,
    contacted: `/leads/?stage=APPROACHED&show=all${p}`,
    replied: `/leads/?stage=REVERTED&show=all${p}`,
    interested: `/leads/?stage=REVERTED&outcome=INTERESTED&show=all${p}`,
    converted: `/leads/?stage=REVERTED&outcome=CONVERTED&show=all${p}`,
  } as Record<string, string>;
}

/**
 * The customer funnel at a glance: every stage from a lead found to an order,
 * how many move on to the next stage, and the biggest drop with its fix.
 * Pick a persona to see that persona's own funnel.
 */
export function CustomerFunnel() {
  const report = useFunnel(30);
  const [persona, setPersona] = useState("");
  const r = report.data;
  const links = stageLinks(persona);

  let stages: Stage[] = [];
  if (r && !persona) {
    stages = r.funnel.map((s) => ({ key: s.key, label: s.label, hint: s.hint, count: s.count, href: links[s.key] ?? "/leads/" }));
  } else if (r && persona) {
    const p = r.by_persona?.find((x) => x.key === persona);
    if (p) {
      stages = [
        { key: "discovered", label: "Leads", hint: "Every lead of this persona", count: p.total, href: links.discovered! },
        { key: "reachable", label: "Reachable", hint: "Qualified, with a phone, WhatsApp or email", count: p.reachable, href: links.reachable! },
        { key: "contacted", label: "Contacted", hint: "Emailed, WhatsApped, called or visited", count: p.contacted, href: links.contacted! },
        { key: "replied", label: "Replied", hint: "Wrote or called back", count: p.replied, href: links.replied! },
        { key: "interested", label: "Interested", hint: "Interested or ordered", count: p.interested, href: links.interested! },
        { key: "converted", label: "Converted", hint: "Placed an order", count: p.converted, href: links.converted! },
      ];
    }
  }

  // Biggest drop: the step (after the first) that keeps the smallest share of the one before.
  let leak: { index: number; rate: number } | null = null;
  stages.forEach((s, i) => {
    if (i === 0) return;
    const prev = stages[i - 1]!.count;
    if (!prev) return;
    const rate = (100 * s.count) / prev;
    if (!leak || rate < leak.rate) leak = { index: i, rate };
  });
  const worst = leak as { index: number; rate: number } | null;
  const fix = worst ? FIX[stages[worst.index]!.key] : undefined;

  return (
    <section className="card p-5">
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="font-display text-base font-bold">Customer funnel</h2>
          <p className="text-xs text-muted">From a lead found to an order. Click a stage to open those leads.</p>
        </div>
        <div className="flex items-center gap-2">
          <select aria-label="Funnel for persona" className="field h-8 w-auto py-0 text-xs" value={persona} onChange={(e) => setPersona(e.target.value)}>
            <option value="">All personas</option>
            {(r?.by_persona ?? [])
              .filter((p) => p.total > 0)
              .map((p) => (
                <option key={p.key} value={p.key}>
                  {p.priority === "Start here" ? "★ " : ""}
                  {p.label} · {formatNumber(p.total)}
                </option>
              ))}
          </select>
          <Link href="/funnel/" className="inline-flex items-center gap-1 text-xs font-semibold text-brand hover:underline">
            Full funnel <ArrowRight size={13} />
          </Link>
        </div>
      </div>

      {report.isPending ? (
        <div className="skeleton h-28" />
      ) : (
        <ol className="flex flex-wrap items-stretch gap-1.5 lg:flex-nowrap" aria-label="Customer funnel stages">
          {stages.map((s, i) => {
            const prev = i > 0 ? stages[i - 1]!.count : 0;
            const rate = i > 0 && prev ? Math.round((1000 * s.count) / prev) / 10 : null;
            const isLeak = worst?.index === i;
            return (
              <li key={s.key} className="flex min-w-[8.5rem] flex-1 items-center gap-1.5">
                <Link
                  href={s.href}
                  title={s.hint}
                  className={cn(
                    "group flex h-full flex-1 flex-col rounded-xl border p-3 transition hover:-translate-y-0.5 hover:border-brand",
                    isLeak ? "border-hot bg-hot/5" : "border-border",
                  )}
                >
                  <span className="text-[11px] font-semibold text-muted">
                    {i + 1}. {s.label}
                  </span>
                  <strong className={cn("font-display text-2xl font-extrabold tabular-nums", s.count ? "text-fg" : "text-muted")}>
                    {formatNumber(s.count)}
                  </strong>
                  <span className={cn("text-[11px] tabular-nums", isLeak ? "font-bold text-hot" : "text-muted")}>
                    {rate === null ? "start" : `${rate}% moved on`}
                  </span>
                  <span
                    className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-surface-2"
                    aria-hidden
                  >
                    <span
                      className={cn("block h-full rounded-full", isLeak ? "bg-hot" : "bg-brand")}
                      style={{ width: `${Math.max(2, stages[0]!.count ? (100 * s.count) / stages[0]!.count : 0)}%` }}
                    />
                  </span>
                </Link>
                {i < stages.length - 1 && <ChevronRight size={16} className="hidden shrink-0 text-muted lg:block" />}
              </li>
            );
          })}
        </ol>
      )}

      {worst && fix && (
        <Link
          href={fix.href}
          className="mt-4 flex items-center gap-2 rounded-xl bg-hot/10 px-3 py-2 text-xs hover:bg-hot/15"
        >
          <AlertTriangle size={14} className="shrink-0 text-hot" />
          <span>
            <b>Biggest drop: {stages[worst.index - 1]!.label} → {stages[worst.index]!.label}</b> ({Math.round(worst.rate * 10) / 10}% move on). {fix.text}
          </span>
          <ArrowRight size={14} className="ml-auto shrink-0 text-hot" />
        </Link>
      )}
    </section>
  );
}
