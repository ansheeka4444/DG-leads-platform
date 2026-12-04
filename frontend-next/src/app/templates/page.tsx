"use client";

import { Check, FlaskConical, ImageUp, Loader2, Mail, MessageCircle, RotateCcw, Send, Trash2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  apiUrl,
  useBannerMutation,
  useEmailPreview,
  useOutreachStatus,
  useResetTemplate,
  useSaveTemplate,
  useTemplates,
} from "@/lib/api";
import type { MessageTemplate } from "@/lib/types";
import { useDebouncedCallback } from "@/lib/use-url-state";
import { GmailConnect } from "@/components/gmail-connect";
import { QuickReplyConnect } from "@/components/quickreply-connect";
import { useToast } from "@/components/toast";
import { cn, PageHeader } from "@/components/ui";

const PLACEHOLDERS: Array<[string, string]> = [
  ["{greeting_name}", "Contact name, or “<Business> Team”"],
  ["{business_name}", "Lead's business name"],
  ["{contact_name}", "Decision maker (if saved)"],
  ["{city}", "Lead's city"],
  ["{sender_name}", "Your name / Team Dhampur Green"],
  ["{company_phone}", "+91 96508 94449"],
  ["{company_email}", "care@dhampurgreen.com"],
];

const SAMPLE: Record<string, string> = {
  greeting_name: "Shree Sweets Team",
  business_name: "Shree Sweets",
  contact_name: "",
  city: "Lucknow",
  sender_name: "Team Dhampur Green",
  company_phone: "+91 96508 94449",
  company_phone_2: "+91 98183 62962",
  company_email: "care@dhampurgreen.com",
  business_type: "sweets & confectionery",
};

const fillSample = (text: string) => text.replace(/\{(\w+)\}/g, (m, key: string) => SAMPLE[key] ?? m);

function BannerCard({ audience, title, hint, custom }: { audience: string; title: string; hint: string; custom: boolean }) {
  const toast = useToast();
  const banner = useBannerMutation();
  const input = useRef<HTMLInputElement>(null);
  const [version, setVersion] = useState(0);

  const upload = (file: File | null) =>
    banner.mutate(
      { audience, file },
      {
        onSuccess: () => {
          setVersion(Date.now());
          toast(file ? "Banner updated" : "Custom banner removed");
        },
        onError: (error) => toast(error.message, "error"),
      },
    );

  return (
    <div className="rounded-2xl border border-border p-4">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div>
          <h3 className="text-sm font-bold">{title}</h3>
          <p className="text-xs text-muted">{hint}</p>
        </div>
        {custom && <span className="rounded-md bg-brand-soft px-1.5 py-0.5 text-[11px] font-bold text-brand">Custom</span>}
      </div>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={`${apiUrl(`/outreach/banner/${audience}`)}?v=${version}`} alt={`${title} preview`} className="w-full rounded-xl border border-border" />
      <input ref={input} type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={(e) => upload(e.target.files?.[0] ?? null)} />
      <div className="mt-3 flex flex-wrap gap-2">
        <button type="button" className="btn-ghost h-9" onClick={() => input.current?.click()} disabled={banner.isPending}>
          {banner.isPending ? <Loader2 size={14} className="animate-spin" /> : <ImageUp size={14} />} Upload banner
        </button>
        {custom && (
          <button type="button" className="btn-ghost h-9" onClick={() => upload(null)} disabled={banner.isPending}>
            <Trash2 size={14} /> Remove custom
          </button>
        )}
      </div>
    </div>
  );
}

