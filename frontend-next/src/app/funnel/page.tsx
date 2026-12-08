"use client";

import { AlertTriangle, ArrowRight, Filter, Loader2, MailCheck, MailX, RefreshCw, TrendingUp } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { ActivityChart } from "@/components/activity-chart";
import { TrafficChart } from "@/components/traffic-chart";
import { WebsiteEnquiries } from "@/components/website-enquiries";
import { LearningCard } from "@/components/learning-card";
import { useToast } from "@/components/toast";
import { PersonaFunnelTable } from "@/components/persona-table";
import { NextStepsCard } from "@/components/next-steps";
import { cn, PageHeader } from "@/components/ui";
import { useCheckReplies, useFunnel } from "@/lib/api";
import { formatDay, formatNumber, humanize, relativeTime } from "@/lib/format";
import type { FunnelBreakdown, FunnelReport } from "@/lib/types";

const RANGES = [7, 30, 90];

/* ---------------- funnel ---------------- */

function FunnelChart({ report }: { report: FunnelReport }) {
  const top = report.funnel[0]?.count || 1;
  return (
    <ol className="space-y-2.5" aria-label="Lead funnel">
      {report.funnel.map((step, i) => {
        const width = Math.max(0.6, (step.count / top) * 100);
        return (
          <li key={step.key} className="grid grid-cols-[7.5rem_1fr_auto] items-center gap-3 sm:grid-cols-[9rem_1fr_9rem]">
            <div className="min-w-0">
              <div className="text-sm font-semibold">{step.label}</div>
              <div className="truncate text-[11px] text-muted" title={step.hint}>
                {step.hint}
              </div>
            </div>
            <div className="relative h-7 rounded-md bg-surface-2" title={`${formatNumber(step.count)} · ${step.pct_of_top}% of all leads`}>
              <div
                className="absolute inset-y-0 left-0 rounded-r-[4px] bg-brand transition-[width] duration-700"
                style={{ width: `${width}%`, opacity: 1 - i * 0.09 }}
              />
              <span className="absolute inset-y-0 left-2 flex items-center text-xs font-bold text-fg tabular-nums mix-blend-normal">
                <span className="rounded bg-surface/85 px-1.5">{formatNumber(step.count)}</span>
              </span>
            </div>
            <div className="text-right text-xs tabular-nums">
              {i === 0 ? (
                <span className="text-muted">all leads</span>
              ) : (
                <>
                  <b className={cn(step.pct_of_previous < 10 && step.count < 50 ? "text-hot" : "text-fg")}>{step.pct_of_previous}%</b>
                  <span className="text-muted"> of {report.funnel[i - 1]?.label.toLowerCase()}</span>
                </>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

/* ---------------- breakdown table ---------------- */

function RateBar({ value }: { value: number }) {
  return (
    <span className="inline-flex items-center gap-2">
      <span className="h-1.5 w-14 overflow-hidden rounded-full bg-surface-2">
        <span className="block h-full rounded-full bg-chart-response" style={{ width: `${Math.min(100, value)}%` }} />
      </span>
      <span className="w-10 text-right tabular-nums">{value}%</span>
    </span>
  );
}

function Breakdown({ rows, linkFor }: { rows: FunnelBreakdown[]; linkFor?: (row: FunnelBreakdown) => string }) {
  return (
    <div className="max-h-[420px] overflow-auto">
      <table className="w-full min-w-[720px] text-left text-sm">
        <thead className="sticky top-0 bg-surface-2 text-[11px] font-bold tracking-wider text-muted uppercase">
          <tr>
            <th className="px-3 py-2">Name</th>
            <th className="px-3 py-2 text-right">Leads</th>
            <th className="px-3 py-2 text-right">Hot</th>
            <th className="px-3 py-2 text-right">Reachable</th>
            <th className="px-3 py-2 text-right">Contacted</th>
            <th className="px-3 py-2 text-right">Replied</th>
            <th className="px-3 py-2 text-right">Interested</th>
            <th className="px-3 py-2">Reply rate</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border tabular-nums">
          {rows.map((r) => (
            <tr key={r.label} className="hover:bg-surface-2/60">
              <td className="px-3 py-2 font-semibold">
                {linkFor ? (
                  <Link href={linkFor(r)} className="hover:text-brand hover:underline">
                    {r.label}
                  </Link>
                ) : (
                  r.label
                )}
              </td>
              <td className="px-3 py-2 text-right">{formatNumber(r.total)}</td>
              <td className="px-3 py-2 text-right">{formatNumber(r.hot)}</td>
              <td className="px-3 py-2 text-right">{formatNumber(r.reachable)}</td>
              <td className="px-3 py-2 text-right">{formatNumber(r.contacted)}</td>
              <td className="px-3 py-2 text-right">{formatNumber(r.replied)}</td>
              <td className="px-3 py-2 text-right">{formatNumber(r.interested)}</td>
              <td className="px-3 py-2">{r.contacted ? <RateBar value={r.reply_rate} /> : <span className="text-muted">not contacted</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* ---------------- page ---------------- */

export default function FunnelPage() {
  const toast = useToast();
  const [days, setDays] = useState(30);
  const [tab, setTab] = useState<"persona" | "audience" | "state" | "source">("persona");
  const report = useFunnel(days);
  const checkReplies = useCheckReplies();
  const r = report.data;

  const runCheck = () =>
    checkReplies.mutate(undefined, {
      onSuccess: (res) => toast(res.message, res.status === "OK" ? "success" : "error"),
      onError: (error) => toast(error.message, "error"),
    });

  return (
    <div>
      <PageHeader
        title="Customer funnel & traffic"
        description="How leads arrive, how far they get, where they drop out, and what to do next."
        actions={
          <div className="flex rounded-xl border border-border p-0.5" role="group" aria-label="Time range">
            {RANGES.map((d) => (
              <button
                key={d}
                type="button"
                aria-pressed={days === d}
                onClick={() => setDays(d)}
                className={cn("rounded-lg px-3 py-1.5 text-xs font-semibold", days === d ? "bg-brand text-white dark:text-bg" : "text-muted hover:text-fg")}
              >
                {d} days
              </button>
            ))}
          </div>
        }
      />

      {!r ? (
        <div className="grid gap-4 md:grid-cols-2">
          {Array.from({ length: 4 }, (_, i) => (
            <div key={i} className="skeleton h-64 rounded-2xl" />
          ))}
        </div>
      ) : (
        <div className="space-y-5">
          {/* reply tracking */}
          <section className="card flex flex-wrap items-center justify-between gap-3 p-4">
            <div className="flex items-center gap-3 text-sm">
              <span className={cn("grid size-9 place-items-center rounded-xl", r.replies.enabled ? "bg-brand-soft text-brand" : "bg-hot-soft text-hot")}>
                {r.replies.enabled ? <MailCheck size={18} /> : <MailX size={18} />}
              </span>
              <div>
                <b>Email reply tracking {r.replies.enabled ? "on" : "off"}</b>
                <p className="text-xs text-muted">
                  {r.replies.enabled
                    ? `Checks ${r.replies.mailbox} every ${r.replies.check_minutes} min (read-only) for replies, bounces and unsubscribes. `
                    : "Connect Gmail on the Message templates page to track replies automatically. "}
                  {r.replies.last_result && (
                    <>
                      Last check {relativeTime(r.replies.last_result.at)}: {r.replies.last_result.message}
                    </>
                  )}
                </p>
              </div>
            </div>
            {r.replies.enabled && (
              <button type="button" className="btn-ghost" disabled={checkReplies.isPending} onClick={runCheck}>
                {checkReplies.isPending ? <Loader2 size={15} className="animate-spin" /> : <RefreshCw size={15} />} Check replies now
              </button>
            )}
          </section>

          <WebsiteEnquiries />

          <NextStepsCard />

          {/* leaks */}
          <section>
            <h2 className="mb-2 flex items-center gap-2 font-display text-base font-bold">
              <AlertTriangle size={16} className="text-hot" /> Where the funnel leaks: fix these first
            </h2>
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {r.leaks.map((leak) => (
                <Link key={leak.key} href={leak.href} className="card group flex flex-col gap-1 p-4 transition hover:-translate-y-0.5">
                  <span className="text-xs font-semibold text-muted">{leak.label}</span>
                  <strong className={cn("font-display text-3xl font-extrabold tabular-nums", leak.count > 0 ? "text-fg" : "text-muted")}>
                    {formatNumber(leak.count)}
                  </strong>
                  <span className="flex items-center justify-between gap-2 text-xs text-muted">
                    {leak.action}
                    <ArrowRight size={14} className="shrink-0 text-brand transition group-hover:translate-x-0.5" />
                  </span>
                </Link>
              ))}
            </div>
            <p className="mt-2 text-xs text-muted">
              Every contacted lead automatically gets a follow-up {r.follow_up_days} days later
              {r.next_follow_up ? ` (next one due ${formatDay(r.next_follow_up)})` : ""}.
              {r.contacted_unqualified > 0 &&
                ` ${formatNumber(r.contacted_unqualified)} leads contacted earlier were not food / sweetener businesses; bulk sends now skip these.`}
            </p>
          </section>

          <LearningCard />

          <div className="grid gap-5 xl:grid-cols-2">
            <section className="card p-5">
              <h2 className="mb-1 flex items-center gap-2 font-display text-base font-bold">
                <Filter size={16} className="text-brand" /> Lead funnel
              </h2>
              <p className="mb-4 text-xs text-muted">
                Each step counts only leads that passed the step before it. Bar length is the share of all leads.
                {r.median_reply_days !== null && ` Typical time to reply: ${r.median_reply_days} days.`}
              </p>
              <FunnelChart report={r} />
            </section>

            <section className="card p-5">
              <h2 className="mb-1 flex items-center gap-2 font-display text-base font-bold">
                <TrendingUp size={16} className="text-brand" /> Lead traffic: new leads per day by source
              </h2>
              <p className="mb-4 text-xs text-muted">Where new leads came from over the last {r.days} days.</p>
              <TrafficChart series={r.inflow.series} days={r.inflow.days} />
            </section>
          </div>

          <div className="grid gap-5 xl:grid-cols-[1.2fr_0.8fr]">
            <section className="card p-5">
              <h2 className="mb-1 font-display text-base font-bold">Outreach traffic: approaches and replies per day</h2>
              <p className="mb-4 text-xs text-muted">Emails, WhatsApp messages, calls and visits logged, and the replies that came back.</p>
              <ActivityChart days={r.activity} />
            </section>

            <section className="card p-5">
              <h2 className="mb-3 font-display text-base font-bold">Channels and email health</h2>
              {r.channels.length === 0 ? (
                <p className="text-sm text-muted">No outreach logged yet.</p>
              ) : (
                <table className="w-full text-left text-sm">
                  <thead className="text-[11px] font-bold tracking-wider text-muted uppercase">
                    <tr>
                      <th className="py-1.5">Channel</th>
                      <th className="py-1.5 text-right">Leads</th>
                      <th className="py-1.5 text-right">Replied</th>
                      <th className="py-1.5 pl-3">Reply rate</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border tabular-nums">
                    {r.channels.map((c) => (
                      <tr key={c.channel}>
                        <td className="py-2 font-semibold">{humanize(c.channel.toLowerCase())}</td>
                        <td className="py-2 text-right">{formatNumber(c.approached)}</td>
                        <td className="py-2 text-right">{formatNumber(c.replied)}</td>
                        <td className="py-2 pl-3">
                          <RateBar value={c.reply_rate} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              <dl className="mt-4 grid grid-cols-3 gap-2 text-center">
                {(
                  [
                    ["Emails delivered", r.email.sent],
                    ["Bounced", r.email.bounced],
                    ["Unsubscribed", r.email.unsubscribed],
                  ] as const
                ).map(([label, value]) => (
                  <div key={label} className="rounded-xl bg-surface-2 px-2 py-2.5">
                    <dt className="text-[11px] text-muted">{label}</dt>
                    <dd className="font-display text-xl font-extrabold tabular-nums">{formatNumber(value)}</dd>
                  </div>
                ))}
              </dl>
              {r.email.failed > 0 && <p className="mt-2 text-xs text-hot">{formatNumber(r.email.failed)} emails failed to send.</p>}
            </section>
          </div>

          <section className="card overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border p-4">
              <h2 className="font-display text-base font-bold">Funnel by segment</h2>
              <div className="flex rounded-xl border border-border p-0.5" role="tablist">
                {(
                  [
                    ["persona", "Persona"],
                    ["audience", "Business type"],
                    ["state", "State"],
                    ["source", "Source"],
                  ] as const
                ).map(([key, label]) => (
                  <button
                    key={key}
                    role="tab"
                    aria-selected={tab === key}
                    type="button"
                    onClick={() => setTab(key)}
                    className={cn("rounded-lg px-3 py-1.5 text-xs font-semibold", tab === key ? "bg-brand text-white dark:text-bg" : "text-muted hover:text-fg")}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>
            {tab === "persona" && <PersonaFunnelTable rows={r.by_persona ?? []} />}
            {tab === "audience" && <Breakdown rows={r.by_audience} linkFor={(row) => `/leads/?audience=${row.key}&sort=priority`} />}
            {tab === "state" && <Breakdown rows={r.by_state} linkFor={(row) => `/leads/?state=${encodeURIComponent(row.label)}&sort=priority`} />}
            {tab === "source" && <Breakdown rows={r.by_source} />}
          </section>
        </div>
      )}
    </div>
  );
}
