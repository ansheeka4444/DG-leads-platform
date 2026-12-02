"use client";

import { CheckCircle2, Loader2, MessageCircle, Send, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { useOutreachStatus, useQuickReplyStatus, useSaveQuickReply, useTestQuickReply, useVerifyQuickReply } from "@/lib/api";
import { useToast } from "./toast";

/** Connect QuickReply so WhatsApp sends for real from the Dhampur Green number. */
export function QuickReplyConnect() {
  const toast = useToast();
  const status = useQuickReplyStatus();
  const save = useSaveQuickReply();
  const verify = useVerifyQuickReply();
  const test = useTestQuickReply();
  const [phone, setPhone] = useState("");
  const [clientId, setClientId] = useState("");
  const [secret, setSecret] = useState("");
  const [template, setTemplate] = useState("");
  // null means untouched: keep the saved setting. An explicit empty string
  // means this approved template has no body variables.
  const [params, setParams] = useState<string | null>(null);
  const outreach = useOutreachStatus();
  const [templates, setTemplates] = useState<Record<string, string>>({});
  const [media, setMedia] = useState("");
  const s = status.data;
  const check = verify.data;
  const runCheck = verify.mutate;

  // Check the saved login and template when the page opens (sends nothing).
  useEffect(() => {
    if (s?.configured) runCheck();
  }, [s?.configured, s?.template_id, runCheck]);

  const sendTest = () => {
    if (!window.confirm(`Send the approved template to ${phone.trim()} now? This uses your QuickReply balance.`)) return;
    test.mutate(phone.trim(), {
      onSuccess: (r) => toast(`Test WhatsApp sent to ${r.to}`),
      onError: (e) => toast(e.message, "error"),
    });
  };

  const submit = () => {
    const body: Parameters<typeof save.mutate>[0] = {};
    if (Object.keys(templates).length) body.templates = { ...(s?.templates ?? {}), ...templates };
    if (clientId.trim()) body.client_id = clientId.trim();
    if (secret.trim()) body.secret_key = secret.trim();
    if (template.trim()) body.template_id = template.trim();
    if (params !== null) body.template_params = params.trim();
    if (media.trim()) body.media_url = media.trim();
    save.mutate(body, {
      onSuccess: (r) => {
        setSecret("");
        setClientId("");
        setTemplate("");
        setParams(null);
        setTemplates({});
        verify.mutate(undefined, {
          onSuccess: (v) => toast(v.message, v.login && (v.template || !r.template_id) ? "success" : "error"),
        });
      },
      onError: (e) => toast(e.message, "error"),
    });
  };

  return (
    <section className="card p-5">
      <h2 className="flex items-center gap-2 font-display text-base font-bold">
        <MessageCircle size={17} className="text-brand" /> WhatsApp sending (QuickReply)
      </h2>
      <div className="mt-2 flex flex-wrap gap-2 text-xs font-semibold">
        {(
          [
            ["Login", check?.login],
            ["Template", check?.template],
          ] as const
        ).map(([label, ok]) => (
          <span key={label} className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 ${ok ? "bg-brand-soft text-brand" : "bg-warm-soft text-fg"}`}>
            {verify.isPending ? <Loader2 size={12} className="animate-spin" /> : ok ? <CheckCircle2 size={12} /> : <XCircle size={12} />}
            {label} {verify.isPending ? "checking…" : ok ? "works" : "not ready"}
          </span>
        ))}
      </div>
      {check && <p className="mt-2 text-sm text-muted">{check.message}</p>}
      {s?.ready && check?.template ? (
        <p className="mt-2 flex items-center gap-1.5 text-sm text-brand">
          <CheckCircle2 size={15} /> Connected. Template <b>{s.template_id}</b> sends from the Dhampur Green WhatsApp number.
        </p>
      ) : (
        <p className="mt-1 text-sm text-muted">
          Still needed: <b>{s?.missing.join(", ") || "a working template ID"}</b>. In QuickReply, open{" "}
          <b>Settings → Developers → API credentials</b> for the secret key, and in <b>Templates</b> click the 3 dots on an
          approved template → <b>Copy Template Id</b>.
        </p>
      )}
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <label className="block">
          <span className="mb-1 block text-xs font-bold text-muted">Client ID</span>
          <input className="field" autoComplete="off" placeholder={s?.configured ? "•••••• saved" : "Paste client ID"} value={clientId} onChange={(e) => setClientId(e.target.value)} />
        </label>
        <label className="block">
          <span className="mb-1 block text-xs font-bold text-muted">Secret key</span>
          <input className="field" type="password" autoComplete="off" placeholder={s && !s.missing.includes("secret key") ? "•••••• saved" : "Paste secret key"} value={secret} onChange={(e) => setSecret(e.target.value)} />
        </label>
        <label className="block">
          <span className="mb-1 block text-xs font-bold text-muted">Template ID</span>
          <input className="field" placeholder={s?.template_id || "e.g. 1531b8a3-cacb-…"} value={template} onChange={(e) => setTemplate(e.target.value)} />
        </label>
        <label className="block">
          <span className="mb-1 block text-xs font-bold text-muted">Template variables, in order</span>
          <input className="field" placeholder={(s?.params ?? []).join(",") || "No variables"} value={params ?? (s?.params ?? []).join(",")} onChange={(e) => setParams(e.target.value)} />
          <span className="mt-1 block text-[11px] text-muted">One per {"{{1}}, {{2}}"} in the template; leave empty if the template has no body variables.</span>
        </label>
        <label className="block">
          <span className="mb-1 block text-xs font-bold text-muted">Image URL (only for image templates)</span>
          <input className="field" placeholder="https://cdn.shopify.com/…/banner.jpg" value={media} onChange={(e) => setMedia(e.target.value)} />
        </label>
      </div>
      <details className="mt-3">
        <summary className="cursor-pointer text-sm font-semibold">Different template per business type (optional)</summary>
        <p className="mt-1 text-xs text-muted">Empty = the template above. They must use the same variables, in the same order.</p>
        <div className="mt-2 grid gap-2 sm:grid-cols-2">
          {(outreach.data?.audiences ?? []).map((a) => (
            <label key={a.key} className="block">
              <span className="mb-1 block text-xs text-muted">{a.label}</span>
              <input
                className="field"
                placeholder="Template ID"
                value={templates[a.key] ?? s?.templates?.[a.key] ?? ""}
                onChange={(e) => setTemplates((t) => ({ ...t, [a.key]: e.target.value.trim() }))}
              />
            </label>
          ))}
        </div>
      </details>
      <button type="button" className="btn-primary mt-3" disabled={save.isPending} onClick={submit}>
        {save.isPending && <Loader2 size={15} className="animate-spin" />} Save and check
      </button>
      {s?.ready && check?.template && (
        <div className="mt-4 flex flex-wrap items-end gap-2 border-t border-border pt-4">
          <label className="block">
            <span className="mb-1 block text-xs font-bold text-muted">Send a test to your own WhatsApp</span>
            <input className="field" inputMode="tel" placeholder="98xxxxxxxx" value={phone} onChange={(e) => setPhone(e.target.value)} />
          </label>
          <button type="button" className="btn-ghost" disabled={phone.replace(/\D/g, "").length < 10 || test.isPending} onClick={sendTest}>
            {test.isPending ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />} Send test
          </button>
        </div>
      )}
    </section>
  );
}
