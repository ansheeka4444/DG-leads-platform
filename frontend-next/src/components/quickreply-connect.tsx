"use client";

import { CheckCircle2, Loader2, MessageCircle } from "lucide-react";
import { useState } from "react";
import { useQuickReplyStatus, useSaveQuickReply } from "@/lib/api";
import { useToast } from "./toast";

/** Connect QuickReply so WhatsApp sends for real from the Dhampur Green number. */
export function QuickReplyConnect() {
  const toast = useToast();
  const status = useQuickReplyStatus();
  const save = useSaveQuickReply();
  const [secret, setSecret] = useState("");
  const [template, setTemplate] = useState("");
  const [params, setParams] = useState("");
  const [media, setMedia] = useState("");
  const s = status.data;

  const submit = () => {
    const body: Record<string, string> = {};
    if (secret.trim()) body.secret_key = secret.trim();
    if (template.trim()) body.template_id = template.trim();
    if (params.trim()) body.template_params = params.trim();
    if (media.trim()) body.media_url = media.trim();
    save.mutate(body, {
      onSuccess: (r) => {
        setSecret("");
        toast(r.message, r.ready ? "success" : "error");
      },
      onError: (e) => toast(e.message, "error"),
    });
  };

  return (
    <section className="card p-5">
      <h2 className="flex items-center gap-2 font-display text-base font-bold">
        <MessageCircle size={17} className="text-brand" /> WhatsApp sending (QuickReply)
      </h2>
      {s?.ready ? (
        <p className="mt-2 flex items-center gap-1.5 text-sm text-brand">
          <CheckCircle2 size={15} /> Connected. Template <b>{s.template_id}</b> sends from the Dhampur Green WhatsApp number.
        </p>
      ) : (
        <p className="mt-1 text-sm text-muted">
          Client ID saved. Still needed: <b>{s?.missing.join(", ") || "…"}</b>. In QuickReply, open{" "}
          <b>Settings → Developers → API credentials</b> for the secret key, and in <b>Templates</b> click the 3 dots on an
          approved template → <b>Copy Template Id</b>.
        </p>
      )}
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <label className="block">
          <span className="mb-1 block text-xs font-bold text-muted">Secret key</span>
          <input className="field" type="password" autoComplete="off" placeholder={s?.ready ? "•••••• saved" : "Paste secret key"} value={secret} onChange={(e) => setSecret(e.target.value)} />
        </label>
        <label className="block">
          <span className="mb-1 block text-xs font-bold text-muted">Template ID</span>
          <input className="field" placeholder={s?.template_id || "e.g. 1531b8a3-cacb-…"} value={template} onChange={(e) => setTemplate(e.target.value)} />
        </label>
        <label className="block">
          <span className="mb-1 block text-xs font-bold text-muted">Template variables, in order</span>
          <input className="field" placeholder={(s?.params ?? []).join(",") || "{greeting_name}"} value={params} onChange={(e) => setParams(e.target.value)} />
          <span className="mt-1 block text-[11px] text-muted">One per {"{{1}}, {{2}}"}… in the template, e.g. {"{greeting_name},{city}"}</span>
        </label>
        <label className="block">
          <span className="mb-1 block text-xs font-bold text-muted">Image URL (only for image templates)</span>
          <input className="field" placeholder="https://cdn.shopify.com/…/banner.jpg" value={media} onChange={(e) => setMedia(e.target.value)} />
        </label>
      </div>
      <button type="button" className="btn-primary mt-3" disabled={save.isPending} onClick={submit}>
        {save.isPending && <Loader2 size={15} className="animate-spin" />} Save
      </button>
    </section>
  );
}
