"use client";

import { Check, ClipboardCopy, Loader2, MessageCircle, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { apiUrl, useDraft, useLogActivity, useOutreachStatus, useQuickReplyStatus, useSendWhatsApp } from "@/lib/api";
import { copyText } from "@/lib/clipboard";
import type { Lead } from "@/lib/types";
import { useToast } from "./toast";
import { WhatsAppBannerSend } from "./whatsapp-banner-send";

const readAuthor = () => {
  try {
    return localStorage.getItem("dg-logged-by") ?? "";
  } catch {
    return "";
  }
};

/**
 * WhatsApp click-to-chat can only pre-fill text, so the banner is copied to
 * the clipboard and pasted into the chat (Ctrl+V); on phones the OS share
 * sheet sends image + text together.
 */
export function WhatsAppShare({
  lead,
  open,
  onClose,
  onOpened,
}: {
  lead: Lead;
  open: boolean;
  onClose: () => void;
  onOpened: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const toast = useToast();
  const status = useOutreachStatus();
  const quickReply = useQuickReplyStatus();
  const sendNow = useSendWhatsApp();
  const logActivity = useLogActivity();
  const [audience, setAudience] = useState<string | null>(null);
  const [sender, setSender] = useState("");
  const [text, setText] = useState("");
  const [chatOpened, setChatOpened] = useState(false);

  const noteChatOpened = () => {
    setChatOpened(true);
    onOpened();
  };

  // A chat opened from this site counts as an approach: logged once per opening.
  const approachLogged = useRef(false);
  const chatOpenedManually = () => {
    noteChatOpened();
    if (approachLogged.current) return;
    approachLogged.current = true;
    logActivity.mutate(
      {
        id: lead.id,
        body: {
          activity_type: "APPROACH",
          channel: "WHATSAPP",
          notes: "WhatsApp chat opened and message sent from the lead drawer",
          created_by: sender.trim() || null,
        },
      },
      {
        onSuccess: () => toast("Lead marked Approached (WhatsApp)", "success"),
        onError: (error) => {
          approachLogged.current = false;
          toast(error.message, "error");
        },
      },
    );
  };

  const markWhatsAppSent = () => {
    logActivity.mutate(
      {
        id: lead.id,
        body: {
          activity_type: "APPROACH",
          channel: "WHATSAPP",
          notes: "WhatsApp message sent from the lead drawer",
          created_by: sender.trim() || null,
        },
      },
      {
        onSuccess: () => {
          toast("WhatsApp sent and lead marked Approached", "success");
          setChatOpened(false);
          onClose();
        },
        onError: (error) => toast(error.message, "error"),
      },
    );
  };

  useEffect(() => {
    setSender(readAuthor());
  }, []);

  useEffect(() => {
    setChatOpened(false);
    approachLogged.current = false;
  }, [lead.id, open]);

  const draft = useDraft(open ? lead.id : null, audience, sender);
  useEffect(() => {
    if (draft.data) {
      setText(draft.data.whatsapp_body);
      if (!audience) setAudience(draft.data.audience);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draft.data]);

  useEffect(() => {
    const el = dialog.current;
    if (!el) return;
    if (open && !el.open) el.showModal();
    if (!open && el.open) el.close();
  }, [open]);

  const number = draft.data?.whatsapp_number || lead.whatsapp_number;
  const banner = draft.data ? apiUrl(draft.data.banner_url) : "";

  const sendViaQuickReply = () => {
    if (!number) return toast("This lead has no WhatsApp-capable mobile number", "error");
    if (!window.confirm(`Send the approved WhatsApp template to +${number} from the Dhampur Green number? This uses your QuickReply balance.`)) return;
    sendNow.mutate(
      { leadId: lead.id, createdBy: sender },
      {
        onSuccess: (r) => {
          toast(`WhatsApp sent to ${r.to} from the Dhampur Green number`);
          noteChatOpened();
          onClose();
        },
        onError: (e) => toast(e.message, "error"),
      },
    );
  };

  return (
    <dialog
      ref={dialog}
      onClose={(e) => e.target === e.currentTarget && onClose()}
      onClick={(e) => e.target === dialog.current && onClose()}
      aria-labelledby="wa-title"
      className="m-auto max-h-[94dvh] w-[min(560px,96vw)] rounded-2xl bg-surface p-0 text-fg shadow-2xl backdrop:bg-black/50 open:animate-in"
    >
      <header className="flex items-start justify-between gap-3 border-b border-border px-5 py-4">
        <div className="min-w-0">
          <h2 id="wa-title" className="flex items-center gap-2 font-display text-lg font-extrabold">
            <MessageCircle size={18} className="text-brand" /> WhatsApp with banner
          </h2>
          <p className="truncate text-xs text-muted">
            {lead.business_name} · {number ? `+${number}` : "no mobile number"}
          </p>
        </div>
        <button type="button" className="btn-icon" onClick={onClose} aria-label="Close">
          <X size={16} />
        </button>
      </header>

      <div className="space-y-3 overflow-y-auto p-5">
        <label className="block">
          <span className="mb-1 block text-xs font-bold text-muted">Template (business type)</span>
          <select className="field" value={audience ?? draft.data?.audience ?? ""} onChange={(e) => setAudience(e.target.value)}>
            {(status.data?.audiences ?? []).map((a) => (
              <option key={a.key} value={a.key}>
                {a.label}
                {a.key === lead.audience ? " · recommended" : ""}
              </option>
            ))}
          </select>
        </label>
        {banner && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={banner} alt="Banner that will be shared" className="w-full rounded-xl border border-border" />
        )}
        <label className="block">
          <span className="mb-1 flex justify-between text-xs font-bold text-muted">
            Message <span className="font-normal">{text.length} characters</span>
          </span>
          <textarea className="field h-auto min-h-32 py-2 leading-relaxed" value={text} maxLength={2000} onChange={(e) => setText(e.target.value)} />
        </label>
        <SenderHint company={status.data?.company} />
        {draft.data && (
          <WhatsAppBannerSend number={number} banner={banner} text={text} onOpened={chatOpenedManually} />
        )}
        {chatOpened && !approachLogged.current && (
          <button type="button" className="btn-primary w-full justify-center" onClick={markWhatsAppSent} disabled={logActivity.isPending}>
            {logActivity.isPending ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />}
            I sent it — mark Approached
          </button>
        )}
        <p className="text-xs text-muted">Opening the WhatsApp chat from here marks this lead Approached automatically.</p>
      </div>

      <footer className="flex flex-wrap justify-end gap-2 border-t border-border px-5 py-3">
        <button
          type="button"
          className="btn-ghost"
          onClick={async () => toast((await copyText(text)) ? "Message copied" : "Could not copy", "success")}
        >
          <ClipboardCopy size={15} /> Copy message
        </button>
        {quickReply.data?.ready && (
          <button type="button" className="btn-primary" onClick={sendViaQuickReply} disabled={!number || sendNow.isPending}>
            <MessageCircle size={15} /> {sendNow.isPending ? "Sending…" : "Send now (approved template)"}
          </button>
        )}
      </footer>
    </dialog>
  );
}

/** Click-to-chat sends from the WhatsApp logged in on this device: it must be +91 96508 94449. */
export function SenderHint({ company }: { company?: { company_phone: string; company_phone_2: string } }) {
  const phone = company?.company_phone || "+91 96508 94449";
  return (
    <p className="rounded-xl border border-brand/30 bg-brand-soft px-3 py-2 text-xs text-brand">
      <b>Send from {phone} only.</b> The chat opens in the WhatsApp that is logged in on this computer, so WhatsApp Desktop /
      WhatsApp Web must be logged in with {phone} (scan the QR code from that phone). If another number is logged in, log it out
      first: messages always go from whichever number is logged in.
    </p>
  );
}
