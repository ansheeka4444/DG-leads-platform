"use client";

import { Check, ClipboardCopy, ExternalLink, Image as ImageIcon, Loader2, MapPin, MessageCircle, SkipForward, Share2, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { apiUrl, getJSON, toQuery, useDraft, useLogActivity, useOutreachStatus, useQuickReplyStatus, useSendWhatsApp } from "@/lib/api";
import { copyImageToClipboard, copyText } from "@/lib/clipboard";
import { formatNumber, percent } from "@/lib/format";
import type { Lead, LeadFilters, Paginated } from "@/lib/types";
import { useToast } from "./toast";
import { cn, ProgressBar, SegmentBadge } from "./ui";
import { SenderHint } from "./whatsapp-share";
import { WhatsAppBannerSend } from "./whatsapp-banner-send";

export type QueueChannel = "whatsapp" | "social";

const SOCIAL_SITES: Array<[RegExp, string]> = [
  [/instagram\.com/i, "Instagram"],
  [/facebook\.com|fb\.com/i, "Facebook"],
  [/linkedin\.com/i, "LinkedIn"],
  [/(twitter|x)\.com/i, "X (Twitter)"],
  [/youtube\.com/i, "YouTube"],
];

const siteName = (url: string) => {
  const known = SOCIAL_SITES.find(([re]) => re.test(url))?.[1];
  if (known) return known;
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "profile";
  }
};

