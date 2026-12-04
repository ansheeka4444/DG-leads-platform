"use client";

import { CheckCircle2, Clock3, FlaskConical, Loader2, Mails, MessageCircle, Send, Square, X, XCircle } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { type EmailSender, isCampaignActive, useAutoCampaign, useCampaign, useCampaignPreview, useCancelCampaign, useEmailAccounts, useRecordPermission, useStartCampaign, useStopAutoCampaign } from "@/lib/api";
import { formatNumber, percent } from "@/lib/format";
import type { CampaignChannel, LeadFilters } from "@/lib/types";
import { useToast } from "./toast";
import { cn, ProgressBar } from "./ui";

const AUTHOR_KEY = "dg-logged-by";

const SKIP_LABELS: Record<string, string> = {
  no_email: "No email address",
  bounced: "Email bounced before (address does not exist)",
  invalid_email: "Undeliverable address (dead domain, typo or placeholder)",
  wrong_desk: "Customer care / HR desk, directory, shopper or seller",
  unverified: "Unverified address (not the business's own domain)",
  low_quality: "Low reply chance (grade C / D)",
  closed: "Not interested / already a customer",
  already_emailed: "Already emailed from this mailbox (follow-up after 3 days), or replied",
  duplicate_email: "Same email as another lead",
  over_daily_limit: "Over today’s sending limit",
  no_whatsapp: "No WhatsApp mobile number",
  no_consent: "No WhatsApp opt-in recorded",
  already_messaged: "Already messaged on WhatsApp",
  duplicate_number: "Same number as another lead",
  not_relevant: "Not a food / sweetener business",
};

/**
 * Email every lead in the current list at once. Each lead gets the email for
 * its own business type with the banner embedded; delivered emails move the
 * lead to Approached.
 */
