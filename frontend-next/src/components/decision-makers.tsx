"use client";

import { ExternalLink, Loader2, Mail, Phone, UserSearch, Users } from "lucide-react";
import { useState } from "react";
import { useDecisionMakers, useFindDecisionMakers, useLookupDecisionMaker, useRocketReachStatus, useStartRocketReach } from "@/lib/api";
import { safeHttpUrl } from "@/lib/format";
import type { DecisionMaker } from "@/lib/types";
import { useToast } from "./toast";

/** RocketReach decision makers for one lead (lead profile drawer). */
export function DecisionMakers({ leadId }: { leadId: number }) {
  const toast = useToast();
  const status = useRocketReachStatus();
  const people = useDecisionMakers(leadId);
  const find = useFindDecisionMakers();
  const lookup = useLookupDecisionMaker();
  const [pending, setPending] = useState<number | null>(null);
  if (status.data && !status.data.configured) return null;
  const items = people.data?.items ?? [];

  const search = () =>
    find.mutate(
      { leadId, lookups: 1 },
      {
        onSuccess: (r) =>
          toast(
            r.people.length
              ? `${r.people.length} decision makers found${r.with_contact ? ", best one saved as the contact" : " (no verified email yet)"}`
              : "RocketReach has no matching people for this business",
          ),
        onError: (e) => toast(e.message, "error"),
      },
    );

  const getContact = (p: DecisionMaker) => {
    setPending(p.id);
    lookup.mutate(p, {
      onSuccess: (r) =>
        toast(
          r.email || r.phone
            ? `Saved ${[r.email, r.phone].filter(Boolean).join(" · ")}`
            : r.invalid_emails
              ? "Only invalid emails on record, so none was saved (it would bounce)"
              : "No contact details on record",
          r.email || r.phone ? "success" : "error",
        ),
      onError: (e) => toast(e.message, "error"),
      onSettled: () => setPending(null),
    });
  };

  return (
    <section className="rounded-2xl border border-border p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 font-display text-sm font-bold">
          <Users size={15} className="text-brand" /> Decision makers
          <span className="text-[11px] font-normal text-muted">via RocketReach / LinkedIn</span>
        </h3>
        <button type="button" className="btn-ghost h-8 text-xs" disabled={find.isPending} onClick={search}>
          {find.isPending ? <Loader2 size={13} className="animate-spin" /> : <UserSearch size={13} />}
          {items.length ? "Search again" : "Find owner / purchase head"}
        </button>
      </div>
      {items.length === 0 ? (
        <p className="mt-2 text-xs text-muted">
          Finds the owner, directors and purchase / procurement people at this company, with their LinkedIn profile and a verified email.
        </p>
      ) : (
        <ul className="mt-3 divide-y divide-border">
          {items.map((p) => (
            <li key={p.id} className="flex flex-wrap items-start justify-between gap-2 py-2 text-sm">
              <div className="min-w-0">
                <div className="font-semibold">
                  {p.name}
                  {safeHttpUrl(p.linkedin_url) && (
                    <a href={safeHttpUrl(p.linkedin_url)!} target="_blank" rel="noopener" className="ml-1.5 inline-flex items-center gap-0.5 text-xs font-semibold text-brand hover:underline">
                      LinkedIn <ExternalLink size={10} />
                    </a>
                  )}
                </div>
                <div className="text-xs text-muted">
                  {p.title} · {p.employer}
                  {p.location ? ` · ${p.location}` : ""}
                </div>
                {(p.email || p.phone) && (
                  <div className="mt-1 flex flex-wrap gap-3 text-xs">
                    {p.email && (
                      <a href={`mailto:${p.email}`} className="inline-flex items-center gap-1 hover:text-brand">
                        <Mail size={11} /> {p.email}
                      </a>
                    )}
                    {p.phone && (
                      <a href={`tel:${p.phone}`} className="inline-flex items-center gap-1 hover:text-brand">
                        <Phone size={11} /> {p.phone}
                      </a>
                    )}
                  </div>
                )}
                {p.looked_up_at && !p.email && !p.phone && (
                  <div className="mt-1 text-[11px] text-muted">
                    {p.emails_invalid ? `${p.emails_invalid} email(s) on record are invalid, so none was saved` : "No contact details on record"}
                  </div>
                )}
              </div>
              {!p.looked_up_at && (
                <button type="button" className="btn-ghost h-7 px-2 text-xs" disabled={pending === p.id} onClick={() => getContact(p)}>
                  {pending === p.id ? <Loader2 size={12} className="animate-spin" /> : <Mail size={12} />} Get email
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** Bulk: decision makers for the top big buyers (Lead discovery page). */
export function RocketReachCard({ busy }: { busy: boolean }) {
  const toast = useToast();
  const status = useRocketReachStatus();
  const start = useStartRocketReach();
  const [limit, setLimit] = useState("25");
  const s = status.data;
  if (s && !s.configured) return null;

  return (
    <section className="card overflow-hidden">
      <div className="border-b border-border bg-gradient-to-br from-b2b-soft via-surface to-hot-soft p-5 sm:p-6">
        <span className="inline-flex items-center gap-1.5 rounded-full bg-b2b px-2.5 py-1 text-[11px] font-bold text-white dark:text-bg">
          <Users size={12} /> RocketReach · LinkedIn decision makers
        </span>
        <h2 className="mt-3 font-display text-xl font-extrabold">Reach the people who buy at big buyers</h2>
        <p className="mt-1 max-w-xl text-sm text-muted">
          For the biggest buyers (one per chain or company), finds the purchase head, owner or director with their LinkedIn
          profile and a verified email. The best person becomes the lead&apos;s contact, so outreach goes to a real buyer instead
          of info@ inboxes. Invalid emails are never saved.
        </p>
        {s?.ok && (
          <p className="mt-2 text-xs text-muted">
            Searches left: {s.searches_left_hour ?? "–"} this hour · {s.searches_left_day ?? "–"} today. Email lookups:{" "}
            {s.lookups_remaining === "inf" ? "unlimited" : s.lookups_remaining}.
          </p>
        )}
        {s && s.ok === false && <p className="mt-2 text-xs text-hot">{s.message}</p>}
      </div>
      <div className="flex flex-wrap items-end justify-between gap-4 p-5 sm:p-6">
        <label className="block">
          <span className="mb-1.5 block text-xs font-bold text-muted">Big buyers to cover</span>
          <select className="field" value={limit} onChange={(e) => setLimit(e.target.value)}>
            {["10", "25", "45", "100"].map((n) => (
              <option key={n} value={n}>
                {n} companies{n === "45" ? " (about 1 hour of searches)" : ""}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="btn-primary h-11 px-5"
          disabled={start.isPending || busy}
          onClick={() =>
            start.mutate(Number(limit), {
              onSuccess: (j) => toast(`Finding decision makers at ${j.limit} big buyers`),
              onError: (e) => toast(e.message, "error"),
            })
          }
        >
          {start.isPending ? <Loader2 size={16} className="animate-spin" /> : <UserSearch size={16} />}
          {busy ? "A job is running" : "Find decision makers"}
        </button>
      </div>
    </section>
  );
}
