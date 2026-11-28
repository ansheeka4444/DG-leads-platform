"use client";

import { Inbox, Loader2 } from "lucide-react";
import Link from "next/link";
import { useImportWebsiteEnquiries, useWebsiteEnquiries } from "@/lib/api";
import { formatNumber, relativeTime } from "@/lib/format";
import { useToast } from "./toast";

const KINDS: Array<[string, string]> = [
  ["buyer", "Buyer enquiries (imported)"],
  ["supplier", "Supplier pitches"],
  ["support", "Order / delivery questions"],
  ["other", "Other messages"],
  ["spam", "Spam"],
];

/** Shopify contact-form messages sorted into buyers vs the rest. */
export function WebsiteEnquiries() {
  const toast = useToast();
  const stats = useWebsiteEnquiries();
  const run = useImportWebsiteEnquiries();
  const s = stats.data;
  if (!s?.enabled) return null;

  return (
    <section className="card p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3 text-sm">
          <span className="grid size-9 place-items-center rounded-xl bg-brand-soft text-brand">
            <Inbox size={18} />
          </span>
          <div>
            <b>Website contact form → leads</b>
            <p className="text-xs text-muted">
              Messages sent through dhampurgreen.com are read from the mailbox every 15 minutes. Buyer enquiries become hot
              inbound leads; supplier pitches, order questions and spam are skipped.
              {s.latest ? ` Latest message ${relativeTime(s.latest)}.` : ""}
            </p>
          </div>
        </div>
        <div className="flex gap-2">
          <Link href="/leads/?origin=inbound&sort=recent" className="btn-ghost">
            View enquiries
          </Link>
          <button
            type="button"
            className="btn-primary"
            disabled={run.isPending}
            onClick={() =>
              run.mutate(365, {
                onSuccess: (r) => toast(r.message, r.status === "OK" ? "success" : "error"),
                onError: (e) => toast(e.message, "error"),
              })
            }
          >
            {run.isPending ? <Loader2 size={15} className="animate-spin" /> : <Inbox size={15} />} Import last 12 months
          </button>
        </div>
      </div>
      {s.total > 0 && (
        <dl className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-5">
          {KINDS.map(([key, label]) => (
            <div key={key} className="rounded-xl bg-surface-2 px-3 py-2">
              <dt className="text-[11px] text-muted">{label}</dt>
              <dd className="font-display text-xl font-extrabold tabular-nums">{formatNumber(s.by_kind[key] ?? 0)}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}
