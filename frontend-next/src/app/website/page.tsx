"use client";

import { Bot, Globe, KeyRound, Loader2, MousePointerClick, RefreshCw, Search, ShoppingBag, Upload, Users } from "lucide-react";
import { useRef } from "react";
import { TrafficChart } from "@/components/traffic-chart";
import { useToast } from "@/components/toast";
import { cn, PageHeader } from "@/components/ui";
import { useWebsite, useWebsiteRefresh, useWebsiteUpload } from "@/lib/api";
import { formatNumber, relativeTime } from "@/lib/format";
import type { SearchQueryRow, WebsiteReport } from "@/lib/types";

/** Channel colours follow the channel (fixed order, validated palette). */
function channelColors(channels: string[]) {
  return Object.fromEntries(channels.map((c, i) => [c, `var(--chart-src-${i + 1})`]));
}

function Stat({ icon: Icon, label, value, note }: { icon: typeof Users; label: string; value: string; note?: string }) {
  return (
    <div className="card p-4">
      <span className="flex items-center gap-1.5 text-xs font-semibold text-muted">
        <Icon size={14} className="text-brand" /> {label}
      </span>
      <strong className="mt-1 block font-display text-3xl font-extrabold tabular-nums">{value}</strong>
      {note && <span className="text-xs text-muted">{note}</span>}
    </div>
  );
}

function FileButton({ label, accept, kind, icon: Icon }: { label: string; accept: string; kind: "key" | "upload"; icon: typeof Upload }) {
  const input = useRef<HTMLInputElement>(null);
  const toast = useToast();
  const upload = useWebsiteUpload(kind);
  return (
    <>
      <input
        ref={input}
        type="file"
        accept={accept}
        className="hidden"
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (file)
            upload.mutate(file, {
              onSuccess: (r) => toast(r.message),
              onError: (error) => toast(error.message, "error"),
            });
        }}
      />
      <button type="button" className={kind === "key" ? "btn-primary" : "btn-ghost"} disabled={upload.isPending} onClick={() => input.current?.click()}>
        {upload.isPending ? <Loader2 size={15} className="animate-spin" /> : <Icon size={15} />} {label}
      </button>
    </>
  );
}

function Setup({ status }: { status: WebsiteReport["status"] }) {
  return (
    <section className="card overflow-hidden">
      <div className="border-b border-border bg-gradient-to-br from-brand-soft via-surface to-b2b-soft p-5 sm:p-6">
        <h2 className="font-display text-xl font-extrabold">Connect your website data (one time, about 10 minutes)</h2>
        <p className="mt-1 max-w-3xl text-sm text-muted">
          dhampurgreen.com already records visitors in Google Analytics ({status.measurement_id}) and is verified in Google
          Search Console. Give this dashboard <b>read-only</b> access and it shows the last 4 months automatically: visitors,
          ChatGPT and AI visits, Google searches for your products, and enquiries. Data refreshes every 6 hours.
        </p>
      </div>
      <div className="grid gap-6 p-5 sm:p-6 lg:grid-cols-2">
        <div>
          <h3 className="mb-2 flex items-center gap-2 text-sm font-bold">
            <KeyRound size={15} className="text-brand" /> Option A: automatic (recommended)
          </h3>
          <ol className="list-decimal space-y-1.5 pl-5 text-sm text-muted">
            <li>
              Open <b>console.cloud.google.com</b> with the Google account that owns Analytics. Create a project.
            </li>
            <li>
              Under <b>APIs &amp; Services → Library</b>, turn on: <b>Google Analytics Data API</b>, <b>Google Analytics Admin API</b>{" "}
              and <b>Google Search Console API</b>.
            </li>
            <li>
              <b>IAM &amp; Admin → Service accounts → Create</b>. Open it → <b>Keys → Add key → JSON</b>. A .json file downloads.
            </li>
            <li>Upload that file here:</li>
          </ol>
          <div className="my-3 pl-5">
            <FileButton label="Upload Google key (.json)" accept=".json,application/json" kind="key" icon={KeyRound} />
          </div>
          {status.key && (
            <p className="mb-2 rounded-xl bg-brand-soft px-3 py-2 text-xs text-brand">
              Key saved. Service-account email: <b className="break-all">{status.key.client_email}</b>
            </p>
          )}
          <ol start={5} className="list-decimal space-y-1.5 pl-5 text-sm text-muted">
            <li>
              In <b>Google Analytics → Admin → Property access management</b>, add that email as a <b>Viewer</b>.
            </li>
            <li>
              In <b>Search Console → Settings → Users and permissions</b>, add the same email (Restricted is enough).
            </li>
            <li>
              Click <b>Refresh data</b> at the top of this page.
            </li>
          </ol>
        </div>
        <div>
          <h3 className="mb-2 flex items-center gap-2 text-sm font-bold">
            <Upload size={15} className="text-brand" /> Option B: upload exports (no setup)
          </h3>
          <ol className="list-decimal space-y-1.5 pl-5 text-sm text-muted">
            <li>
              <b>Google Analytics:</b> Reports → Acquisition → <b>Traffic acquisition</b>, set the date range to the last 4 months,
              change the table dimension to <b>Session source / medium</b>, then Share → <b>Download CSV</b>.
            </li>
            <li>
              <b>Search Console:</b> Performance → Search results → date range <b>Last 3 months</b> (or custom 4 months) →{" "}
              <b>Export → Download CSV</b> (a .zip file).
            </li>
            <li>Upload each file here. Upload again whenever you want fresh numbers.</li>
          </ol>
          <div className="mt-3 pl-5">
            <FileButton label="Upload GA4 CSV or Search Console zip" accept=".csv,.zip" kind="upload" icon={Upload} />
          </div>
        </div>
      </div>
    </section>
  );
}

