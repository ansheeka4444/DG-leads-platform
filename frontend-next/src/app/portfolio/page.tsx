"use client";

import {
  ArrowRight,
  CalendarClock,
  CheckCircle2,
  Inbox,
  Mails,
  MessageSquareReply,
  NotebookPen,
  Send,
  Target,
  Trophy,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { isCampaignActive, useCampaigns, usePersonas, usePortfolio } from "@/lib/api";
import { CHANNEL_LABEL, formatDay, formatNumber, humanize, OUTCOME_META, percent, relativeTime, todayISO } from "@/lib/format";
import type { ActivityType, Outcome, PortfolioSummary, Segment, Stage } from "@/lib/types";
import { ActivityChart } from "@/components/activity-chart";
import { PersonaFunnelTable } from "@/components/persona-table";
import { NextStepsCard } from "@/components/next-steps";
import { CustomerFunnel } from "@/components/customer-funnel";
import { LeadDrawer } from "@/components/lead-drawer";
import { cn, EmptyState, PageHeader, ProgressBar, StatCard } from "@/components/ui";

const OUTCOMES: Outcome[] = ["INTERESTED", "FOLLOW_UP", "CONVERTED", "NOT_INTERESTED"];

function Card({ title, subtitle, action, children, className }: { title: string; subtitle?: string; action?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <section className={cn("card p-5", className)}>
      <div className="mb-4 flex items-start justify-between gap-3">
        <div>
          <h2 className="font-display text-base font-bold">{title}</h2>
          {subtitle && <p className="text-xs text-muted">{subtitle}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

/** Meter list: name, aligned bar (one hue), figure per row. */
function MeterList({ rows, total, empty }: { rows: Array<{ key: string; label: string; value: number; href?: string }>; total: number; empty: string }) {
  if (!total) return <p className="py-6 text-center text-sm text-muted">{empty}</p>;
  return (
    <ul className="space-y-3">
      {rows.map((row) => {
        const share = percent(row.value, total);
        const body = (
          <>
            <span className="truncate text-sm font-medium group-hover:text-brand">{row.label}</span>
            <span className="h-2 overflow-hidden rounded-full bg-surface-2">
              <span className="block h-full rounded-full bg-brand transition-[width] duration-500" style={{ width: `${share}%` }} />
            </span>
            <span className="w-20 text-right text-xs tabular-nums">
              <b>{formatNumber(row.value)}</b> <span className="text-muted">· {share}%</span>
            </span>
          </>
        );
        const cls = "group grid grid-cols-[minmax(0,7.5rem)_1fr_auto] items-center gap-3";
        return (
          <li key={row.key}>
            {row.href ? (
              <Link href={row.href} className={cls}>
                {body}
              </Link>
            ) : (
              <div className={cls}>{body}</div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function SegmentTable({ data }: { data: PortfolioSummary }) {
  const rows = (["B2B", "B2C"] as Segment[]).map((segment) => {
    const s = data.by_segment[segment] ?? { TO_APPROACH: 0, APPROACHED: 0, REVERTED: 0 };
    const contacted = s.APPROACHED + s.REVERTED;
    return { segment, ...s, rate: contacted ? Math.round((s.REVERTED / contacted) * 100) : 0 };
  });
  const cols: Array<[Stage, string]> = [
    ["TO_APPROACH", "To approach"],
    ["APPROACHED", "Approached"],
    ["REVERTED", "Reverted"],
  ];
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[420px] text-left text-sm">
        <thead className="text-[11px] font-bold tracking-wider text-muted uppercase">
          <tr className="border-b border-border">
            <th className="py-2 pr-3">Segment</th>
            {cols.map(([, label]) => (
              <th key={label} className="px-3 py-2 text-right">
                {label}
              </th>
            ))}
            <th className="py-2 pl-3 text-right">Response rate</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border tabular-nums">
          {rows.map((row) => (
            <tr key={row.segment}>
              <td className="py-2.5 pr-3 font-semibold">{row.segment}</td>
              {cols.map(([stage]) => (
                <td key={stage} className="px-3 py-2.5 text-right">
                  <Link href={`/leads/?segment=${row.segment}&stage=${stage}&sort=reach`} className="hover:text-brand hover:underline">
                    {formatNumber(row[stage])}
                  </Link>
                </td>
              ))}
              <td className="py-2.5 pl-3 text-right font-semibold">{row.rate}%</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function CampaignsCard() {
  const { data, isPending } = useCampaigns(5);
  const items = data?.items ?? [];
  return (
    <Card
      title="Email campaigns"
      subtitle="Bulk emails sent from the Leads page (“Email all”)"
      action={
        <Link href="/leads/" className="inline-flex items-center gap-1 text-xs font-semibold text-brand hover:underline">
          New campaign <ArrowRight size={13} />
        </Link>
      }
    >
      {isPending && <div className="skeleton h-20" />}
      {!isPending && items.length === 0 && (
        <EmptyState icon={Mails} title="No bulk emails yet">
          <p className="text-sm text-muted">Filter the leads (e.g. a business type) and click “Email all”.</p>
        </EmptyState>
      )}
      <ul className="space-y-3">
        {items.map((c) => {
          const done = c.sent + c.failed + c.skipped;
          const active = isCampaignActive(c);
          return (
            <li key={c.id} className="rounded-xl border border-border p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <strong className="text-sm">
                  #{c.id} · {c.name}
                </strong>
                <span
                  className={cn(
                    "rounded-full px-2 py-0.5 text-[11px] font-bold",
                    active ? "bg-brand text-white dark:text-bg" : c.status === "COMPLETED" ? "bg-brand-soft text-brand" : "bg-hot-soft text-hot",
                  )}
                >
                  {c.mode === "mock" ? "TEST · " : ""}
                  {c.status}
                </span>
              </div>
              <div className="mt-2 flex items-center gap-3">
                <ProgressBar value={percent(done, c.total || 1)} className="flex-1" tone={c.failed ? "bg-warm" : "bg-brand"} />
                <span className="text-xs tabular-nums text-muted">
                  {formatNumber(c.sent)} {c.mode === "smtp" ? "delivered" : "test"} · {formatNumber(c.failed)} failed · {formatNumber(c.total)} total
                </span>
              </div>
              <p className="mt-1 text-[11px] text-muted">
                {relativeTime(c.created_at)}
                {c.created_by && ` · by ${c.created_by}`}
                {c.message && ` · ${c.message}`}
              </p>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

const ACTIVITY_ICON: Record<ActivityType, LucideIcon> = { APPROACH: Send, RESPONSE: MessageSquareReply, NOTE: NotebookPen };

function PersonaApproachCard() {
  const personas = usePersonas();
  const rows = (personas.data?.items ?? []).flatMap((p) => (p.stats ? [p.stats] : []));
  return (
    <section className="card overflow-hidden">
      <div className="border-b border-border p-4">
        <h2 className="font-display text-base font-bold">Approach by persona</h2>
        <p className="text-xs text-muted">
          Every lead is pitched with its persona&apos;s message and banner. Start-here personas first. Click a number to open those leads.
        </p>
      </div>
      {personas.isPending ? <div className="skeleton m-4 h-40" /> : <PersonaFunnelTable rows={rows} hideEmpty />}
    </section>
  );
}

export default function PortfolioPage() {
  const { data, isPending, error } = usePortfolio();
  const [openLead, setOpenLead] = useState<number | null>(null);

  const stages = data?.stages;
  const reverted = stages?.REVERTED ?? 0;
  const today = todayISO();

  return (
    <>
      <PageHeader
        title="Portfolio"
        description="Track every buyer you approach — who you still need to reach, who you have approached, who replied and what they said."
        actions={
          <Link href="/leads/?stage=TO_APPROACH&tier=HIGH&contact=1&sort=reach" className="btn-primary">
            <Target size={15} /> Approach next best leads
          </Link>
        }
      />

      {error && <p className="mb-4 rounded-xl bg-hot-soft p-3 text-sm text-hot">{error.message}</p>}

      <div className="mb-5">
        <CustomerFunnel />
      </div>

      <div className="mb-5">
        <NextStepsCard />
      </div>

      {(data?.emails_by_mailbox ?? []).length > 0 && (
        <div className="mb-3 flex flex-wrap gap-2 text-xs">
          <span className="font-semibold text-muted">Emails sent per mailbox:</span>
          {(data?.emails_by_mailbox ?? []).map((m) => (
            <span key={m.mailbox} className="rounded-full border border-border px-2.5 py-1">
              <a href={`/app/leads/?mailbox=${m.mailbox}&stage=all&show=all&sort=contacted`} className="hover:text-brand">
                <b>{m.address}</b> {formatNumber(m.leads ?? m.total)} leads · {formatNumber(m.total)} emails ·{" "}
                {formatNumber(m.last_24h)} in the last 24 h
              </a>
            </span>
          ))}
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Link href="/leads/?stage=TO_APPROACH&sort=reach" className="block transition hover:-translate-y-0.5">
          <StatCard
            label="To approach"
            value={formatNumber(stages?.TO_APPROACH)}
            hint={`${formatNumber(data?.hot_reachable_to_approach)} hot ready · ${formatNumber(data?.unreachable_leads)} without contact hidden`}
            icon={Inbox}
            loading={isPending}
          />
        </Link>
        <Link href="/leads/?stage=APPROACHED&sort=contacted" className="block transition hover:-translate-y-0.5">
          <StatCard
            label="Approached"
            value={formatNumber(stages?.APPROACHED)}
            hint={`${formatNumber(data?.approaches_total)} approaches made (follow-ups included) · ${formatNumber(data?.approaches_today)} today`}
            icon={Send}
            tone="b2b"
            loading={isPending}
          />
        </Link>
        <Link href="/leads/?stage=REVERTED&sort=contacted" className="block transition hover:-translate-y-0.5">
          <StatCard
            label="Reverted"
            value={formatNumber(reverted)}
            hint={`${data?.response_rate ?? 0}% response rate`}
            icon={MessageSquareReply}
            tone="brand"
            loading={isPending}
          />
        </Link>
        <Link href="/leads/?stage=REVERTED&outcome=CONVERTED" className="block transition hover:-translate-y-0.5">
          <StatCard
            label="Orders placed"
            value={formatNumber(data?.outcomes.CONVERTED)}
            hint={`${data?.conversion_rate ?? 0}% of replies converted`}
            icon={Trophy}
            tone="hot"
            loading={isPending}
          />
        </Link>
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-[1.4fr_1fr]">
        <Card title="Outreach activity" subtitle="Approaches and responses logged per day, last 30 days">
          {isPending ? <div className="skeleton h-44" /> : data && <ActivityChart days={data.timeline} />}
        </Card>

        <Card
          title="Responses"
          subtitle={reverted === 1 ? "How the 1 lead that replied responded" : `How the ${formatNumber(reverted)} leads that replied responded`}
          action={
            <Link href="/leads/?stage=REVERTED" className="inline-flex items-center gap-1 text-xs font-semibold text-brand hover:underline">
              View <ArrowRight size={13} />
            </Link>
          }
        >
          {data && (
            <MeterList
              total={reverted}
              empty="No replies logged yet. Open a lead and use “They replied” to record a response."
              rows={OUTCOMES.map((o) => ({
                key: o,
                label: OUTCOME_META[o].label,
                value: data.outcomes[o],
                href: `/leads/?stage=REVERTED&outcome=${o}`,
              }))}
            />
          )}
        </Card>
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-2">
        <Card
          title="Follow-ups"
          subtitle={
            data
              ? `${data.overdue_follow_ups} overdue · ${data.due_today} due today · next 7 days`
              : "Scheduled callbacks and reminders"
          }
          action={
            <Link href="/leads/?sort=followup&stage=REVERTED" className="inline-flex items-center gap-1 text-xs font-semibold text-brand hover:underline">
              All <ArrowRight size={13} />
            </Link>
          }
        >
          {data && data.follow_ups.length === 0 ? (
            <EmptyState icon={CalendarClock} title="Nothing due">
              <p className="text-sm text-muted">Set a follow-up date when you log an approach or a reply.</p>
            </EmptyState>
          ) : (
            <ul className="divide-y divide-border">
              {data?.follow_ups.map((f) => {
                const overdue = f.next_follow_up < today;
                const isToday = f.next_follow_up === today;
                return (
                  <li key={f.lead_id}>
                    <button type="button" onClick={() => setOpenLead(f.lead_id)} className="flex w-full items-center gap-3 py-3 text-left hover:text-brand">
                      <span
                        className={cn(
                          "grid w-14 shrink-0 place-items-center rounded-lg py-1.5 text-center text-[11px] font-bold",
                          overdue ? "bg-hot-soft text-hot" : isToday ? "bg-warm-soft text-fg" : "bg-surface-2 text-muted",
                        )}
                      >
                        {overdue ? "Overdue" : isToday ? "Today" : formatDay(f.next_follow_up)}
                      </span>
                      <span className="min-w-0 flex-1">
                        <strong className="block truncate text-sm">{f.business_name}</strong>
                        <span className="block truncate text-xs text-muted">
                          {f.contact_person ? `${f.contact_person}${f.designation ? ` · ${f.designation}` : ""} · ` : ""}
                          {f.city_name}, {f.state_name}
                        </span>
                      </span>
                      {f.outcome && (
                        <span className={cn("shrink-0 rounded-md px-1.5 py-0.5 text-[11px] font-bold", OUTCOME_META[f.outcome].tone)}>
                          {OUTCOME_META[f.outcome].label}
                        </span>
                      )}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>

        <Card title="Recent responses & activity" subtitle="What buyers said, newest first">
          {data && data.recent_activity.length === 0 ? (
            <EmptyState icon={Send} title="No outreach logged yet">
              <p className="text-sm text-muted">Open any lead and log your first call, email or visit.</p>
              <Link href="/leads/?stage=TO_APPROACH&tier=HIGH&contact=1&sort=reach" className="btn-ghost mt-2">
                Find leads to approach
              </Link>
            </EmptyState>
          ) : (
            <ol className="space-y-3">
              {data?.recent_activity.map((a) => {
                const Icon = ACTIVITY_ICON[a.activity_type];
                return (
                  <li key={a.id}>
                    <button type="button" onClick={() => setOpenLead(a.lead_id)} className="flex w-full gap-3 rounded-xl p-2 text-left hover:bg-surface-2">
                      <span
                        className={cn(
                          "grid size-8 shrink-0 place-items-center rounded-full",
                          a.activity_type === "RESPONSE" ? "bg-brand-soft text-brand" : a.activity_type === "APPROACH" ? "bg-b2b-soft text-b2b" : "bg-surface-2 text-muted",
                        )}
                      >
                        <Icon size={14} />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
                          <strong className="truncate">{a.business_name}</strong>
                          <span className="text-xs text-muted">
                            {a.activity_type === "RESPONSE" ? "replied" : a.activity_type === "APPROACH" ? "approached" : "note"}
                            {a.channel && ` · ${CHANNEL_LABEL[a.channel]}`}
                          </span>
                          {a.outcome && (
                            <span className={cn("rounded-md px-1.5 py-0.5 text-[11px] font-bold", OUTCOME_META[a.outcome].tone)}>
                              {OUTCOME_META[a.outcome].label}
                            </span>
                          )}
                        </span>
                        {a.notes && <span className="mt-1 line-clamp-2 block text-sm text-muted">“{a.notes}”</span>}
                        <span className="mt-0.5 block text-[11px] text-muted">
                          {humanize(a.category)} · {a.city_name} · {relativeTime(a.created_at)}
                          {a.created_by && ` · ${a.created_by}`}
                        </span>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ol>
          )}
        </Card>
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-2">
        <Card title="Pipeline by segment" subtitle="Click a number to open those leads">
          {data ? <SegmentTable data={data} /> : <div className="skeleton h-24" />}
        </Card>
        <Card title="Approach channels" subtitle="How the team is reaching out">
          {data && (
            <MeterList
              total={data.channels.reduce((sum, c) => sum + c.total, 0)}
              empty="Channel mix appears once approaches are logged."
              rows={data.channels.map((c) => ({ key: c.channel, label: CHANNEL_LABEL[c.channel] ?? c.channel, value: c.total }))}
            />
          )}
          {data && data.hot_by_stage.TO_APPROACH > 0 && (
            <p className="mt-4 flex items-center gap-2 rounded-xl bg-surface-2 px-3 py-2 text-xs text-muted">
              <CheckCircle2 size={14} className="text-brand" />
              {formatNumber(data.hot_by_stage.TO_APPROACH)} hot leads still to approach —{" "}
              <Link href="/leads/?stage=TO_APPROACH&tier=HIGH&sort=reach" className="font-semibold text-brand hover:underline">
                start with the most reachable
              </Link>
            </p>
          )}
        </Card>
      </div>

      <div className="mt-5">
        <PersonaApproachCard />
      </div>

      <div className="mt-5">
        <CampaignsCard />
      </div>

      <LeadDrawer leadId={openLead} onClose={() => setOpenLead(null)} />
    </>
  );
}
