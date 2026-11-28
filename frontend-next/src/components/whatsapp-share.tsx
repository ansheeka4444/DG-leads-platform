"use client";

import { ClipboardCopy, MessageCircle, Share2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { apiUrl, useDraft, useOutreachStatus, useQuickReplyStatus, useSendWhatsApp } from "@/lib/api";
import { canShareFiles, copyImageToClipboard, copyText, shareImageWithText } from "@/lib/clipboard";
import type { Lead } from "@/lib/types";
import { useToast } from "./toast";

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
  const [audience, setAudience] = useState<string | null>(null);
  const [sender, setSender] = useState("");
  const [text, setText] = useState("");
  const [share, setShare] = useState(false);

  useEffect(() => {
    setSender(readAuthor());
    setShare(canShareFiles());
  }, []);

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

  const openChat = async () => {
    if (!number) return toast("This lead has no WhatsApp-capable mobile number", "error");
    const copied = banner ? await copyImageToClipboard(banner) : false;
    window.open(`https://wa.me/${number}?text=${encodeURIComponent(text)}`, "_blank", "noopener");
    toast(
      copied
        ? "Banner copied — in the WhatsApp chat press Ctrl+V to attach it, then send"
        : "Chat opened with your message — copying the banner is blocked here, attach it from the Templates page",
    );
    onOpened();
  };

  const sendViaQuickReply = () => {
    if (!number) return toast("This lead has no WhatsApp-capable mobile number", "error");
    if (!window.confirm(`Send the approved WhatsApp template to +${number} from the Dhampur Green number? This uses your QuickReply balance.`)) return;
    sendNow.mutate(
      { leadId: lead.id, createdBy: sender },
      {
        onSuccess: (r) => {
          toast(`WhatsApp sent to ${r.to} from the Dhampur Green number`);
          onOpened();
          onClose();
        },
        onError: (e) => toast(e.message, "error"),
      },
    );
  };

  const shareSheet = async () => {
    const ok = await shareImageWithText(banner, text, "Dhampur Green");
    if (ok) onOpened();
    else toast("Sharing is not available on this device", "error");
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
        <ol className="list-decimal space-y-0.5 pl-5 text-xs text-muted">
          <li>Click “Copy banner &amp; open chat” — WhatsApp opens with the message typed in.</li>
          <li>In the chat press Ctrl+V to attach the banner, then send.</li>
          <li>Back here, log the approach in the Outreach panel (WhatsApp is pre-selected).</li>
        </ol>
      </div>

      <footer className="flex flex-wrap justify-end gap-2 border-t border-border px-5 py-3">
        <button
          type="button"
          className="btn-ghost"
          onClick={async () => toast((await copyText(text)) ? "Message copied" : "Could not copy", "success")}
        >
          <ClipboardCopy size={15} /> Copy message
        </button>
        {share && (
          <button type="button" className="btn-ghost" onClick={() => void shareSheet()}>
            <Share2 size={15} /> Share…
          </button>
        )}
        <button
          type="button"
          className={quickReply.data?.ready ? "btn-ghost" : "btn-primary"}
          onClick={() => void openChat()}
          disabled={!draft.data || !number}
        >
          <MessageCircle size={15} /> Copy banner &amp; open chat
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

/** wa.me opens the WhatsApp logged in on this device: it must be a banner number. */
export function SenderHint({ company }: { company?: { company_phone: string; company_phone_2: string } }) {
  const phones = [company?.company_phone || "+91 96508 94449", company?.company_phone_2 || "+91 98183 62962"];
  return (
    <p className="rounded-xl border border-brand/30 bg-brand-soft px-3 py-2 text-xs text-brand">
      <b>Send from Dhampur Green&apos;s WhatsApp:</b> {phones.join(" or ")}. The chat opens in the WhatsApp that is logged in on
      this computer / phone, so log WhatsApp Web or WhatsApp Desktop in with one of these numbers (scan the QR code from that phone).
    </p>
  );
}