function QueryTable({ rows, empty }: { rows: SearchQueryRow[]; empty: string }) {
  if (rows.length === 0) return <p className="p-4 text-sm text-muted">{empty}</p>;
  return (
    <div className="max-h-[420px] overflow-auto">
      <table className="w-full min-w-[620px] text-left text-sm">
        <thead className="sticky top-0 bg-surface-2 text-[11px] font-bold tracking-wider text-muted uppercase">
          <tr>
            <th className="px-3 py-2">Google search</th>
            <th className="px-3 py-2 text-right">Seen (impressions)</th>
            <th className="px-3 py-2 text-right">Clicks</th>
            <th className="px-3 py-2 text-right">CTR</th>
            <th className="px-3 py-2 text-right">Position</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border tabular-nums">
          {rows.map((q) => (
            <tr key={q.query}>
              <td className="px-3 py-2">
                <span className="font-semibold">{q.query}</span>
                <span className="ml-2 inline-flex gap-1">
                  {q.product && <span className="rounded bg-brand-soft px-1.5 py-0.5 text-[10px] font-bold text-brand">{q.product}</span>}
                  {q.branded && <span className="rounded bg-b2b-soft px-1.5 py-0.5 text-[10px] font-bold text-b2b">Brand</span>}
                  {q.intent && <span className="rounded bg-hot-soft px-1.5 py-0.5 text-[10px] font-bold text-hot">Buyer intent</span>}
                </span>
              </td>
              <td className="px-3 py-2 text-right">{formatNumber(q.impressions)}</td>
              <td className="px-3 py-2 text-right">{formatNumber(q.clicks)}</td>
              <td className="px-3 py-2 text-right">{q.ctr}%</td>
              <td className={cn("px-3 py-2 text-right", q.position > 10 && "text-hot")}>{q.position || "–"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function WebsitePage() {
  const toast = useToast();
  const report = useWebsite();
  const refresh = useWebsiteRefresh();
  const r = report.data;
  const ga = r?.ga;
  const gsc = r?.gsc;
  const colors = channelColors(r?.channels ?? []);
  const sessions = ga?.totals.sessions ?? 0;
  const share = (n: number) => (sessions ? `${Math.round((100 * n) / sessions)}% of visits` : "");
  const ch = (name: string) => ga?.channels.find((c) => c.channel === name);
  const maxProduct = Math.max(1, ...(gsc?.products ?? []).map((p) => p.impressions));

  const runRefresh = () =>
    refresh.mutate(undefined, {
      onSuccess: (res) => {
        const errors = Object.values(res.errors);
        toast(errors.length ? errors.join(" · ") : "Website and search data updated", errors.length ? "error" : "success");
      },
      onError: (error) => toast(error.message, "error"),
    });

  return (
    <div>
      <PageHeader
        title="Website & search"
        description="Visitors to dhampurgreen.com over the last 4 months: from Google search, ChatGPT and other AI assistants, social media and ads, plus how often people search Google for your products."
        actions={
          r?.status.key ? (
            <button type="button" className="btn-ghost" disabled={refresh.isPending} onClick={runRefresh}>
              {refresh.isPending ? <Loader2 size={15} className="animate-spin" /> : <RefreshCw size={15} />} Refresh data
            </button>
          ) : undefined
        }
      />

      {!r ? (
        <div className="skeleton h-72 rounded-2xl" />
      ) : (
        <div className="space-y-5">
          {Object.entries(r.status.errors).length > 0 && (
            <div className="rounded-xl bg-hot-soft p-3 text-sm text-hot">
              {Object.entries(r.status.errors).map(([part, message]) => (
                <p key={part}>
                  <b>{part === "ga" ? "Google Analytics" : "Search Console"}:</b> {message}
                </p>
              ))}
            </div>
          )}

          {(!ga || !gsc) && <Setup status={r.status} />}

          {ga && (
            <>
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
                <Stat icon={Users} label="Visitors" value={formatNumber(ga.totals.users)} note={`${formatNumber(sessions)} visits`} />
                <Stat icon={Search} label="From Google search" value={formatNumber(ch("Google search")?.sessions ?? 0)} note={share(ch("Google search")?.sessions ?? 0)} />
                <Stat icon={Bot} label="From ChatGPT & AI" value={formatNumber(ch("ChatGPT & AI assistants")?.sessions ?? 0)} note={share(ch("ChatGPT & AI assistants")?.sessions ?? 0)} />
                <Stat icon={MousePointerClick} label="Enquiries (key events)" value={formatNumber(ga.totals.key_events)} note="forms, WhatsApp clicks, sign-ups" />
                <Stat icon={ShoppingBag} label="Online orders" value={formatNumber(ga.totals.purchases)} note={ga.totals.revenue ? `₹${formatNumber(Math.round(ga.totals.revenue))}` : undefined} />
              </div>

              <div className="grid gap-5 xl:grid-cols-[1.3fr_0.7fr]">
                <section className="card p-5">
                  <h2 className="mb-1 font-display text-base font-bold">Website visits per day, by where visitors came from</h2>
                  <p className="mb-4 text-xs text-muted">
                    {ga.source === "api" ? `Google Analytics, updated ${relativeTime(ga.updated_at)}.` : `From your uploaded export (${relativeTime(ga.updated_at)}).`}
                  </p>
                  {ga.daily.length > 0 ? (
                    <TrafficChart series={r.channels} days={ga.daily} colors={colors} unit="visits" />
                  ) : (
                    <p className="text-sm text-muted">This export has no dates. Add the Date dimension, or connect the API for the daily chart.</p>
                  )}
                </section>

                <section className="card p-5">
                  <h2 className="mb-3 font-display text-base font-bold">Visits by channel</h2>
                  <ul className="space-y-2.5">
                    {ga.channels.map((c) => (
                      <li key={c.channel}>
                        <div className="flex justify-between text-sm">
                          <span className="flex items-center gap-1.5">
                            <span className="size-2.5 rounded-[3px]" style={{ background: colors[c.channel] }} />
                            {c.channel}
                          </span>
                          <span className="tabular-nums">
                            <b>{formatNumber(c.sessions)}</b>
                            <span className="text-muted"> · {formatNumber(c.key_events)} enquiries</span>
                          </span>
                        </div>
                        <div className="mt-1 h-1.5 rounded-full bg-surface-2">
                          <div className="h-full rounded-full" style={{ width: `${sessions ? (100 * c.sessions) / sessions : 0}%`, background: colors[c.channel] }} />
                        </div>
                      </li>
                    ))}
                  </ul>
                  <h3 className="mt-5 mb-2 flex items-center gap-1.5 text-sm font-bold">
                    <Bot size={14} className="text-brand" /> AI assistants sending visitors
                  </h3>
                  {ga.ai_assistants.length === 0 ? (
                    <p className="text-xs text-muted">No visits from ChatGPT, Gemini, Perplexity or Copilot in this period yet.</p>
                  ) : (
                    <table className="w-full text-sm tabular-nums">
                      <tbody className="divide-y divide-border">
                        {ga.ai_assistants.map((a) => (
                          <tr key={a.assistant}>
                            <td className="py-1.5 font-semibold">{a.assistant}</td>
                            <td className="py-1.5 text-right">{formatNumber(a.sessions)} visits</td>
                            <td className="py-1.5 text-right text-muted">{formatNumber(a.key_events)} enquiries</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </section>
              </div>
            </>
          )}

          {gsc && (
            <>
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                <Stat icon={Search} label="Times shown in Google search" value={formatNumber(gsc.totals.impressions)} note="impressions, last 4 months" />
                <Stat icon={MousePointerClick} label="Clicks from Google" value={formatNumber(gsc.totals.clicks)} note={`${gsc.totals.ctr}% click rate`} />
                <Stat icon={Globe} label="Searches for 'Dhampur'" value={formatNumber(gsc.branded.impressions)} note={`${formatNumber(gsc.branded.clicks)} clicks`} />
                <Stat icon={ShoppingBag} label="Buyer-intent searches" value={formatNumber(gsc.intent_queries.reduce((s, q) => s + q.impressions, 0))} note="wholesale, bulk, price, supplier…" />
              </div>

              <section className="card p-5">
                <h2 className="mb-1 font-display text-base font-bold">Product search power on Google</h2>
                <p className="mb-4 text-xs text-muted">
                  How often dhampurgreen.com appeared in Google results for each product (impressions), and how many people clicked.
                  A low click rate means people search for this product but pick someone else: improve that product page.
                </p>
                {gsc.products.length === 0 ? (
                  <p className="text-sm text-muted">No product searches found yet.</p>
                ) : (
                  <ul className="space-y-3">
                    {gsc.products.map((p) => (
                      <li key={p.product} className="grid grid-cols-[10rem_1fr_auto] items-center gap-3 sm:grid-cols-[13rem_1fr_14rem]">
                        <span className="text-sm font-semibold">{p.product}</span>
                        <div className="h-6 rounded-md bg-surface-2" title={`Top search: ${p.top_query}`}>
                          <div className="h-full rounded-r-[4px] bg-brand" style={{ width: `${Math.max(1, (100 * p.impressions) / maxProduct)}%` }} />
                        </div>
                        <span className="text-right text-xs tabular-nums">
                          <b>{formatNumber(p.impressions)}</b> seen · {formatNumber(p.clicks)} clicks · {p.ctr}%
                          <span className="block truncate text-muted">“{p.top_query}”</span>
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <div className="grid gap-5 xl:grid-cols-2">
                <section className="card overflow-hidden">
                  <div className="border-b border-border p-4">
                    <h2 className="font-display text-base font-bold">Buyer-intent searches (possible big buyers)</h2>
                    <p className="text-xs text-muted">People searching for wholesale, bulk, supplier, price or “near me”. Rank higher for these to win B2B orders.</p>
                  </div>
                  <QueryTable rows={gsc.intent_queries} empty="No buyer-intent searches in this period yet." />
                </section>
                <section className="card overflow-hidden">
                  <div className="border-b border-border p-4">
                    <h2 className="font-display text-base font-bold">Top Google searches</h2>
                    <p className="text-xs text-muted">{gsc.source === "api" ? `Search Console, updated ${relativeTime(gsc.updated_at)}.` : "From your uploaded export."}</p>
                  </div>
                  <QueryTable rows={gsc.queries.slice(0, 60)} empty="No search data." />
                </section>
              </div>
            </>
          )}

          {ga && (ga.pages.length > 0 || ga.cities.length > 0) && (
            <div className="grid gap-5 xl:grid-cols-2">
              <section className="card p-5">
                <h2 className="mb-3 font-display text-base font-bold">Top landing pages</h2>
                <table className="w-full text-sm tabular-nums">
                  <tbody className="divide-y divide-border">
                    {ga.pages.map((p) => (
                      <tr key={p.page}>
                        <td className="max-w-0 truncate py-1.5 pr-3" title={p.page}>{p.page}</td>
                        <td className="py-1.5 text-right">{formatNumber(p.sessions)}</td>
                        <td className="py-1.5 pl-3 text-right text-muted">{formatNumber(p.key_events)} enq.</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
              <section className="card p-5">
                <h2 className="mb-3 font-display text-base font-bold">Visitors by city</h2>
                <table className="w-full text-sm tabular-nums">
                  <tbody className="divide-y divide-border">
                    {ga.cities.map((c) => (
                      <tr key={`${c.city}|${c.region}`}>
                        <td className="py-1.5">
                          {c.city}
                          <span className="text-muted">, {c.region}</span>
                        </td>
                        <td className="py-1.5 text-right">{formatNumber(c.users)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            </div>
          )}

          {ga && gsc && (
            <p className="text-xs text-muted">
              Website visitors are anonymous, so Google does not reveal who they are. To turn visitors into named leads, connect your
              Shopify contact form to the dashboard&apos;s inbound endpoint (Lead discovery → Inbound sources).
            </p>
          )}
        </div>
      )}
    </div>
  );
}