const socialLinks = (lead: Lead) =>
  (lead.social_links ?? []).filter((u) => /^https?:\/\//i.test(u)).slice(0, 4);

const fits = (lead: Lead, channel: QueueChannel) =>
  lead.outreach_status === "TO_APPROACH" &&
  lead.outreach_outcome !== "NOT_INTERESTED" &&
  lead.outreach_outcome !== "CONVERTED" &&
  (channel === "whatsapp" ? Boolean(lead.whatsapp_number) : socialLinks(lead).length > 0);

/**
 * One-by-one outreach for channels that do not allow automatic bulk sending
 * (WhatsApp without API opt-in, social media DMs). Each lead takes one click:
 * open the chat/profile with the message ready and the banner copied, send it
 * there, then "Sent - next" logs the approach.
 */
export function OutreachQueue({
  open,
  onClose,
  channel,
  filters,
  scopeLabel,
}: {
  open: boolean;
  onClose: () => void;
  channel: QueueChannel;
  filters: LeadFilters;
  scopeLabel: string;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const toast = useToast();
  const outreachStatus = useOutreachStatus();
  const log = useLogActivity();
  const [queue, setQueue] = useState<Lead[] | null>(null);
  const [index, setIndex] = useState(0);
  const [sentCount, setSentCount] = useState(0);
  const [opened, setOpened] = useState(false);
  const [text, setText] = useState("");
  const [author, setAuthor] = useState("");

  const isWa = channel === "whatsapp";
  const current = queue?.[index] ?? null;
  const draft = useDraft(open && current ? current.id : null, null, author);

  useEffect(() => {
    try {
      setAuthor(localStorage.getItem("dg-logged-by") ?? "");
    } catch {
      /* storage unavailable */
    }
  }, []);

  // Build the queue (up to 500 most reachable leads in the current list).
  useEffect(() => {
    if (!open) return;
    setQueue(null);
    setIndex(0);
    setSentCount(0);
    getJSON<Paginated<Lead>>(`/leads${toQuery({ ...filters, sort: "priority", limit: 500, offset: 0 })}`)
      .then((data) => setQueue(data.items.filter((lead) => fits(lead, channel))))
      .catch((e: Error) => {
        toast(e.message, "error");
        setQueue([]);
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, channel, JSON.stringify(filters)]);

  // Lead ids already logged as Approached when their WhatsApp chat was opened.
  const approached = useRef(new Set<number>());
  useEffect(() => {
    setOpened(false);
  }, [index]);

  const chatOpened = () => {
    setOpened(true);
    if (!current || approached.current.has(current.id)) return;
    const id = current.id;
    approached.current.add(id);
    log.mutate(
      {
        id,
        body: {
          activity_type: "APPROACH",
          channel: "WHATSAPP",
          notes: "WhatsApp chat opened and message sent from the outreach queue",
          created_by: author.trim() || null,
        },
      },
      {
        onSuccess: () => setSentCount((n) => n + 1),
        onError: (e) => {
          approached.current.delete(id);
          toast(e.message, "error");
        },
      },
    );
  };

  useEffect(() => {
    if (draft.data) setText(draft.data.whatsapp_body);
  }, [draft.data]);

  useEffect(() => {
    const el = dialog.current;
    if (!el) return;
    if (open && !el.open) el.showModal();
    if (!open && el.open) el.close();
  }, [open]);

  const banner = draft.data ? apiUrl(draft.data.banner_url) : "";
  const total = queue?.length ?? 0;
  const links = useMemo(() => (current ? socialLinks(current) : []), [current]);

  const openSocial = async (url: string) => {
    await copyText(text);
    window.open(url, "_blank", "noopener");
    setOpened(true);
    toast(`Message copied — open the ${siteName(url)} chat, paste (Ctrl+V), add the banner (“Copy banner”) and send`);
  };

  const next = () => setIndex((i) => i + 1);

  const markSent = () => {
    if (!current) return;
    if (isWa && approached.current.has(current.id)) return next(); // already logged on opening
    log.mutate(
      {
        id: current.id,
        body: {
          activity_type: "APPROACH",
          channel: isWa ? "WHATSAPP" : "SOCIAL",
          notes: isWa ? "WhatsApp message + banner sent from the outreach queue" : "Social media message + banner sent from the outreach queue",
          created_by: author.trim() || null,
        },
      },
      {
        onSuccess: () => {
          setSentCount((n) => n + 1);
          next();
        },
        onError: (e) => toast(e.message, "error"),
      },
    );
  };

  const quickReply = useQuickReplyStatus();
  const sendNow = useSendWhatsApp();
  // Automatic templates go to people who opted in or contacted us first.
  const canTemplate =
    isWa && quickReply.data?.ready && current?.whatsapp_number && current.consent_status !== "OPTED_OUT" &&
    (current.consent_status === "OPTED_IN" || ["Website", "IndiaMART", "Inbound", "Phone call"].includes(current.source_name ?? ""));
  const sendTemplate = () => {
    if (!current) return;
    sendNow.mutate(
      { leadId: current.id, createdBy: author.trim() || undefined },
      {
        onSuccess: () => {
          setSentCount((n) => n + 1);
          next();
        },
        onError: (e) => toast(e.message, "error"),
      },
    );
  };

  const finished = queue !== null && index >= total;

  return (
    <dialog
      ref={dialog}
      onClose={(e) => e.target === e.currentTarget && onClose()}
      onClick={(e) => e.target === dialog.current && onClose()}
      aria-labelledby="queue-title"
      className="m-auto max-h-[94dvh] w-[min(720px,96vw)] rounded-2xl bg-surface p-0 text-fg shadow-2xl backdrop:bg-black/50 open:animate-in"
    >
      <header className="border-b border-border px-5 py-4">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 id="queue-title" className="flex items-center gap-2 font-display text-lg font-extrabold">
              {isWa ? <MessageCircle size={19} className="text-brand" /> : <Share2 size={19} className="text-brand" />}
              {isWa ? "WhatsApp queue" : "Social media queue"}
            </h2>
            <p className="truncate text-xs text-muted">{scopeLabel}</p>
          </div>
          <button type="button" className="btn-icon" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>
        {queue !== null && total > 0 && (
          <div className="mt-3 flex items-center gap-3">
            <ProgressBar value={percent(Math.min(index, total), total)} className="flex-1" />
            <span className="text-xs font-semibold tabular-nums">
              {formatNumber(Math.min(index + 1, total))}/{formatNumber(total)} · {formatNumber(sentCount)} sent
            </span>
          </div>
        )}
      </header>

      <div className="max-h-[70dvh] overflow-y-auto p-5">
        {queue === null && <div className="skeleton h-48 rounded-2xl" />}

        {queue !== null && total === 0 && (
          <p className="rounded-xl bg-surface-2 p-4 text-sm text-muted">
            {isWa
              ? "No lead in this list has a WhatsApp mobile number and is still waiting to be approached."
              : "No lead in this list has a social media profile and is still waiting to be approached."}
          </p>
        )}

        {finished && total > 0 && (
          <div className="py-8 text-center">
            <Check size={28} className="mx-auto text-brand" />
            <p className="mt-2 font-display text-lg font-bold">Queue finished</p>
            <p className="text-sm text-muted">
              {formatNumber(sentCount)} of {formatNumber(total)} leads approached — they now count as Approached in the Portfolio.
            </p>
          </div>
        )}

        {current && !finished && (
          <div className="space-y-4">
            {isWa && <SenderHint company={outreachStatus.data?.company} />}
            <div className="rounded-2xl border border-border p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <strong className="font-display text-base">{current.business_name}</strong>
                <span className="flex items-center gap-2 text-xs text-muted">
                  <SegmentBadge segment={current.segment} /> {current.audience_label}
                </span>
              </div>
              <p className="mt-1 flex items-center gap-1 text-xs text-muted">
                <MapPin size={12} /> {[current.city_name, current.state_name].filter(Boolean).join(", ")}
                {isWa && current.whatsapp_number && <span className="ml-2 font-semibold text-fg">+{current.whatsapp_number}</span>}
              </p>
            </div>

            <div className="grid gap-4 sm:grid-cols-[1fr_200px]">
              <label className="block">
                <span className="mb-1 block text-xs font-bold text-muted">Message ({current.audience_label} template)</span>
                <textarea className="field h-auto min-h-36 py-2 text-sm leading-relaxed" value={text} onChange={(e) => setText(e.target.value)} />
              </label>
              <div>
                <span className="mb-1 block text-xs font-bold text-muted">Banner</span>
                {banner ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={banner} alt="Banner" className="w-full rounded-xl border border-border" />
                ) : (
                  <div className="skeleton aspect-video rounded-xl" />
                )}
                <button
                  type="button"
                  className="btn-ghost mt-2 h-8 w-full text-xs"
                  onClick={async () => toast((await copyImageToClipboard(banner)) ? "Banner copied — paste it in the chat" : "Copying images is blocked here", "success")}
                >
                  <ImageIcon size={13} /> Copy banner
                </button>
              </div>
            </div>

            <div className="flex flex-wrap gap-2">
              {isWa ? (
                <div className="w-full">
                  <WhatsAppBannerSend
                    number={current.whatsapp_number}
                    banner={banner}
                    text={text}
                    onOpened={chatOpened}
                  />
                </div>
              ) : (
                links.map((url) => (
                  <button key={url} type="button" className="btn-primary" onClick={() => void openSocial(url)} disabled={!draft.data}>
                    <ExternalLink size={15} /> Open {siteName(url)}
                  </button>
                ))
              )}
              <button type="button" className="btn-ghost" onClick={async () => toast((await copyText(text)) ? "Message copied" : "Could not copy", "success")}>
                <ClipboardCopy size={15} /> Copy message
              </button>
            </div>
          </div>
        )}
      </div>

      <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-border px-5 py-3">
        <input
          className="field h-9 max-w-52 text-xs"
          value={author}
          maxLength={80}
          onChange={(e) => setAuthor(e.target.value)}
          placeholder="Your name (for the log)"
          aria-label="Your name"
        />
        <div className="flex gap-2">
          {current && !finished ? (
            <>
              <button type="button" className="btn-ghost" onClick={next}>
                <SkipForward size={15} /> Skip
              </button>
              {canTemplate && (
                <button type="button" className="btn-primary" onClick={sendTemplate} disabled={sendNow.isPending}>
                  {sendNow.isPending ? <Loader2 size={15} className="animate-spin" /> : <MessageCircle size={15} />} Send by QuickReply · next
                </button>
              )}
              <button type="button" className={cn("btn-primary", !opened && "opacity-90")} onClick={markSent} disabled={log.isPending}>
                {log.isPending ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />} Sent · next
              </button>
            </>
          ) : (
            <button type="button" className="btn-primary" onClick={onClose}>
              Close
            </button>
          )}
        </div>
      </footer>
    </dialog>
  );
}