function Editor({ template, defaultBannerCustom }: { template: MessageTemplate; defaultBannerCustom: boolean }) {
  const toast = useToast();
  const save = useSaveTemplate();
  const reset = useResetTemplate();
  const [subject, setSubject] = useState(template.email_subject);
  const [body, setBody] = useState(template.email_body);
  const [whatsapp, setWhatsapp] = useState(template.whatsapp_body);
  const [previewBody, setPreviewBody] = useState(fillSample(template.email_body));

  useEffect(() => {
    setSubject(template.email_subject);
    setBody(template.email_body);
    setWhatsapp(template.whatsapp_body);
    setPreviewBody(fillSample(template.email_body));
  }, [template]);

  const updatePreview = useDebouncedCallback((text: string) => setPreviewBody(fillSample(text)), 400);
  const preview = useEmailPreview(template.audience, previewBody);
  const dirty = subject !== template.email_subject || body !== template.email_body || whatsapp !== template.whatsapp_body;

  const submit = () =>
    save.mutate(
      { audience: template.audience, body: { email_subject: subject, email_body: body, whatsapp_body: whatsapp } },
      { onSuccess: () => toast(`${template.short} template saved`), onError: (e) => toast(e.message, "error") },
    );

  return (
    <div className="grid gap-5 2xl:grid-cols-[1fr_1fr]">
      <div className="space-y-4">
        <section className="card p-5">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 font-display text-base font-bold">
              <Mail size={17} className="text-brand" /> Email · {template.label}
            </h2>
            {template.customised && <span className="rounded-md bg-brand-soft px-1.5 py-0.5 text-[11px] font-bold text-brand">Edited</span>}
          </div>
          {template.persona && (
            <div className="mb-4 space-y-1.5 rounded-xl bg-surface-2 p-3 text-xs leading-relaxed">
              <p>
                <b>Persona {template.persona.num} · {template.persona.cluster} · {template.persona.priority}</b> · {template.persona.who}
              </p>
              <p>
                <b>Reaches:</b> {template.persona.reach}
              </p>
              <p>
                <b>Headline:</b> {template.persona.headline} <b>Key message:</b> {template.persona.key_message}
              </p>
              <p>
                <b>Hero products:</b> {template.persona.hero_products.join(", ")}
              </p>
              <p>
                <b>Offered to the business:</b> {template.persona.signature}
              </p>
              <p className="text-hot">
                <b>Watch-outs (FSSAI):</b> {template.persona.watch_outs}
              </p>
            </div>
          )}
          <label className="block">
            <span className="mb-1 block text-xs font-bold text-muted">Subject</span>
            <input className="field" value={subject} maxLength={200} onChange={(e) => setSubject(e.target.value)} />
          </label>
          <label className="mt-3 block">
            <span className="mb-1 flex justify-between text-xs font-bold text-muted">
              Message <span className="font-normal">“- ” lines become bullets</span>
            </span>
            <textarea
              className="field h-auto min-h-80 py-2 leading-relaxed"
              value={body}
              maxLength={8000}
              onChange={(e) => {
                setBody(e.target.value);
                updatePreview(e.target.value);
              }}
            />
          </label>
          <h3 className="mt-5 mb-1 flex items-center gap-2 text-sm font-bold">
            <MessageCircle size={15} className="text-brand" /> WhatsApp message
          </h3>
          <textarea className="field h-auto min-h-28 py-2 leading-relaxed" value={whatsapp} maxLength={2000} onChange={(e) => setWhatsapp(e.target.value)} />
          <p className="mt-1 text-[11px] text-muted">{whatsapp.length} characters · sent with the banner pasted into the chat</p>

          <div className="mt-4 flex flex-wrap gap-2">
            <button type="button" className="btn-primary" onClick={submit} disabled={!dirty || save.isPending}>
              {save.isPending ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />} Save template
            </button>
            {template.customised && (
              <button
                type="button"
                className="btn-ghost"
                onClick={() =>
                  reset.mutate(template.audience, {
                    onSuccess: () => toast("Restored the default text"),
                    onError: (e) => toast(e.message, "error"),
                  })
                }
              >
                <RotateCcw size={15} /> Restore default
              </button>
            )}
          </div>
        </section>

        <section className="card p-5">
          <h3 className="mb-2 text-sm font-bold">Placeholders</h3>
          <p className="mb-3 text-xs text-muted">Filled in automatically for every lead.</p>
          <dl className="grid gap-1.5 text-xs sm:grid-cols-2">
            {PLACEHOLDERS.map(([key, meaning]) => (
              <div key={key} className="flex items-center gap-2 rounded-lg bg-surface-2 px-2.5 py-1.5">
                <code className="font-semibold text-brand">{key}</code>
                <span className="text-muted">{meaning}</span>
              </div>
            ))}
          </dl>
        </section>
      </div>

      <div className="space-y-4">
        <section className="card flex min-h-[620px] flex-col p-5">
          <h3 className="mb-2 text-sm font-bold">Preview (sample: Shree Sweets, Lucknow)</h3>
          <iframe
            title="Template preview"
            sandbox=""
            srcDoc={(preview.data?.html ?? "").replaceAll('src="/outreach/', `src="${apiUrl("/outreach/")}`)}
            className={cn("min-h-0 flex-1 rounded-xl border border-border bg-white", preview.isFetching && "opacity-70")}
          />
        </section>
        <BannerCard
          audience={template.audience}
          title={`Banner for ${template.short}`}
          hint={template.has_custom_banner ? "Used for this business type only" : "Using the shared banner — upload one made for this business type"}
          custom={template.has_custom_banner}
        />
        <BannerCard audience="default" title="Shared banner" hint="Used for every business type without its own banner" custom={defaultBannerCustom} />
      </div>
    </div>
  );
}

