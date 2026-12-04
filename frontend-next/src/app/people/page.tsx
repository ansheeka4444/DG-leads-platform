"use client";

import { ExternalLink, Network, Mail, Mails, Phone, Search, UserSearch, Users } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { RocketReachCard } from "@/components/decision-makers";
import { BulkEmailDialog } from "@/components/bulk-email";
import { LinkedInQueue } from "@/components/linkedin-queue";
import { EmptyState, PageHeader } from "@/components/ui";
import { useAllDecisionMakers, useJobs, isJobActive } from "@/lib/api";
import { formatNumber, safeHttpUrl } from "@/lib/format";

/** Every decision maker RocketReach found at big buyers (owners, directors, purchase heads). */
export default function PeoplePage() {
  const [search, setSearch] = useState("");
  const [withEmail, setWithEmail] = useState(false);
  const [emailAll, setEmailAll] = useState(false);
  const [linkedin, setLinkedin] = useState(false);
  const people = useAllDecisionMakers(search.trim(), withEmail);
  const jobs = useJobs(10);
  const running = jobs.data?.items.find(isJobActive);
  const d = people.data;

  return (
    <div>
      <PageHeader
        title="Decision makers"
        description="Owners, directors and purchase / procurement heads at big buyers, found through RocketReach, with LinkedIn profiles and verified emails only."
        actions={
          <>
            <button type="button" className="btn-ghost" onClick={() => setLinkedin(true)} disabled={!d?.with_linkedin}>
              <Network size={15} /> LinkedIn queue ({formatNumber(d?.with_linkedin ?? 0)})
            </button>
            <button type="button" className="btn-primary" onClick={() => setEmailAll(true)} disabled={!d?.with_email}>
              <Mails size={15} /> Email all decision makers ({formatNumber(d?.with_email ?? 0)})
            </button>
          </>
        }
      />
      <BulkEmailDialog
        open={emailAll}
        onClose={() => setEmailAll(false)}
        filters={{ source: "rocketreach", reachable: "" }}
        scopeLabel="Decision makers at big buyers (verified emails)"
      />
      <LinkedInQueue people={d?.items ?? []} open={linkedin} onClose={() => setLinkedin(false)} />

      <div className="mb-4 grid gap-3 sm:grid-cols-4">
        {(
          [
            ["People found", d?.total],
            ["Companies covered", d?.companies],
            ["Verified emails", d?.with_email],
            ["LinkedIn profiles", d?.with_linkedin],
          ] as const
        ).map(([label, value]) => (
          <div key={label} className="card p-4">
            <span className="text-xs font-semibold text-muted">{label}</span>
            <strong className="block font-display text-3xl font-extrabold tabular-nums">{formatNumber(value ?? 0)}</strong>
          </div>
        ))}
      </div>

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center gap-3 border-b border-border p-4">
          <label className="relative min-w-60 flex-1">
            <Search size={15} className="absolute top-1/2 left-3 -translate-y-1/2 text-muted" />
            <input className="field pl-9" placeholder="Search name, title or company…" value={search} onChange={(e) => setSearch(e.target.value)} />
          </label>
          <button
            type="button"
            aria-pressed={withEmail}
            data-on={withEmail}
            onClick={() => setWithEmail((v) => !v)}
            className="inline-flex h-9 items-center gap-1.5 rounded-full border border-border px-3 text-xs font-semibold data-[on=true]:border-brand data-[on=true]:bg-brand data-[on=true]:text-white"
          >
            <Mail size={13} /> Verified email only
          </button>
        </div>
        {d && d.items.length === 0 ? (
          <EmptyState icon={Users} title="No decision makers yet">
            <p className="text-sm text-muted">Run the RocketReach search below, or use “Find owner / purchase head” on any lead.</p>
          </EmptyState>
        ) : (
          <div className="max-h-[65vh] overflow-auto">
            <table className="w-full min-w-[900px] text-left text-sm">
              <thead className="sticky top-0 bg-surface-2 text-[11px] font-bold tracking-wider text-muted uppercase">
                <tr>
                  <th className="px-4 py-2.5">Person</th>
                  <th className="px-4 py-2.5">Title</th>
                  <th className="px-4 py-2.5">Company (lead)</th>
                  <th className="px-4 py-2.5">Contact</th>
                  <th className="px-4 py-2.5">LinkedIn</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {(d?.items ?? []).map((p) => (
                  <tr key={p.id} className="hover:bg-surface-2/60">
                    <td className="px-4 py-2.5">
                      <div className="font-semibold">{p.name}</div>
                      <div className="text-xs text-muted">{p.location}</div>
                    </td>
                    <td className="px-4 py-2.5">{p.title}</td>
                    <td className="px-4 py-2.5">
                      <Link href={`/leads/?lead=${p.lead_id}&source=rocketreach&stage=all&show=all`} className="font-semibold hover:text-brand hover:underline">
                        {p.business_name}
                      </Link>
                      {(p.branch_count ?? 1) > 1 && <span className="ml-1 text-xs text-muted">· {p.branch_count} branches</span>}
                    </td>
                    <td className="px-4 py-2.5 text-xs">
                      {p.email ? (
                        <a href={`mailto:${p.email}`} className="flex items-center gap-1 hover:text-brand">
                          <Mail size={11} /> {p.email}
                        </a>
                      ) : (
                        <span className="text-muted">{p.looked_up_at ? (p.emails_invalid ? "only invalid emails" : "none on record") : "not looked up"}</span>
                      )}
                      {p.phone && (
                        <a href={`tel:${p.phone}`} className="mt-0.5 flex items-center gap-1 hover:text-brand">
                          <Phone size={11} /> {p.phone}
                        </a>
                      )}
                    </td>
                    <td className="px-4 py-2.5">
                      {safeHttpUrl(p.linkedin_url) ? (
                        <a href={safeHttpUrl(p.linkedin_url)!} target="_blank" rel="noopener" className="inline-flex items-center gap-1 text-xs font-semibold text-brand hover:underline">
                          Profile <ExternalLink size={11} />
                        </a>
                      ) : (
                        <span className="text-xs text-muted">–</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <div className="mt-5">
        <RocketReachCard busy={Boolean(running)} />
      </div>
      <p className="mt-3 flex items-center gap-1.5 text-xs text-muted">
        <UserSearch size={13} /> Message decision makers personally on LinkedIn or by email. Avoid bulk cold messages, which get accounts restricted.
      </p>
    </div>
  );
}
