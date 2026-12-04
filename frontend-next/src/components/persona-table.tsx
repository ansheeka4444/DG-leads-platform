"use client";

import Link from "next/link";
import { apiUrl } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import type { PersonaStats } from "@/lib/types";
import { cn } from "./ui";

/** The persona's Communication Kit banner (the same image its emails and WhatsApps carry). */
export function PersonaThumb({ persona, label, className }: { persona: string; label: string; className?: string }) {
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={apiUrl(`/outreach/banner/${persona}`)}
      alt={label}
      loading="lazy"
      className={cn("shrink-0 rounded-md border border-border object-cover", className ?? "h-10 w-14")}
    />
  );
}

export const personaLeadsHref = (key: string, stage = "TO_APPROACH") =>
  `/leads/?persona=${key}${stage === "TO_APPROACH" ? "" : `&stage=${stage}`}&show=all`;

const num = (n: number, href?: string) =>
  href && n > 0 ? (
    <Link href={href} className="font-semibold hover:text-brand hover:underline">
      {formatNumber(n)}
    </Link>
  ) : (
    <span className={n ? "" : "text-muted"}>{formatNumber(n)}</span>
  );

/**
 * Funnel + approach per persona: how many leads each persona has, how many are
 * still to approach, how they were approached (email / WhatsApp), replies.
 */
export function PersonaFunnelTable({ rows, hideEmpty = false }: { rows: PersonaStats[]; hideEmpty?: boolean }) {
  const shown = hideEmpty ? rows.filter((r) => r.total > 0) : rows;
  return (
    <div className="max-h-[560px] overflow-auto">
      <table className="w-full min-w-[900px] text-left text-sm">
        <thead className="sticky top-0 z-10 bg-surface-2 text-[11px] font-bold tracking-wider text-muted uppercase">
          <tr>
            <th className="px-3 py-2">Persona</th>
            <th className="px-3 py-2 text-right">Leads</th>
            <th className="px-3 py-2 text-right">Hot</th>
            <th className="px-3 py-2 text-right">To approach</th>
            <th className="px-3 py-2 text-right">Approached</th>
            <th className="px-3 py-2 text-right">Email / WhatsApp</th>
            <th className="px-3 py-2 text-right">Replied</th>
            <th className="px-3 py-2 text-right">Interested</th>
            <th className="px-3 py-2">Reply rate</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border tabular-nums">
          {shown.map((r) => (
            <tr key={r.key} className={cn("hover:bg-surface-2/60", r.total === 0 && "opacity-60")}>
              <td className="px-3 py-2">
                <Link href={personaLeadsHref(r.key)} className="group flex items-center gap-2.5">
                  <PersonaThumb persona={r.key} label={r.label} />
                  <span className="min-w-0">
                    <span className="flex items-center gap-1 font-semibold group-hover:text-brand group-hover:underline">
                      {r.num}. {r.label}
                      {r.priority === "Start here" && <span className="text-brand" title="Start-here persona">★</span>}
                      {r.priority === "Caution" && <span className="text-[10px] font-bold text-warm">CAUTION</span>}
                    </span>
                    <span className="block max-w-[260px] truncate text-[11px] text-muted italic">“{r.headline}”</span>
                  </span>
                </Link>
              </td>
              <td className="px-3 py-2 text-right">{num(r.total, `/leads/?persona=${r.key}&stage=all&show=all`)}</td>
              <td className="px-3 py-2 text-right">{num(r.hot, `/leads/?persona=${r.key}&tier=HIGH`)}</td>
              <td className="px-3 py-2 text-right">{num(r.to_approach, personaLeadsHref(r.key))}</td>
              <td className="px-3 py-2 text-right">{num(r.contacted, personaLeadsHref(r.key, "APPROACHED"))}</td>
              <td className="px-3 py-2 text-right text-xs text-muted">
                {formatNumber(r.approached_by.EMAIL ?? 0)} / {formatNumber(r.approached_by.WHATSAPP ?? 0)}
              </td>
              <td className="px-3 py-2 text-right">{num(r.replied, personaLeadsHref(r.key, "REVERTED"))}</td>
              <td className="px-3 py-2 text-right">{num(r.interested)}</td>
              <td className="px-3 py-2">
                {r.contacted ? (
                  <span className="inline-flex items-center gap-2">
                    <span className="h-1.5 w-14 overflow-hidden rounded-full bg-surface-2">
                      <span className="block h-full rounded-full bg-chart-response" style={{ width: `${Math.min(100, r.reply_rate)}%` }} />
                    </span>
                    <span className="w-10 text-right">{r.reply_rate}%</span>
                  </span>
                ) : (
                  <span className="text-xs text-muted">not approached</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
