"use client";

import { ExternalLink, FlaskConical, ImageIcon, Loader2, Mail, Send, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { apiUrl, type MailboxKey, useDraft, useEmailAccounts, useEmailPreview, useOutreachStatus, useSendEmail } from "@/lib/api";
import { copyImageToClipboard } from "@/lib/clipboard";
import type { Lead } from "@/lib/types";
import { useDebouncedCallback } from "@/lib/use-url-state";
import { useToast } from "./toast";
import { cn } from "./ui";

const AUTHOR_KEY = "dg-logged-by";

const readAuthor = () => {
  try {
    return localStorage.getItem(AUTHOR_KEY) ?? "";
  } catch {
    return "";
  }
};

/** Gmail compose with the drafted text (the banner is pasted from the clipboard). */
const gmailUrl = (to: string, subject: string, body: string) =>
  `https://mail.google.com/mail/?view=cm&fs=1&to=${encodeURIComponent(to)}&su=${encodeURIComponent(subject)}` +
  `&body=${encodeURIComponent(body)}&authuser=${encodeURIComponent("care@dhampurgreen.com")}`;

export function ComposeEmail({ lead, open, onClose }: { lead: Lead; open: boolean; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const toast = useToast();
  const status = useOutreachStatus();
  const send = useSendEmail();
  const accounts = useEmailAccounts();
  const readyBoxes = (accounts.data?.accounts ?? []).filter((a) => a.ready);
  const [mailbox, setMailbox] = useState<MailboxKey | "each">("care");

  const [author, setAuthor] = useState("");
  // The signature name used for the draft only changes on "Reload template",
  // so typing a name never wipes edits made to the message.
  const [draftSender, setDraftSender] = useState("");
  const [audience, setAudience] = useState<string | null>(null);
  const [to, setTo] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [previewBody, setPreviewBody] = useState("");

  useEffect(() => {
    const saved = readAuthor();
    setAuthor(saved);
    setDraftSender(saved);
  }, []);

  const draft = useDraft(open ? lead.id : null, audience, draftSender);

  // Load the template text whenever a (new) draft arrives.
  useEffect(() => {
    if (!draft.data) return;
    setTo((current) => current || draft.data.email_to);
    setSubject(draft.data.email_subject);
    setBody(draft.data.email_body);
    setPreviewBody(draft.data.email_body);
    if (!audience) setAudience(draft.data.audience);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draft.data]);

  useEffect(() => {
    const el = dialog.current;
    if (!el) return;
    if (open && !el.open) el.showModal();
    if (!open && el.open) el.close();
  }, [open]);

  const updatePreview = useDebouncedCallback((text: string) => setPreviewBody(text), 400);
  const activeAudience = audience ?? draft.data?.audience ?? "other";
  const preview = useEmailPreview(open ? activeAudience : "", previewBody);
  const mock = status.data?.email.mode !== "smtp";
  const smtpBroken = status.data?.email.mode === "smtp" && !status.data.email.ready;

  const submit = () => {
    if (!to.trim()) return toast("Add the recipient's email address", "error");
    send.mutate(
      { id: lead.id, body: { to: to.trim(), subject, body, audience: activeAudience, created_by: author.trim() || null, sender: mailbox } },
      {
        onSuccess: (result) => {
          if (result.failed_from?.length) toast(result.message, "error");
          else toast(result.status === "SENT" ? `Email sent to ${to} — logged as approached` : "Test email saved (not delivered). Set up SMTP to send real emails.");
          onClose();
        },
        onError: (error) => toast(error.message, "error"),
      },
    );
  };

  const openGmail = async () => {
    const copied = draft.data ? await copyImageToClipboard(apiUrl(draft.data.banner_url)) : false;
    window.open(gmailUrl(to, subject, body), "_blank", "noopener");
    toast(copied ? "Banner copied — click at the top of the Gmail message and press Ctrl+V to insert it" : "Gmail opened — attach the banner manually (copying images is blocked here)");
  };

  return (
    <dialog
      ref={dialog}
      onClose={(e) => e.target === e.currentTarget && onClose()}
      onClick={(e) => e.target === dialog.current && onClose()}
      aria-labelledby="compose-title"
      className="m-auto max-h-[94dvh] w-[min(1100px,96vw)] rounded-2xl bg-surface p-0 text-fg shadow-2xl backdrop:bg-black/50 open:animate-in"
    >
      <div className="flex max-h-[94dvh] flex-col">
        <header className="flex items-start justify-between gap-4 border-b border-border px-5 py-4">
          <div className="min-w-0">
            <h2 id="compose-title" className="flex items-center gap-2 font-display text-lg font-extrabold">
              <Mail size={18} className="text-brand" /> Email with banner
            </h2>
            <p className="truncate text-xs text-muted">
              {lead.business_name} · {lead.audience_label}
            </p>
          </div>
          <div className="flex items-center gap-2">
            {status.data && (
              <span
                className={cn(
                  "inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-bold",
                  mock ? "bg-warm-soft text-fg" : smtpBroken ? "bg-hot-soft text-hot" : "bg-brand-soft text-brand",
                )}
                title={status.data.email.message}
              >
                {mock ? <FlaskConical size={12} /> : <Send size={12} />}
                {mock ? "Test mode" : smtpBroken ? "SMTP not configured" : `Live · ${status.data.email.from}`}
              </span>
            )}
            <button type="button" className="btn-icon" onClick={onClose} aria-label="Close">
              <X size={16} />
            </button>
          </div>
        </header>

        <div className="grid min-h-0 flex-1 gap-0 overflow-y-auto lg:grid-cols-[1fr_1fr] lg:overflow-hidden">
          {/* form */}
          <div className="space-y-3 overflow-y-auto p-5">
            <label className="block">
              <span className="mb-1 block text-xs font-bold text-muted">Send from</span>
              <select className="field" value={mailbox} onChange={(e) => setMailbox(e.target.value as MailboxKey | "each")}>
                {readyBoxes.length > 1 && <option value="each">Every mailbox · {readyBoxes.length} emails, one from each</option>}
                {(accounts.data?.accounts ?? [{ account: "care", label: "Care", address: "care@dhampurgreen.com", ready: true }]).map((a) => (
                  <option key={a.account} value={a.account} disabled={!a.ready}>
                    {a.label} · {a.address}
                    {a.ready ? "" : " (not connected)"}
                  </option>
                ))}
              </select>
            </label>
            <label className="block">
              <span className="mb-1 block text-xs font-bold text-muted">Template (business type)</span>
              <select className="field" value={activeAudience} onChange={(e) => setAudience(e.target.value)}>
                {(status.data?.audiences ?? []).map((a) => (
                  <option key={a.key} value={a.key}>
                    {a.label}
                    {a.key === lead.audience ? " · recommended" : ""}
                  </option>
                ))}
              </select>
            </label>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block">
                <span className="mb-1 block text-xs font-bold text-muted">To</span>
                <input className="field" type="email" value={to} onChange={(e) => setTo(e.target.value)} placeholder="buyer@business.com" />
              </label>
              <label className="block">
                <span className="mb-1 block text-xs font-bold text-muted">Your name (signature)</span>
                <input
                  className="field"
                  value={author}
                  maxLength={80}
                  onChange={(e) => setAuthor(e.target.value)}
                  onBlur={() => {
                    try {
                      localStorage.setItem(AUTHOR_KEY, author.trim());
                    } catch {
                      /* storage unavailable */
                    }
                  }}
                  placeholder="Team Dhampur Green"
                />
              </label>
            </div>
            <label className="block">
              <span className="mb-1 block text-xs font-bold text-muted">Subject</span>
              <input className="field" value={subject} maxLength={200} onChange={(e) => setSubject(e.target.value)} />
            </label>
            <label className="block">
              <span className="mb-1 flex items-center justify-between text-xs font-bold text-muted">
                Message
                <span className="font-normal">Lines starting with “- ” become bullet points</span>
              </span>
              <textarea
                className="field h-auto min-h-72 py-2 leading-relaxed"
                value={body}
                maxLength={8000}
                onChange={(e) => {
                  setBody(e.target.value);
                  updatePreview(e.target.value);
                }}
              />
            </label>
            <div className="flex items-center justify-between gap-2 text-xs text-muted">
              <span>{draft.isFetching ? "Loading template…" : "Edits here apply to this email only."}</span>
              <button
                type="button"
                className="font-semibold text-brand hover:underline"
                onClick={() => {
                  setDraftSender(author.trim());
                  void draft.refetch();
                }}
              >
                Reload template
              </button>
            </div>
          </div>

          {/* preview */}
          <div className="flex min-h-[420px] flex-col border-t border-border bg-surface-2 lg:border-t-0 lg:border-l">
            <p className="flex items-center gap-1.5 px-5 pt-4 pb-2 text-xs font-bold text-muted">
              <ImageIcon size={13} /> Preview — the banner is embedded in the email body
            </p>
            <iframe
              title="Email preview"
              sandbox=""
              srcDoc={(preview.data?.html ?? "").replaceAll('src="/outreach/', `src="${apiUrl("/outreach/")}`)}
              className={cn("mx-5 mb-5 min-h-0 flex-1 rounded-xl border border-border bg-white transition-opacity", preview.isFetching && "opacity-70")}
            />
          </div>
        </div>

        <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-5 py-3">
          <p className="max-w-md text-[11px] text-muted">
            {mock ? (
              <>
                Test mode saves the email as a file instead of sending it.{" "}
                <Link href="/templates/#gmail" className="font-semibold text-brand underline">
                  Connect Gmail
                </Link>{" "}
                to send from care@dhampurgreen.com.
              </>
            ) : (
              `Sent from ${status.data?.email.from} via Gmail · the lead moves to Approached.`
            )}
          </p>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-ghost" onClick={() => void openGmail()} disabled={!draft.data}>
              <ExternalLink size={15} /> Open in Gmail
            </button>
            <button type="button" className="btn-primary" onClick={submit} disabled={send.isPending || !draft.data || smtpBroken}>
              {send.isPending ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />}
              {mock ? "Save test email" : "Send email"}
            </button>
          </div>
        </footer>
      </div>
    </dialog>
  );
}
