"use client";

import { Check, ExternalLink, Network, SkipForward, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useLogActivity, type DecisionMakerRow } from "@/lib/api";
import { copyText } from "@/lib/clipboard";
import { formatNumber, safeHttpUrl } from "@/lib/format";
import { useToast } from "./toast";
import { ProgressBar } from "./ui";

const DEFAULT_MESSAGE =
  "Hello {first_name}, I'm reaching out from Dhampur Green (sugar heritage since 1933). We supply sulphur-free sugar, " +
  "brown sugar and jaggery to {company} and similar businesses, with consistent quality and reliable bulk supply. " +
  "Would you be open to a quick chat or to receiving our catalogue? Call / WhatsApp +91 96508 94449.";

function personalise(template: string, p: DecisionMakerRow) {
  const first = (p.name || "").trim().split(/\s+/)[0] || "there";
  return template.replaceAll("{first_name}", first).replaceAll("{company}", p.business_name || p.employer || "your company");
}

/**
 * LinkedIn has no official way to message many people at once, and bulk
 * automation gets accounts restricted. This queue keeps it to one click per
 * person: copy the personalised message, open the profile, paste, send, next.
 */
export function LinkedInQueue({ people, open, onClose }: { people: DecisionMakerRow[]; open: boolean; onClose: () => void }) {
  const toast = useToast();
  const log = useLogActivity();
  const dialog = useRef<HTMLDialogElement>(null);
  const queue = useMemo(() => people.filter((p) => safeHttpUrl(p.linkedin_url)), [people]);
  const [index, setIndex] = useState(0);
  const [template, setTemplate] = useState(DEFAULT_MESSAGE);
  const [sent, setSent] = useState(0);
  const current = queue[index];

  useEffect(() => {
    const el = dialog.current;
    if (!el) return;
    if (open && !el.open) {
      setIndex(0);
      setSent(0);
      el.showModal();
    }
    if (!open && el.open) el.close();
  }, [open]);

  const message = current ? personalise(template, current) : "";

  const openProfile = async () => {
    if (!current) return;
    const copied = await copyText(message);
    window.open(safeHttpUrl(current.linkedin_url)!, "_blank", "noopener");
    toast(copied ? "Message copied: on LinkedIn click Message (or Connect → Add a note), paste with Ctrl+V and send" : "Profile opened");
  };

  const markSent = () => {
    if (!current) return;
    log.mutate(
      {
        id: current.lead_id,
        body: { activity_type: "APPROACH", channel: "SOCIAL", notes: `LinkedIn message to ${current.name} (${current.title})` },
      },
      {
        onSuccess: () => {
          setSent((n) => n + 1);
          setIndex((i) => i + 1);
        },
        onError: (e) => toast(e.message, "error"),
      },
    );
  };

  return (
    <dialog
      ref={dialog}
      onClose={(e) => e.target === e.currentTarget && onClose()}
      aria-labelledby="li-title"
      className="m-auto max-h-[94dvh] w-[min(620px,96vw)] rounded-2xl bg-surface p-0 text-fg shadow-2xl backdrop:bg-black/50"
    >
      <header className="flex items-start justify-between gap-3 border-b border-border px-5 py-4">
        <div>
          <h2 id="li-title" className="flex items-center gap-2 font-display text-lg font-extrabold">
            <Network size={18} className="text-b2b" /> LinkedIn queue
          </h2>
          <p className="text-xs text-muted">
            {formatNumber(queue.length)} decision makers with a LinkedIn profile · {formatNumber(sent)} messaged this session
          </p>
        </div>
        <button type="button" className="btn-icon" onClick={onClose} aria-label="Close">
          <X size={16} />
        </button>
      </header>

      <div className="space-y-4 overflow-y-auto p-5">
        <ProgressBar value={queue.length ? Math.round((100 * index) / queue.length) : 0} />
        {current ? (
          <>
            <div className="rounded-2xl border border-border p-4">
              <div className="font-display text-base font-bold">{current.name}</div>
              <div className="text-sm text-muted">
                {current.title} · {current.business_name}
                {current.location ? ` · ${current.location}` : ""}
              </div>
            </div>
            <label className="block">
              <span className="mb-1 block text-xs font-bold text-muted">Message template ({"{first_name}"} and {"{company}"} are filled in)</span>
              <textarea className="field h-auto min-h-28 py-2 text-sm leading-relaxed" value={template} onChange={(e) => setTemplate(e.target.value)} />
            </label>
            <p className="rounded-xl bg-surface-2 p-3 text-sm">{message}</p>
            <div className="flex flex-wrap justify-end gap-2">
              <button type="button" className="btn-ghost" onClick={() => setIndex((i) => i + 1)}>
                <SkipForward size={15} /> Skip
              </button>
              <button type="button" className="btn-ghost" onClick={() => void openProfile()}>
                <ExternalLink size={15} /> Copy message &amp; open profile
              </button>
              <button type="button" className="btn-primary" onClick={markSent} disabled={log.isPending}>
                <Check size={15} /> Sent, next
              </button>
            </div>
            <p className="text-[11px] text-muted">
              Keep it to a few dozen a day. LinkedIn restricts accounts that send many identical messages quickly.
            </p>
          </>
        ) : (
          <div className="py-8 text-center">
            <Check size={28} className="mx-auto text-brand" />
            <p className="mt-2 font-display text-lg font-bold">Queue finished</p>
            <p className="text-sm text-muted">{formatNumber(sent)} decision makers messaged. They show as Approached in the Portfolio.</p>
          </div>
        )}
      </div>
    </dialog>
  );
}
