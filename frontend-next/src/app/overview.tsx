"use client";

import { ArrowRight, Building2, Flame, Map as MapIcon, PhoneCall, Rocket, Store, Users } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { useFacets, useJobs, useLeads } from "@/lib/api";
import { formatNumber, humanize, percent, SEGMENT_META } from "@/lib/format";
import type { Segment } from "@/lib/types";
import { JobCard } from "@/components/job-card";
import { PersonaStrip } from "@/components/persona-strip";
import { CustomerFunnel } from "@/components/customer-funnel";
import { NextStepsCard } from "@/components/next-steps";
import { LeadDrawer } from "@/components/lead-drawer";
import { cn, FitMeter, PageHeader, SegmentBadge, StatCard } from "@/components/ui";

function SegmentSplit() {
  const { data } = useFacets({ reachable: "true" });
  const total = data ? data.segments.B2B.total + data.segments.B2C.total : 0;

  return (
    <section className="card p-5">
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h2 className="font-display text-base font-bold">B2B vs B2C</h2>
          <p className="text-xs text-muted">Click a segment to open its leads</p>
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        {(["B2B", "B2C"] as Segment[]).map((segment) => {
          const stats = data?.segments[segment];
          const share = percent(stats?.total ?? 0, total);
          const isB2B = segment === "B2B";
          const Icon = isB2B ? Building2 : Store;
          return (
            <Link
              key={segment}
              href={`/leads/?segment=${segment}`}
              className={cn(
                "group rounded-2xl border border-border p-4 transition hover:-translate-y-0.5",
                isB2B ? "bg-gradient-to-br from-b2b-soft to-surface hover:border-b2b" : "bg-gradient-to-br from-b2c-soft to-surface hover:border-b2c",
              )}
            >
              <div className="flex items-center justify-between">
                <span className={cn("grid size-10 place-items-center rounded-xl text-white dark:text-bg", isB2B ? "bg-b2b" : "bg-b2c")}>
                  <Icon size={18} />
                </span>
                <ArrowRight size={16} className="text-muted transition group-hover:translate-x-1" />
              </div>
              <p className={cn("mt-3 text-[11px] font-extrabold tracking-wider uppercase", isB2B ? "text-b2b" : "text-b2c")}>
                {SEGMENT_META[segment].title} · {SEGMENT_META[segment].subtitle}
              </p>
              {stats ? (
                <strong className="block font-display text-3xl font-extrabold tabular-nums">{formatNumber(stats.total)}</strong>
              ) : (
                <div className="skeleton my-1 h-8 w-24" />
              )}
              <p className="text-xs text-muted">{SEGMENT_META[segment].examples}</p>
              <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-surface-2">
                <div className={cn("h-full rounded-full", isB2B ? "bg-b2b" : "bg-b2c")} style={{ width: `${share}%` }} />
              </div>
              <div className="mt-2 flex flex-wrap gap-x-4 text-xs text-muted">
                <span>
                  <b className="text-fg">{share}%</b> of leads
                </span>
                <span>
                  <b className="text-hot">{formatNumber(stats?.high_fit)}</b> hot
                </span>
                <span>
                  <b className="text-fg">{formatNumber(stats?.with_contact)}</b> reachable
                </span>
              </div>
            </Link>
          );
        })}
      </div>
    </section>
  );
}