export default function TemplatesPage() {
  const templates = useTemplates();
  const status = useOutreachStatus();
  const [selected, setSelected] = useState("bakery");
  // /templates/?key=home_baker opens that persona's pitch (link from the Personas page).
  useEffect(() => {
    const key = new URLSearchParams(window.location.search).get("key");
    if (key) setSelected(key);
  }, []);
  const items = templates.data?.items ?? [];
  const current = useMemo(() => items.find((t) => t.audience === selected) ?? items[0], [items, selected]);

  return (
    <>
      <PageHeader
        title="Message templates"
        description="Every lead gets the email, WhatsApp message and banner of its consumer persona (Dhampur Green Communication Kit). Business-type templates are used when you pick one by hand."
      />

      <div className="mb-5">
        <GmailConnect />
        <QuickReplyConnect />
      </div>

      <div className="grid gap-5 lg:grid-cols-[260px_1fr]">
        <nav aria-label="Business types" className="card h-fit p-2">
          {templates.isPending && Array.from({ length: 6 }, (_, i) => <div key={i} className="skeleton m-1 h-10" />)}
          {items.map((t, i) => (
            <div key={t.audience}>
              {(i === 0 || items[i - 1]?.kind !== t.kind) && (
                <div className="px-3 pt-3 pb-1 text-[11px] font-bold tracking-wide text-muted uppercase">
                  {t.kind === "persona" ? "Consumer personas · Communication Kit" : "Business types"}
                </div>
              )}
            <button
              key={t.audience}
              type="button"
              onClick={() => setSelected(t.audience)}
              aria-current={current?.audience === t.audience ? "true" : undefined}
              className={cn(
                "flex w-full items-center justify-between gap-2 rounded-xl px-3 py-2.5 text-left text-sm transition",
                current?.audience === t.audience ? "bg-brand-soft font-semibold text-brand" : "text-muted hover:bg-surface-2 hover:text-fg",
              )}
            >
              <span>
                {t.persona ? `${t.persona.num}. ` : ""}
                {t.label}
                {t.persona?.priority === "Start here" && <span className="ml-1 text-[10px] font-bold text-brand">★</span>}
              </span>
              <span className="flex gap-1">
                {t.customised && <span className="size-2 rounded-full bg-brand" title="Text edited" />}
                {t.has_custom_banner && <ImageUp size={12} />}
              </span>
            </button>
            </div>
          ))}
        </nav>

        {current && <Editor template={current} defaultBannerCustom={Boolean(status.data?.default_banner_custom)} />}
      </div>
    </>
  );
}