export function BulkEmailDialog({
  open,
  onClose,
  filters,
  scopeLabel,
  channel = "email",
  onOpenQueue,
}: {
  open: boolean;
  onClose: () => void;
  filters: LeadFilters;
  scopeLabel: string;
  channel?: CampaignChannel;
  /** WhatsApp: open the one-by-one queue for leads without API opt-in. */
  onOpenQueue?: () => void;
}) {
  const isWa = channel === "whatsapp";
  const noun = isWa ? "WhatsApp messages" : "emails";
  const dialog = useRef<HTMLDialogElement>(null);
  const toast = useToast();
  const [skipEmailed, setSkipEmailed] = useState(true);
  const permission = useRecordPermission();
  const [evidence, setEvidence] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [bestOnly, setBestOnly] = useState(false);
  const [keepGoing, setKeepGoing] = useState(true);
  const [author, setAuthor] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [campaignId, setCampaignId] = useState<number | null>(null);
  const accounts = useEmailAccounts();
  const connectedBoxes = (accounts.data?.accounts ?? []).filter((a) => a.ready);
  const [sender, setSender] = useState<EmailSender | null>(null);
  // Default: every lead from each connected mailbox (no split) when more than one is connected.
  const activeSender: EmailSender = sender ?? (connectedBoxes.length > 1 ? "each" : "care");

  const preview = useCampaignPreview(filters, skipEmailed, open && campaignId === null, channel, activeSender, !isWa && bestOnly);
  const start = useStartCampaign();
  const cancel = useCancelCampaign();
  const campaign = useCampaign(campaignId);
  const auto = useAutoCampaign(open && !isWa);
  const stopAuto = useStopAutoCampaign();

  useEffect(() => {
    try {
      setAuthor(localStorage.getItem(AUTHOR_KEY) ?? "");
    } catch {
      /* storage unavailable */
    }
  }, []);

  useEffect(() => {
    const el = dialog.current;
    if (!el) return;
    if (open && !el.open) el.showModal();
    if (!open && el.open) el.close();
    if (open) {
      setConfirmed(false);
      setAgreed(false);
      setEvidence("");
    }
  }, [open]);

  const close = () => {
    // A finished campaign resets the dialog; a running one keeps going in the background.
    if (campaign.data && !isCampaignActive(campaign.data)) setCampaignId(null);
    onClose();
  };

  const p = preview.data;
  const live = Boolean(p?.live);
  const isEach = !isWa && activeSender === "each";
  const reach = p?.will_reach ?? p?.will_send ?? 0;
  const skipLabel = (key: string) => {
    if (isEach && key === "already_emailed") return "Already emailed from every mailbox, or replied";
    if (isEach && key === "over_daily_limit") return "Emails over today’s sending limit";
    return SKIP_LABELS[key] ?? key;
  };
  // Today's limit is used up, but every-day sending can still be switched on.
  const laterOnly = Boolean(p && !isWa && keepGoing && p.will_send === 0 && (p.skipped.over_daily_limit ?? 0) > 0);
  const skippedTotal = p ? Object.values(p.skipped).reduce((a, b) => a + b, 0) : 0;

  const send = () => {
    if (!p) return;
    try {
      localStorage.setItem(AUTHOR_KEY, author.trim());
    } catch {
      /* storage unavailable */
    }
    start.mutate(
      { filters, channel, skip_already_emailed: skipEmailed, created_by: author.trim() || null, sender: activeSender, best_only: !isWa && bestOnly, keep_going: !isWa && keepGoing },
      {
        onSuccess: (created) => {
          void auto.refetch();
          if (created.id === null) {
            toast(created.message ?? "Every-day sending is on", "success");
            onClose();
            return;
          }
          setCampaignId(created.id);
          toast(live ? `Sending ${created.total} ${noun}…` : `Running a test of ${created.total} ${noun}…`);
        },
        onError: (error) => toast(error.message, "error"),
      },
    );
  };

  const c = campaign.data;
  const done = c ? c.sent + c.failed + c.skipped : 0;

  return (
    <dialog
      ref={dialog}
      onClose={(e) => e.target === e.currentTarget && close()}
      onClick={(e) => e.target === dialog.current && close()}
      aria-labelledby="bulk-title"
      className="m-auto max-h-[94dvh] w-[min(760px,96vw)] rounded-2xl bg-surface p-0 text-fg shadow-2xl backdrop:bg-black/50 open:animate-in"
    >
      <header className="flex items-start justify-between gap-3 border-b border-border px-5 py-4">
        <div className="min-w-0">
          <h2 id="bulk-title" className="flex items-center gap-2 font-display text-lg font-extrabold">
            {isWa ? <MessageCircle size={19} className="text-brand" /> : <Mails size={19} className="text-brand" />}
            {isWa ? "WhatsApp everyone in this list" : "Email everyone in this list"}
          </h2>
          <p className="truncate text-xs text-muted">{scopeLabel}</p>
        </div>
        <div className="flex items-center gap-2">
          {p && (
            <span
              className={cn(
                "inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-bold",
                live ? "bg-brand-soft text-brand" : "bg-warm-soft text-fg",
              )}
              title={p.status_message}
            >
              {live ? <Send size={12} /> : <FlaskConical size={12} />}
              {live ? `Live · ${p.from}` : "Test mode"}
            </span>
          )}
          <button type="button" className="btn-icon" onClick={close} aria-label="Close">
            <X size={16} />
          </button>
        </div>
      </header>

      {campaignId === null ? (
        <>
          <div className="max-h-[66dvh] space-y-4 overflow-y-auto p-5">
            {!isWa && auto.data?.active && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-brand-soft p-3 text-sm">
                <span>
                  <strong>Every-day sending is on.</strong> {auto.data.message}
                </span>
                <button type="button" className="btn-ghost h-8 text-xs" onClick={() => stopAuto.mutate()} disabled={stopAuto.isPending}>
                  <Square size={13} /> Stop every-day sending
                </button>
              </div>
            )}
            {preview.isPending && <div className="skeleton h-40 rounded-2xl" />}
            {preview.error && <p className="rounded-xl bg-hot-soft p-3 text-sm text-hot">{preview.error.message}</p>}

            {p && (
              <>
                <div className="grid gap-3 sm:grid-cols-3">
                  <div className="rounded-2xl bg-brand-soft p-4">
                    <p className="text-xs font-semibold text-brand">{isWa ? "Will receive the message" : isEach ? "Emails to send" : "Will receive the email"}</p>
                    <strong className="mt-1 block font-display text-3xl font-extrabold">{formatNumber(p.will_send)}</strong>
                    <p className="text-[11px] text-muted">
                      {isEach && `to ${formatNumber(reach)} leads `}of {formatNumber(p.matching)} leads in this list
                      {!isWa && (p.follow_ups ?? 0) > 0 && ` · ${formatNumber(p.follow_ups ?? 0)} are follow-ups (no reply to the first email)`}
                    </p>
                  </div>
                  <div className="rounded-2xl bg-surface-2 p-4">
                    <p className="text-xs font-semibold text-muted">Skipped</p>
                    <strong className="mt-1 block font-display text-3xl font-extrabold">{formatNumber(skippedTotal)}</strong>
                    <p className="text-[11px] text-muted">details below</p>
                  </div>
                  <div className="rounded-2xl bg-surface-2 p-4">
                    <p className="flex items-center gap-1 text-xs font-semibold text-muted">
                      <Clock3 size={12} /> Time to send
                    </p>
                    <strong className="mt-1 block font-display text-3xl font-extrabold">
                      {live ? `~${p.estimated_minutes} min` : "instant"}
                    </strong>
                    <p className="text-[11px] text-muted">{live ? `${p.interval_seconds}s pause between messages` : "nothing is delivered"}</p>
                  </div>
                </div>

                {!isWa && (
                  <section>
                    <h3 className="mb-2 text-sm font-bold">Send from</h3>
                    <div className="grid gap-2 sm:grid-cols-4" role="radiogroup" aria-label="Sending mailbox">
                      {[
                        { key: "each" as EmailSender, label: "From every mailbox", sub: `No split: each lead gets the email from all ${connectedBoxes.length} mailboxes`, ok: connectedBoxes.length > 1 },
                        { key: "all" as EmailSender, label: "Split", sub: `One email per lead, shared across ${connectedBoxes.length} mailbox${connectedBoxes.length === 1 ? "" : "es"}`, ok: connectedBoxes.length > 0 },
                        ...(accounts.data?.accounts ?? []).map((a) => ({
                          key: a.account as EmailSender,
                          label: a.label,
                          sub: a.ready ? `${a.address} · ${a.remaining_today} left today` : `${a.address} · not connected`,
                          ok: a.ready,
                        })),
                      ].map((o) => (
                        <button
                          key={o.key}
                          type="button"
                          role="radio"
                          aria-checked={activeSender === o.key}
                          disabled={!o.ok}
                          onClick={() => {
                            setSender(o.key);
                            setConfirmed(false);
                          }}
                          className={cn(
                            "rounded-xl border border-border p-2.5 text-left text-xs transition disabled:opacity-50",
                            activeSender === o.key && "border-brand bg-brand-soft ring-2 ring-brand/30",
                          )}
                        >
                          <b className="block text-sm">{o.label}</b>
                          <span className="text-muted">{o.sub}</span>
                        </button>
                      ))}
                    </div>
                    {(p.by_sender ?? []).length > 1 && (
                      <p className="mt-2 text-xs text-muted">
                        {isEach ? "Each mailbox sends: " : "Split: "}
                        {(p.by_sender ?? []).map((b) => `${b.address} ${formatNumber(b.count)}`).join(" · ")}.{" "}
                        {isEach
                          ? "A mailbox that already emailed a lead is not repeated. Leads who replied, unsubscribed or bounced get nothing more."
                          : "Each lead gets one email; follow-ups come from the mailbox that sent the first email."}
                      </p>
                    )}
                  </section>
                )}

                {!isWa && p.will_send === 0 && (
                  <p className="rounded-xl border border-hot/30 bg-hot-soft px-3 py-2 text-xs text-hot">
                    Nobody to email right now: only {formatNumber(p.with_email_total ?? 0)} of {formatNumber(p.matching)} leads in this list
                    have an email address, and they were emailed recently (follow-ups go out automatically 3 days after the first email
                    if there is no reply). To reach more of them: use <b>WhatsApp</b> or <b>Call</b> for leads with phone numbers, run the{" "}
                    <b>website scan</b> or <b>RocketReach</b> (Lead discovery / Decision makers) to find more emails.
                  </p>
                )}

                <section>
                  <div className="mb-2 flex items-center justify-between">
                    <h3 className="text-sm font-bold">
                      {isWa ? "Each business type gets its approved QuickReply template" : "Each business type gets its own email + banner"}
                    </h3>
                    <Link href="/templates/" className="text-xs font-semibold text-brand hover:underline">
                      Edit templates
                    </Link>
                  </div>
                  {p.by_audience.length === 0 ? (
                    <p className="rounded-xl bg-surface-2 p-3 text-sm text-muted">{isWa ? "Nobody in this list can get an automatic WhatsApp message." : "Nobody in this list can be emailed."}</p>
                  ) : (
                    <div className="overflow-x-auto rounded-xl border border-border">
                      <table className="w-full min-w-[460px] text-left text-sm">
                        <thead className="bg-surface-2 text-[11px] font-bold tracking-wider text-muted uppercase">
                          <tr>
                            <th className="px-3 py-2">Business type</th>
                            <th className="px-3 py-2 text-right">Emails</th>
                            <th className="px-3 py-2">{isWa ? "Message" : "Subject"}</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-border">
                          {p.by_audience.map((a) => (
                            <tr key={a.audience}>
                              <td className="px-3 py-2 font-semibold">{a.label}</td>
                              <td className="px-3 py-2 text-right tabular-nums">{formatNumber(a.count)}</td>
                              <td className="px-3 py-2 text-muted">{a.subject}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>

                {skippedTotal > 0 && (
                  <section>
                    <h3 className="mb-2 text-sm font-bold">{isWa ? "Not sent automatically" : "Not emailed"}</h3>
                    <ul className="grid gap-1.5 text-sm sm:grid-cols-2">
                      {Object.entries(p.skipped)
                        .filter(([, n]) => n > 0)
                        .map(([key, n]) => (
                          <li key={key} className="flex justify-between gap-2 rounded-lg bg-surface-2 px-3 py-1.5">
                            <span className="text-muted">{skipLabel(key)}</span>
                            <b className="tabular-nums">{formatNumber(n)}</b>
                          </li>
                        ))}
                    </ul>
                  </section>
                )}

                {p.sample.length > 0 && (
                  <p className="text-xs text-muted">
                    First recipients: {p.sample.slice(0, 5).map((s) => `${s.business_name} (${s.email})`).join(", ")}
                    {p.will_send > 5 ? "…" : ""}
                  </p>
                )}

                <div className="grid gap-3 sm:grid-cols-2">
                  <label className="flex items-center gap-2 text-sm">
                    <input type="checkbox" checked={skipEmailed} onChange={(e) => setSkipEmailed(e.target.checked)} className="size-4 accent-[var(--brand)]" />
                    {isWa ? "Skip leads already messaged on WhatsApp" : isEach ? "Skip mailboxes that already emailed the lead" : "Skip leads that already got an email"}
                  </label>
                  {!isWa && (
                    <label className="flex items-center gap-2 text-sm" title="Reply chance A or B: the message reaches an owner, buyer or somebody who wrote to us">
                      <input
                        type="checkbox"
                        checked={bestOnly}
                        onChange={(e) => {
                          setBestOnly(e.target.checked);
                          setConfirmed(false);
                        }}
                        className="size-4 accent-[var(--brand)]"
                      />
                      Best leads only (reply chance A / B)
                    </label>
                  )}
                  {!isWa && (
                    <label className="flex items-center gap-2 text-sm sm:col-span-2" title="Each mailbox may send only a limited number of emails per day. With this on, the rest go out automatically every day.">
                      <input type="checkbox" checked={keepGoing} onChange={(e) => setKeepGoing(e.target.checked)} className="size-4 accent-[var(--brand)]" />
                      {isEach
                        ? "Keep sending every day until every mailbox has emailed every lead"
                        : "Keep sending every day until every lead in this list is emailed"}
                    </label>
                  )}
                  <label className="block">
                    <span className="sr-only">Your name (signature)</span>
                    <input className="field h-9 text-sm" value={author} maxLength={80} onChange={(e) => setAuthor(e.target.value)} placeholder="Your name for the signature" />
                  </label>
                </div>

                {isWa && !p.ready && (
                  <p className="rounded-xl bg-warm-soft px-3 py-2 text-sm">
                    {p.status_message}.{" "}
                    <Link href="/templates/" className="font-semibold text-brand underline" onClick={close}>
                      Open the QuickReply settings
                    </Link>
                  </p>
                )}

                {isWa && (p.permission_candidates ?? 0) > 0 && (
                  <div className="space-y-2 rounded-xl border border-brand/40 p-3 text-sm">
                    <p>
                      <b>{formatNumber(p.permission_candidates ?? 0)}</b> people in this list contacted us or are customers, but no WhatsApp
                      permission is recorded. If they agreed to WhatsApp messages, record it once and they are included here.
                    </p>
                    <input
                      className="field h-9 text-sm"
                      value={evidence}
                      maxLength={500}
                      onChange={(e) => setEvidence(e.target.value)}
                      placeholder="Where did they agree? e.g. WhatsApp tick box on the website contact form"
                    />
                    <label className="flex items-start gap-2 text-xs">
                      <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} className="mt-0.5 size-4 accent-[var(--brand)]" />
                      I confirm these people agreed to receive WhatsApp messages from Dhampur Green.
                    </label>
                    <button
                      type="button"
                      className="btn-ghost h-9"
                      disabled={!agreed || evidence.trim().length < 10 || permission.isPending}
                      onClick={() =>
                        permission.mutate(
                          { filters, evidence: evidence.trim(), confirmed: agreed, created_by: author.trim() || null },
                          {
                            onSuccess: (r) => toast(`Permission recorded for ${r.recorded} leads`),
                            onError: (e) => toast(e.message, "error"),
                          },
                        )
                      }
                    >
                      Record permission
                    </button>
                  </div>
                )}

                {isWa && (p.skipped.no_consent ?? 0) > 0 && (
                  <div className="rounded-xl border border-border p-3 text-sm">
                    <p>
                      <b>{formatNumber(p.skipped.no_consent ?? 0)}</b> leads have WhatsApp but no recorded opt-in. WhatsApp only allows automatic
                      bulk messages to people who opted in (sending to others gets the number banned) — send to them one by one instead:
                    </p>
                    {onOpenQueue && (
                      <button
                        type="button"
                        className="btn-ghost mt-2 h-9"
                        onClick={() => {
                          close();
                          onOpenQueue();
                        }}
                      >
                        <MessageCircle size={14} /> Open WhatsApp queue (one click per lead)
                      </button>
                    )}
                  </div>
                )}

                {live ? (
                  <p className="text-xs text-muted">
                    Daily limit {formatNumber(p.daily.limit)} {noun} per 24 h · {formatNumber(p.daily.sent_last_24h)} sent so far ·{" "}
                    {formatNumber(p.daily.remaining)} left. Delivered messages move each lead to <b>Approached</b>.
                  </p>
                ) : isWa ? (
                  <p className="rounded-xl bg-warm-soft px-3 py-2 text-xs">
                    WhatsApp Business API is in test mode: nothing is delivered. To send automatically, add the Meta WhatsApp Cloud API details
                    (<code>WHATSAPP_MODE=real</code>, access token, phone number ID and an approved image template) to <code>.env</code>.
                  </p>
                ) : (
                  <p className="rounded-xl bg-warm-soft px-3 py-2 text-xs">
                    Test mode: the emails are saved as files and <b>not delivered</b>, so leads stay in “To approach”.{" "}
                    <Link href="/templates/#gmail" className="font-semibold text-brand underline" onClick={close}>
                      Connect the care@dhampurgreen.com Gmail
                    </Link>{" "}
                    to send them through Gmail and count them as Approached.
                  </p>
                )}

                {live && p.will_send > 0 && (
                  <label className="flex items-start gap-2 rounded-xl border border-border px-3 py-2 text-sm">
                    <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} className="mt-0.5 size-4 accent-[var(--brand)]" />
                    <span>
                      Yes, send {formatNumber(p.will_send)} {noun}
                      {isEach && ` to ${formatNumber(reach)} leads`} from <b>{p.from}</b> now.
                    </span>
                  </label>
                )}
              </>
            )}
          </div>

          <footer className="flex justify-end gap-2 border-t border-border px-5 py-3">
            <button type="button" className="btn-ghost" onClick={close}>
              Cancel
            </button>
            <button
              type="button"
              className="btn-primary"
              onClick={send}
              disabled={!p || !p.ready || (p.will_send === 0 && !laterOnly) || start.isPending || (live && !confirmed)}
            >
              {start.isPending ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />}
              {laterOnly
                ? `Send ${formatNumber(p?.skipped.over_daily_limit ?? 0)} ${noun} from tomorrow`
                : live
                  ? `Send ${formatNumber(p?.will_send ?? 0)} ${noun}${keepGoing && !isWa && (p?.skipped.over_daily_limit ?? 0) > 0 ? ` now + ${formatNumber(p?.skipped.over_daily_limit ?? 0)} over the next days` : ""}`
                  : `Test ${formatNumber(p?.will_send ?? 0)} ${noun}`}
            </button>
          </footer>
        </>
      ) : (
        <>
          <div className="space-y-4 p-5">
            {!c ? (
              <div className="skeleton h-28 rounded-2xl" />
            ) : (
              <>
                <div className="flex items-center gap-2 text-sm font-semibold">
                  {isCampaignActive(c) ? (
                    <Loader2 size={16} className="animate-spin text-brand" />
                  ) : c.status === "COMPLETED" ? (
                    <CheckCircle2 size={16} className="text-brand" />
                  ) : (
                    <XCircle size={16} className="text-hot" />
                  )}
                  {isCampaignActive(c)
                    ? c.status === "CANCELLING"
                      ? "Stopping after the current email…"
                      : c.live
                        ? `Sending ${noun}…`
                        : `Testing ${noun}…`
                    : c.status === "COMPLETED"
                      ? "Done"
                      : c.status.charAt(0) + c.status.slice(1).toLowerCase()}
                </div>
                <div className="flex items-center gap-3">
                  <ProgressBar value={percent(done, c.total || 1)} className="flex-1" tone={c.failed ? "bg-warm" : "bg-brand"} />
                  <span className="w-24 text-right text-xs font-semibold tabular-nums">
                    {formatNumber(done)}/{formatNumber(c.total)}
                  </span>
                </div>
                <dl className="grid grid-cols-3 gap-2 text-center">
                  {[
                    [c.live ? "Delivered" : "Tested (not sent)", c.sent],
                    ["Failed", c.failed],
                    ["Skipped", c.skipped],
                  ].map(([label, value]) => (
                    <div key={label as string} className="rounded-xl bg-surface-2 py-2.5">
                      <dd className="font-display text-xl font-extrabold tabular-nums">{formatNumber(value as number)}</dd>
                      <dt className="text-[11px] text-muted">{label}</dt>
                    </div>
                  ))}
                </dl>
                {c.message && <p className="text-sm text-muted">{c.message}</p>}
                {c.live && c.sent > 0 && (
                  <p className="rounded-xl bg-brand-soft px-3 py-2 text-xs text-brand">
                    {formatNumber(c.sent)} {noun} delivered; those leads are now in Approached — see them in the Portfolio.
                  </p>
                )}
                {isCampaignActive(c) && (
                  <p className="text-xs text-muted">You can close this window — sending continues in the background.</p>
                )}
              </>
            )}
          </div>
          <footer className="flex justify-end gap-2 border-t border-border px-5 py-3">
            {c && isCampaignActive(c) && c.status !== "CANCELLING" && (
              <button type="button" className="btn-ghost" onClick={() => cancel.mutate(c.id)} disabled={cancel.isPending}>
                <Square size={14} /> Stop sending
              </button>
            )}
            {c && !isCampaignActive(c) && (
              <Link href="/portfolio/" className="btn-ghost" onClick={close}>
                Open Portfolio
              </Link>
            )}
            <button type="button" className="btn-primary" onClick={close}>
              Close
            </button>
          </footer>
        </>
      )}
    </dialog>
  );
}