function StateLeaderboard() {
  const all = useFacets({ reachable: "true" });
  const hot = useFacets({ tier: "HIGH", reachable: "true" });
  const [showAll, setShowAll] = useState(false);

  const allRows = useMemo(() => {
    const hotByState = new Map((hot.data?.states ?? []).map((s) => [s.name, s.total]));
    return (all.data?.states ?? []).map((s) => ({ ...s, hot: hotByState.get(s.name) ?? 0 }));
  }, [all.data, hot.data]);
  const rows = showAll ? allRows : allRows.slice(0, 10);
  const max = Math.max(1, ...allRows.map((r) => r.total));

  return (
    <section className="card p-5">
      <div className="mb-4 flex items-center justify-between">
        <div>
          <h2 className="font-display text-base font-bold">Leads by state</h2>
          <p className="text-xs text-muted">
            {showAll ? "All" : `Top ${rows.length} of`} {allRows.length} states ·{" "}
            <span className="inline-flex items-center gap-1">
              <span className="size-2 rounded-sm bg-hot" /> hot
            </span>{" "}
            <span className="ml-1 inline-flex items-center gap-1">
              <span className="size-2 rounded-sm bg-brand/35" /> all
            </span>
          </p>
        </div>
        <MapIcon size={18} className="text-muted" />
      </div>
      <ul className="space-y-2.5">
        {all.isPending && Array.from({ length: 6 }, (_, i) => <li key={i} className="skeleton h-7" />)}
        {rows.map((row) => (
          <li key={row.name}>
            <Link href={`/leads/?state=${encodeURIComponent(row.name)}&sort=fit`} className="group grid grid-cols-[minmax(0,8.5rem)_1fr_auto] items-center gap-3 text-sm">
              <span className="truncate font-medium group-hover:text-brand">{row.name}</span>
              <span className="relative h-5 overflow-hidden rounded-md bg-surface-2">
                <span className="absolute inset-y-0 left-0 rounded-md bg-brand/35" style={{ width: `${(row.total / max) * 100}%` }} />
                <span className="absolute inset-y-0 left-0 rounded-md bg-hot" style={{ width: `${(row.hot / max) * 100}%` }} />
              </span>
              <span className="w-24 text-right text-xs tabular-nums">
                <b className="text-hot">{formatNumber(row.hot)}</b> <span className="text-muted">/ {formatNumber(row.total)}</span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
      {allRows.length > 10 && (
        <button type="button" onClick={() => setShowAll((v) => !v)} className="mt-4 text-xs font-semibold text-brand hover:underline">
          {showAll ? "Show top 10" : `Show all ${allRows.length} states`}
        </button>
      )}
    </section>
  );
}

function HotSpotlight({ onOpen }: { onOpen: (id: number) => void }) {
  const { data, isPending } = useLeads({ tier: "HIGH", has_contact: "true" }, 1, 6, "fit");
  return (
    <section className="card p-5">
      <div className="mb-4 flex items-center justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 font-display text-base font-bold">
            <Flame size={17} className="text-hot" /> Hot & reachable
          </h2>
          <p className="text-xs text-muted">Best buyers to contact today</p>
        </div>
        <Link href="/leads/?tier=HIGH&contact=1" className="inline-flex items-center gap-1 text-xs font-semibold text-brand hover:underline">
          View all <ArrowRight size={13} />
        </Link>
      </div>
      <ul className="divide-y divide-border">
        {isPending && Array.from({ length: 4 }, (_, i) => <li key={i} className="skeleton my-2 h-12" />)}
        {data?.items.length === 0 && <li className="py-6 text-center text-sm text-muted">No hot leads with contact details yet.</li>}
        {data?.items.map((lead) => (
          <li key={lead.id}>
            <button type="button" onClick={() => onOpen(lead.id)} className="flex w-full items-center gap-3 py-3 text-left hover:text-brand">
              <div className="min-w-0 flex-1">
                <strong className="block truncate text-sm">{lead.business_name}</strong>
                <span className="flex items-center gap-2 text-xs text-muted">
                  <SegmentBadge segment={lead.segment} />
                  <span className="truncate">
                    {humanize(lead.category)} · {lead.city_name}, {lead.state_name}
                  </span>
                </span>
              </div>
              <div className="hidden sm:block">
                <FitMeter score={lead.buyer_fit_score} tier={lead.buyer_fit_tier} />
              </div>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function Overview() {
  const facets = useFacets({ reachable: "true" });
  const everything = useFacets();
  const jobs = useJobs(3);
  const [openLead, setOpenLead] = useState<number | null>(null);

  const s = facets.data?.segments;
  const total = s ? s.B2B.total + s.B2C.total : 0;
  const hot = s ? s.B2B.high_fit + s.B2C.high_fit : 0;
  const direct = s ? s.B2B.with_contact + s.B2C.with_contact : 0;
  const whatsapp = s ? s.B2B.with_whatsapp + s.B2C.with_whatsapp : 0;
  const inDatabase = everything.data ? everything.data.segments.B2B.total + everything.data.segments.B2C.total : 0;
  const latestJob = jobs.data?.items[0];

  return (
    <>
      <PageHeader
        title="Overview"
        description="Your Dhampur Green buyer pipeline across India."
        actions={
          <>
            <Link href="/leads/?tier=HIGH" className="btn-ghost">
              <Flame size={15} className="text-hot" /> Hot leads
            </Link>
            <Link href="/discovery/" className="btn-primary">
              <Rocket size={15} /> Find more leads
            </Link>
          </>
        }
      />

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard
          label="Approachable leads"
          value={formatNumber(total)}
          hint={`Phone, WhatsApp, email or website · of ${formatNumber(inDatabase)} found`}
          icon={Users}
          loading={facets.isPending}
        />
        <StatCard label="Hot & approachable" value={formatNumber(hot)} hint={`${percent(hot, total)}% · buyer fit ≥ 70`} icon={Flame} tone="hot" loading={facets.isPending} />
        <StatCard
          label="WhatsApp-ready"
          value={formatNumber(whatsapp)}
          hint={`${formatNumber(direct)} with direct phone or email`}
          icon={PhoneCall}
          tone="b2b"
          loading={facets.isPending}
        />
        <StatCard
          label="Coverage"
          value={`${facets.data?.states.length ?? 0} states`}
          hint={`${formatNumber(facets.data?.cities.length)} cities`}
          icon={MapIcon}
          tone="b2c"
          loading={facets.isPending}
        />
      </div>

      <div className="mt-5">
        <CustomerFunnel />
      </div>

      <div className="mt-5">
        <PersonaStrip />
      </div>

      <div className="mt-5">
        <NextStepsCard />
      </div>

      {latestJob && (
        <div className="mt-5">
          <JobCard job={latestJob} />
        </div>
      )}

      <div className="mt-5 grid gap-5 xl:grid-cols-2">
        <HotSpotlight onOpen={setOpenLead} />
        <StateLeaderboard />
      </div>

      <div className="mt-5">
        <SegmentSplit />
      </div>

      <LeadDrawer leadId={openLead} onClose={() => setOpenLead(null)} />
    </>
  );
}
