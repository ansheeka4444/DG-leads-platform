"use client";

import { Mail, MessageCircle, PenLine, Users } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { PersonaThumb, personaLeadsHref } from "@/components/persona-table";
import { cn, EmptyState, PageHeader } from "@/components/ui";
import { usePersonas } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import type { PersonaInfo } from "@/lib/types";

const PRIORITY_STYLE: Record<string, string> = {
  "Start here": "bg-brand text-white dark:text-bg",
  Later: "bg-surface-2 text-muted",
  Caution: "bg-warm text-black",
};

function Stat({ label, value, href }: { label: string; value: number; href?: string }) {
  const inner = (
    <>
      <span className="block font-display text-lg font-extrabold tabular-nums">{formatNumber(value)}</span>
      <span className="text-[10.5px] text-muted">{label}</span>
    </>
  );
  return href && value > 0 ? (
    <Link href={href} className="rounded-lg bg-surface-2 px-2 py-1.5 text-center hover:text-brand">
      {inner}
    </Link>
  ) : (
    <div className="rounded-lg bg-surface-2 px-2 py-1.5 text-center">{inner}</div>
  );
}

function PersonaCard({ p }: { p: PersonaInfo }) {
  const s = p.stats;
  return (
    <article id={p.key} className="card flex flex-col overflow-hidden">
      <PersonaThumb persona={p.key} label={p.label} className="aspect-[5/3] w-full rounded-none border-0 border-b" />
      <div className="flex flex-1 flex-col gap-3 p-4">
        <div className="flex items-start justify-between gap-2">
          <div>
            <h2 className="font-display text-base font-bold">
              {p.num}. {p.label}
            </h2>
            <p className="text-[11px] text-muted">{p.cluster}</p>
          </div>
          <span className={cn("shrink-0 rounded-full px-2 py-0.5 text-[10.5px] font-bold", PRIORITY_STYLE[p.priority])}>
            {p.priority === "Start here" ? "★ Start here" : p.priority}
          </span>
        </div>
        <p className="font-semibold text-brand italic">“{p.headline}”</p>
        <p className="text-xs text-muted">{p.key_message}</p>
        <p className="text-xs">
          <span className="font-semibold">Hero products: </span>
          {p.hero_products.join(" · ")}
        </p>
        {p.priority === "Caution" && p.watch_outs && <p className="rounded-lg bg-warm/15 px-2 py-1.5 text-[11px]">⚠ {p.watch_outs}</p>}

        <div className="mt-auto grid grid-cols-4 gap-1.5">
          <Stat label="Leads" value={s?.total ?? 0} href={`/leads/?persona=${p.key}&stage=all&show=all`} />
          <Stat label="To approach" value={s?.to_approach ?? 0} href={personaLeadsHref(p.key)} />
          <Stat label="Approached" value={s?.contacted ?? 0} href={personaLeadsHref(p.key, "APPROACHED")} />
          <Stat label="Replied" value={s?.replied ?? 0} href={personaLeadsHref(p.key, "REVERTED")} />
        </div>
        {s && s.contacted > 0 && (
          <p className="flex items-center gap-3 text-[11px] text-muted">
            <span className="inline-flex items-center gap-1">
              <Mail size={12} /> {formatNumber(s.approached_by.EMAIL ?? 0)} emailed
            </span>
            <span className="inline-flex items-center gap-1">
              <MessageCircle size={12} /> {formatNumber(s.approached_by.WHATSAPP ?? 0)} on WhatsApp
            </span>
            <span>· {s.reply_rate}% replied</span>
          </p>
        )}
        <div className="flex gap-2">
          <Link href={personaLeadsHref(p.key)} className={cn("btn-primary flex-1 justify-center", !s?.to_approach && "pointer-events-none opacity-50")}>
            <Users size={15} /> Approach these leads
          </Link>
          <Link href={`/templates/?key=${p.key}`} className="btn-ghost" title="Edit this persona's email, WhatsApp text and banner">
            <PenLine size={15} /> Pitch
          </Link>
        </div>
      </div>
    </article>
  );
}

export default function PersonasPage() {
  const personas = usePersonas();
  const [show, setShow] = useState<"all" | "start" | "leads">("all");
  const rank = { "Start here": 0, Later: 1, Caution: 2 } as Record<string, number>;
  const items = [...(personas.data?.items ?? [])]
    .sort((a, b) => (rank[a.priority] ?? 3) - (rank[b.priority] ?? 3) || (b.stats?.total ?? 0) - (a.stats?.total ?? 0))
    .filter((p) => (show === "start" ? p.priority === "Start here" : show === "leads" ? (p.stats?.total ?? 0) > 0 : true));

  return (
    <div>
      <PageHeader
        title="Personas"
        description="Every lead belongs to one of the 17 Communication Kit personas. Each persona gets its own email, WhatsApp text and banner image."
        actions={
          <div className="flex rounded-xl border border-border p-0.5" role="tablist">
            {(
              [
                ["all", "All 17"],
                ["start", "★ Start here"],
                ["leads", "With leads"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={show === key}
                onClick={() => setShow(key)}
                className={cn("rounded-lg px-3 py-1.5 text-xs font-semibold", show === key ? "bg-brand text-white dark:text-bg" : "text-muted hover:text-fg")}
              >
                {label}
              </button>
            ))}
          </div>
        }
      />
      {personas.isPending ? (
        <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 6 }, (_, i) => (
            <div key={i} className="skeleton h-96" />
          ))}
        </div>
      ) : items.length === 0 ? (
        <EmptyState icon={Users} title="No personas to show" />
      ) : (
        <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
          {items.map((p) => (
            <PersonaCard key={p.key} p={p} />
          ))}
        </div>
      )}
    </div>
  );
}
