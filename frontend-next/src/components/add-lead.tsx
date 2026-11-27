"use client";

import { Loader2, UserPlus, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useAddLead, useOutreachStatus, useStates } from "@/lib/api";
import type { ManualLeadInput } from "@/lib/types";
import { useToast } from "./toast";

const EMPTY: ManualLeadInput = { source: "Phone call", business_name: "", contact_name: "", phone: "", email: "", city: "", state: "", audience: "", message: "" };

/** Record an enquiry that arrived by phone, IndiaMART, Amazon, an exhibition, a referral... */
export function AddLeadDialog({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (leadId: number) => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const toast = useToast();
  const status = useOutreachStatus();
  const states = useStates();
  const add = useAddLead();
  const [form, setForm] = useState<ManualLeadInput>(EMPTY);

  useEffect(() => {
    const el = dialog.current;
    if (!el) return;
    if (open && !el.open) el.showModal();
    if (!open && el.open) el.close();
  }, [open]);

  const set = (key: keyof ManualLeadInput) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
    setForm((f) => ({ ...f, [key]: e.target.value }));

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    if (!form.phone?.trim() && !form.email?.trim()) return toast("Add a phone number or an email", "error");
    if (!form.business_name?.trim() && !form.contact_name?.trim()) return toast("Add the business or contact name", "error");
    add.mutate(form, {
      onSuccess: (result) => {
        toast(result.created ? "Lead added — follow-up set for today" : "Matched an existing lead — enquiry added to it");
        setForm(EMPTY);
        onClose();
        onCreated(result.lead_id);
      },
      onError: (error) => toast(error.message, "error"),
    });
  };

  const sources = (status.data?.inbound_sources ?? ["Phone call"]).filter((s) => s !== "Inbound");

  return (
    <dialog
      ref={dialog}
      onClose={(e) => e.target === e.currentTarget && onClose()}
      onClick={(e) => e.target === dialog.current && onClose()}
      aria-labelledby="add-lead-title"
      className="m-auto max-h-[94dvh] w-[min(640px,96vw)] rounded-2xl bg-surface p-0 text-fg shadow-2xl backdrop:bg-black/50 open:animate-in"
    >
      <form onSubmit={submit}>
        <header className="flex items-start justify-between gap-3 border-b border-border px-5 py-4">
          <div>
            <h2 id="add-lead-title" className="flex items-center gap-2 font-display text-lg font-extrabold">
              <UserPlus size={18} className="text-brand" /> Add an enquiry
            </h2>
            <p className="text-xs text-muted">For buyers who reached you by phone, IndiaMART, Amazon, an exhibition or a referral.</p>
          </div>
          <button type="button" className="btn-icon" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </header>

        <div className="grid gap-3 p-5 sm:grid-cols-2">
          <label className="block">
            <span className="mb-1 block text-xs font-bold text-muted">Business name</span>
            <input className="field" value={form.business_name} onChange={set("business_name")} maxLength={200} placeholder="e.g. Sharma Sweets" />
          </label>
          <label className="block">
            <span className="mb-1 block text-xs font-bold text-muted">Contact person</span>
            <input className="field" value={form.contact_name} onChange={set("contact_name")} maxLength={120} placeholder="e.g. Vikas Sharma (Owner)" />
          </label>
          <label className="block">
            <span className="mb-1 block text-xs font-bold text-muted">Phone / WhatsApp</span>
            <input className="field" value={form.phone} onChange={set("phone")} inputMode="tel" maxLength={40} placeholder="98xxxxxxxx" />
          </label>
          <label className="block">
            <span className="mb-1 block text-xs font-bold text-muted">Email</span>
            <input className="field" type="email" value={form.email} onChange={set("email")} maxLength={200} placeholder="buyer@business.com" />
          </label>
          <label className="block">
            <span className="mb-1 block text-xs font-bold text-muted">City</span>
            <input className="field" value={form.city} onChange={set("city")} maxLength={100} placeholder="e.g. Dhampur" />
          </label>
          <label className="block">
            <span className="mb-1 block text-xs font-bold text-muted">State</span>
            <select className="field" value={form.state} onChange={set("state")}>
              <option value="">Select state</option>
              {(states.data?.states ?? []).map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="mb-1 block text-xs font-bold text-muted">Business type</span>
            <select className="field" value={form.audience} onChange={set("audience")}>
              <option value="">Detect from name</option>
              {(status.data?.audiences ?? []).map((a) => (
                <option key={a.key} value={a.key}>
                  {a.label}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="mb-1 block text-xs font-bold text-muted">Where did the enquiry come from?</span>
            <select className="field" value={form.source} onChange={set("source")}>
              {sources.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
          <label className="block sm:col-span-2">
            <span className="mb-1 block text-xs font-bold text-muted">Requirement / notes</span>
            <textarea className="field h-auto py-2" rows={3} value={form.message} onChange={set("message")} maxLength={2000} placeholder="e.g. Needs 500 kg brown sugar per month" />
          </label>
        </div>

        <footer className="flex justify-end gap-2 border-t border-border px-5 py-3">
          <button type="button" className="btn-ghost" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn-primary" disabled={add.isPending}>
            {add.isPending ? <Loader2 size={15} className="animate-spin" /> : <UserPlus size={15} />} Add lead
          </button>
        </footer>
      </form>
    </dialog>
  );
}
