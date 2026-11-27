"use client";

import { CheckCircle2, ClipboardCopy, Globe2, Inbox, Loader2, RefreshCw, ShoppingBag, UserPlus, XCircle } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { useIndiaMartSync, useOutreachStatus } from "@/lib/api";
import { copyText } from "@/lib/clipboard";
import { relativeTime } from "@/lib/format";
import { AddLeadDialog } from "./add-lead";
import { useToast } from "./toast";
import { cn } from "./ui";

const FORM_SNIPPET = `<!-- Dhampur Green enquiry form: paste on dhampurgreen.com -->
<form action="https://YOUR-DASHBOARD-URL/inbound/leads?token=YOUR_INBOUND_TOKEN" method="post">
  <input name="company" placeholder="Business name" required>
  <input name="name" placeholder="Your name">
  <input name="phone" placeholder="Phone / WhatsApp" required>
  <input name="email" type="email" placeholder="Email">
  <input name="city" placeholder="City">
  <select name="business_type">
    <option value="bakery">Bakery</option>
    <option value="confectioners">Sweet shop / Confectioner</option>
    <option value="chefs_horeca">Restaurant / Hotel</option>
    <option value="caterers">Caterer</option>
    <option value="wholesale">Wholesaler / Distributor</option>
    <option value="retail">Retail store</option>
    <option value="manufacturers">Food manufacturer</option>
  </select>
  <textarea name="message" placeholder="Your requirement"></textarea>
  <input type="hidden" name="source" value="Website">
  <input type="hidden" name="redirect" value="https://YOUR-SITE/thank-you">
  <!-- spam trap: keep hidden and empty -->
  <input name="website_url" style="display:none" tabindex="-1" autocomplete="off">
  <button type="submit">Send enquiry</button>
</form>`;

function Status({ ok, children }: { ok: boolean; children: React.ReactNode }) {
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-bold", ok ? "bg-brand-soft text-brand" : "bg-surface-2 text-muted")}>
      {ok ? <CheckCircle2 size={12} /> : <XCircle size={12} />} {children}
    </span>
  );
}

/** Where inbound enquiries come from and how to connect each source. */
export function InboundSources() {
  const toast = useToast();
  const status = useOutreachStatus();
  const sync = useIndiaMartSync();
  const [adding, setAdding] = useState(false);
  const im = status.data?.indiamart;
  const webhook = status.data?.webhook;

  return (
    <section className="card p-5 sm:p-6">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 font-display text-base font-bold">
            <Inbox size={18} className="text-hot" /> Inbound enquiries
          </h2>
          <p className="mt-1 max-w-xl text-sm text-muted">
            Buyers who contact Dhampur Green become hot leads with a follow-up due today. Repeat enquiries from the same phone or email are
            merged.
          </p>
        </div>
        <div className="flex gap-2">
          <Link href="/leads/?origin=inbound&sort=recent" className="btn-ghost h-9">
            View inbound leads
          </Link>
          <button type="button" className="btn-primary h-9" onClick={() => setAdding(true)}>
            <UserPlus size={15} /> Add enquiry
          </button>
        </div>
      </div>

      <div className="grid gap-3 2xl:grid-cols-2">
        <div className="rounded-2xl border border-border p-4">
          <div className="flex items-center justify-between gap-2">
            <h3 className="flex items-center gap-2 text-sm font-bold">
              <ShoppingBag size={15} className="text-brand" /> IndiaMART
            </h3>
            {im && <Status ok={im.configured}>{im.configured ? `Auto-sync every ${im.sync_minutes} min` : "Not connected"}</Status>}
          </div>
          {im?.configured ? (
            <>
              <p className="mt-2 text-xs text-muted">
                {im.last_result ? `Last sync ${relativeTime(im.last_result.at)}: ${im.last_result.message}` : "Waiting for the first sync…"}
              </p>
              <button
                type="button"
                className="btn-ghost mt-3 h-9"
                disabled={sync.isPending}
                onClick={() =>
                  sync.mutate(undefined, {
                    onSuccess: (r) => toast(r.message, r.status === "FAILED" ? "error" : "success"),
                    onError: (e) => toast(e.message, "error"),
                  })
                }
              >
                {sync.isPending ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />} Sync now
              </button>
            </>
          ) : (
            <ol className="mt-2 list-decimal space-y-1 pl-5 text-xs text-muted">
              <li>In the IndiaMART seller panel open Lead Manager → CRM integration and copy the CRM key.</li>
              <li>
                Add <code className="rounded bg-surface-2 px-1">INDIAMART_CRM_KEY=…</code> to the <code>.env</code> file and restart the dashboard.
              </li>
              <li>Direct enquiries, buy-leads and call enquiries then arrive automatically.</li>
            </ol>
          )}
        </div>

        <div className="rounded-2xl border border-border p-4">
          <div className="flex items-center justify-between gap-2">
            <h3 className="flex items-center gap-2 text-sm font-bold">
              <Globe2 size={15} className="text-brand" /> Website, Google Ads &amp; other forms
            </h3>
            {webhook && <Status ok={webhook.configured}>{webhook.configured ? "Webhook ready" : "Token not set"}</Status>}
          </div>
          <ol className="mt-2 list-decimal space-y-1 pl-5 text-xs text-muted">
            <li>
              Set <code className="rounded bg-surface-2 px-1">INBOUND_TOKEN</code> (any long secret) in <code>.env</code>.
            </li>
            <li>The dashboard must be reachable from the internet (hosted server or a secure tunnel) for forms to reach it.</li>
            <li>
              Point forms to <code className="break-all rounded bg-surface-2 px-1">https://YOUR-DASHBOARD-URL{webhook?.path ?? "/inbound/leads"}?token=…</code>.
              Google Ads lead forms: use the same URL as the webhook and the token as the key. Zapier / Make can forward Meta lead ads.
            </li>
          </ol>
          <button
            type="button"
            className="btn-ghost mt-3 h-9"
            onClick={async () => toast((await copyText(FORM_SNIPPET)) ? "Website form code copied" : "Could not copy", "success")}
          >
            <ClipboardCopy size={14} /> Copy website form code
          </button>
        </div>
      </div>

      <p className="mt-4 text-xs text-muted">
        Swiggy, Zomato and Amazon do not share other businesses’ or visitors’ contact details, and copying their listings breaks their terms —
        record those enquiries with “Add enquiry” instead.
      </p>

      <AddLeadDialog open={adding} onClose={() => setAdding(false)} onCreated={() => undefined} />
    </section>
  );
}
