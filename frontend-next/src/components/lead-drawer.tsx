"use client";

import { Crown, ExternalLink, FileText, Globe, Mail, MapPin, MessageCircle, Phone, Search, Share2, ShieldCheck, Sparkles, Star, Wheat, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useArchiveLead, useLead, useSendPriceList } from "@/lib/api";
import { useToast } from "./toast";
import { humanize, safeHttpUrl, SEGMENT_META } from "@/lib/format";
import { PERSONA_LABELS } from "@/lib/personas";
import type { Channel, Lead } from "@/lib/types";
import { ComposeEmail } from "./compose-email";
import { DecisionMakers } from "./decision-makers";
import { OutreachPanel } from "./outreach-panel";
import { WhatsAppShare } from "./whatsapp-share";
import { FitMeter, ReachIndicator, SegmentBadge, StageBadge } from "./ui";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/** Opens Gmail compose with Dhampur Green's introduction template. */
export function gmailComposeUrl(lead: Pick<Lead, "email" | "business_name">) {
  const email = String(lead.email ?? "").trim();
  const subject = "Together, We Grow | Introducing Dhampur Green";
  const body = `Dear ${lead.business_name || "Team"} Team,

Greetings from Dhampur Green!

At Dhampur Green, we believe every step towards a better tomorrow begins with people.

From supporting farmers in the fields to empowering women and nurturing communities, we believe growth is meaningful when it creates value for everyone.

We would love to introduce our work and explore how we could connect with your business.

Together, We Grow.

Growing Goodness. Creating Impact. Together.

Regards,
Team Dhampur Green
care@dhampurgreen.com`;
  return (
    `https://mail.google.com/mail/?view=cm&fs=1&to=${encodeURIComponent(email)}` +
    `&su=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}` +
    `&authuser=${encodeURIComponent("care@dhampurgreen.com")}`
  );
}

export const hasValidEmail = (lead: Pick<Lead, "email">) => EMAIL_RE.test(String(lead.email ?? "").trim());

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0 rounded-xl bg-surface-2 px-3.5 py-3">
      <dt className="text-[11px] font-medium text-muted">{label}</dt>
      <dd className="mt-1 break-words text-sm font-semibold">{children || <span className="font-normal text-muted">Not available</span>}</dd>
    </div>
  );
}

export type LeadAction = "email" | "whatsapp" | "";

export function LeadDrawer({
  leadId,
  onClose,
  initialAction = "",
  onActionConsumed,
}: {
  leadId: number | null;
  onClose: () => void;
  /** Open the email / WhatsApp composer straight away (e.g. from a table button). */
  initialAction?: LeadAction;
  onActionConsumed?: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const { data, isPending, error } = useLead(leadId);
  const [suggested, setSuggested] = useState<Channel | null>(null);
  const [composer, setComposer] = useState<LeadAction>("");

  useEffect(() => {
    setSuggested(null);
    setComposer("");
  }, [leadId]);

  useEffect(() => {
    if (initialAction && data?.lead) {
      setComposer(initialAction);
      onActionConsumed?.();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialAction, data?.lead?.id]);

  useEffect(() => {
    const el = dialog.current;
    if (!el) return;
    if (leadId !== null && !el.open) el.showModal();
    if (leadId === null && el.open) el.close();
  }, [leadId]);

  const lead = data?.lead;
  const website = safeHttpUrl(lead?.website);

  return (
    <dialog
      ref={dialog}
      onClose={(e) => e.target === e.currentTarget && onClose()}
      onClick={(e) => e.target === dialog.current && onClose()}
      aria-labelledby="lead-title"
      className="fixed inset-y-0 right-0 left-auto m-0 h-dvh max-h-dvh w-full max-w-2xl bg-transparent p-0 text-fg backdrop:bg-black/45 backdrop:backdrop-blur-[2px] open:animate-in"
    >
      <div className="flex h-full flex-col border-l border-border bg-surface shadow-2xl">
        <header className="flex items-start justify-between gap-4 border-b border-border p-5">
          <div className="min-w-0">
            <span className="text-[10px] font-bold tracking-[0.16em] text-brand">BUSINESS PROFILE</span>
            {isPending ? (
              <div className="skeleton mt-2 h-7 w-56" />
            ) : (
              <h2 id="lead-title" className="mt-1 font-display text-xl font-extrabold leading-tight">
                {lead?.business_name || "Lead details"}
              </h2>
            )}
            {lead && (
              <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted">
                <SegmentBadge segment={lead.segment} />
                <StageBadge stage={lead.outreach_status} outcome={lead.outreach_outcome} />
                <span className="font-semibold text-fg">{lead.audience_label}</span>
                <span>· {humanize(lead.category)}</span>
                <span className="inline-flex items-center gap-1">
                  <MapPin size={12} />
                  {[lead.city_name, lead.state_name].filter(Boolean).join(", ") || "Location unknown"}
                </span>
              </div>
            )}
          </div>
          <button type="button" className="btn-icon shrink-0" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </header>

        <div className="flex-1 space-y-5 overflow-y-auto p-5">
          {error && <p className="rounded-xl bg-hot-soft p-3 text-sm text-hot">{error.message}</p>}
          {isPending && Array.from({ length: 4 }, (_, i) => <div key={i} className="skeleton h-16" />)}

          {lead && (
            <>
              <div className="flex flex-wrap gap-2">
                {lead.phone && (
                  <a href={`tel:${lead.phone}`} onClick={() => setSuggested("CALL")} className="btn-primary">
                    <Phone size={15} /> Call {lead.phone}
                  </a>
                )}
                {lead.contact_phone && lead.contact_phone !== lead.phone && (
                  <a href={`tel:${lead.contact_phone}`} onClick={() => setSuggested("CALL")} className="btn-primary">
                    <Phone size={15} /> Call {lead.contact_person || "decision maker"}
                  </a>
                )}
                {lead.whatsapp_number && (
                  <button type="button" onClick={() => setComposer("whatsapp")} className="btn-ghost">
                    <MessageCircle size={15} /> WhatsApp with banner
                  </button>
                )}
                <button type="button" onClick={() => setComposer("email")} className="btn-ghost">
                  <Mail size={15} /> Email with banner
                </button>
                {lead.outreach_status === "REVERTED" && lead.outreach_outcome !== "NOT_INTERESTED" && (
                  <PriceListButton leadId={lead.id} />
                )}
                {website && (
                  <a href={website} target="_blank" rel="noopener" className="btn-ghost">
                    <Globe size={15} /> Website
                  </a>
                )}
                <RemoveButton lead={lead} />
              </div>
              {lead.archived ? (
                <p className="rounded-xl bg-hot-soft px-3 py-2 text-xs text-hot">
                  Removed from the dashboard: {lead.archived_reason || "not a buyer"}. Use “Restore lead” to bring it back.
                </p>
              ) : null}

              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-surface-2 px-3.5 py-2.5">
                <span className="text-xs font-semibold text-muted">Reachability</span>
                <ReachIndicator score={lead.reach_score} channels={lead.reach_channels} />
              </div>

              <OutreachPanel leadId={lead.id} suggestedChannel={suggested} />

              <section className="rounded-2xl border border-border p-4">
                <div className="flex items-center justify-between gap-3">
                  <h3 className="flex items-center gap-2 font-display text-sm font-bold">
                    <Sparkles size={15} className="text-hot" /> Buyer fit
                  </h3>
                  <FitMeter score={lead.buyer_fit_score} tier={lead.buyer_fit_tier} />
                </div>
                {(() => {
                  const persona = lead.persona ? PERSONA_LABELS[lead.persona] : undefined;
                  return persona ? (
                    <p className="mt-3 rounded-xl bg-brand-soft px-3 py-2 text-xs text-brand">
                      <b>
                        Persona {persona.num}. {persona.label}
                      </b>{" "}
                      · {persona.priority} · emails use this persona&apos;s pitch and banner
                    </p>
                  ) : null;
                })()}
                {lead.quality_grade && (
                  <p className="mt-3 rounded-xl bg-surface-2 px-3 py-2 text-xs">
                    <b>Reply chance {lead.quality_grade}</b>
                    {(lead.quality_reasons ?? []).length > 0 && <span className="text-muted"> · {(lead.quality_reasons ?? []).join(" · ")}</span>}
                  </p>
                )}
                {lead.buyer_fit_reasons.length > 0 && (
                  <ul className="mt-3 space-y-1.5 text-sm text-muted">
                    {lead.buyer_fit_reasons.map((reason) => (
                      <li key={reason} className="flex gap-2">
                        <span className="mt-2 size-1.5 shrink-0 rounded-full bg-brand" />
                        {reason}
                      </li>
                    ))}
                  </ul>
                )}
                {lead.ingredient_user && (
                  <p className="mt-3 flex items-center gap-2 rounded-xl bg-brand-soft px-3 py-2 text-xs font-semibold text-brand">
                    <Wheat size={14} />
                    {lead.web_signals?.includes("dhampur")
                      ? "Its website mentions Dhampur products — likely an existing or past user."
                      : "Ingredient user: makes products with sugar / jaggery."}
                  </p>
                )}
                {(lead.web_signals ?? []).filter((w) => w !== "dhampur").length > 0 && (
                  <p className="mt-2 text-xs text-muted">
                    <b className="text-fg">On its website:</b> {(lead.web_signals ?? []).filter((w) => w !== "dhampur").join(", ")}
                  </p>
                )}
                {lead.buyer_fit_keywords.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {lead.buyer_fit_keywords.map((k) => (
                      <span key={k} className="rounded-md bg-brand-soft px-2 py-0.5 text-[11px] font-semibold text-brand">
                        {k}
                      </span>
                    ))}
                  </div>
                )}
              </section>

              {((lead.size_reasons ?? []).length > 0 || (lead.review_count ?? 0) > 0) && (
                <section className="rounded-2xl border border-border p-4">
                  <div className="flex items-center justify-between gap-3">
                    <h3 className="flex items-center gap-2 font-display text-sm font-bold">
                      <Crown size={15} className="text-hot" /> Buyer size
                    </h3>
                    <span className="text-xs font-bold text-muted">
                      {lead.size_score ?? 0}/100{lead.big_buyer ? " · Big buyer" : ""}
                    </span>
                  </div>
                  {(lead.review_count ?? 0) > 0 && (
                    <p className="mt-2 flex items-center gap-1 text-xs text-muted">
                      <Star size={12} className="text-hot" /> {lead.rating ?? "-"} on Google Maps · {lead.review_count?.toLocaleString("en-IN")} reviews
                    </p>
                  )}
                  <ul className="mt-2 space-y-1 text-sm text-muted">
                    {(lead.size_reasons ?? []).map((reason) => (
                      <li key={reason} className="flex gap-2">
                        <span className="mt-2 size-1.5 shrink-0 rounded-full bg-hot" />
                        {reason}
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              <DecisionMakers leadId={lead.id} />

              <SocialSection lead={lead} />

              <dl className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                <Field label="Segment">{`${SEGMENT_META[lead.segment].title} · ${SEGMENT_META[lead.segment].subtitle}`}</Field>
                <Field label="Category">{humanize(lead.category)}</Field>
                <Field label="City">{lead.city_name}</Field>
                <Field label="State">{lead.state_name}</Field>
                <div className="sm:col-span-2">
                  <Field label="Address">{lead.address}</Field>
                </div>
                <Field label="Phone">{lead.phone}</Field>
                <Field label="Email">{lead.email}</Field>
                <Field label="Contact confidence">{lead.confidence && `${lead.confidence} (${lead.score ?? 0}/100)`}</Field>
                <Field label="Source">
                  {safeHttpUrl(lead.source_url) ? (
                    <a href={safeHttpUrl(lead.source_url)!} target="_blank" rel="noopener" className="inline-flex items-center gap-1 text-brand hover:underline">
                      {lead.source_name || "Source"} <ExternalLink size={12} />
                    </a>
                  ) : (
                    lead.source_name
                  )}
                </Field>
              </dl>

              <section>
                <h3 className="mb-2 flex items-center gap-2 font-display text-sm font-bold">
                  <ShieldCheck size={15} className="text-brand" /> Contact evidence ({data.evidence.length})
                </h3>
                {data.evidence.length === 0 ? (
                  <p className="text-sm text-muted">No crawled contact evidence for this lead.</p>
                ) : (
                  <ul className="space-y-2">
                    {data.evidence.map((item) => {
                      const source = safeHttpUrl(item.source_url);
                      return (
                        <li key={item.id} className="rounded-xl border border-border p-3 text-sm">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <strong className="break-all">
                              {item.contact_type}: {item.contact_value}
                            </strong>
                            <span className="rounded-md bg-surface-2 px-1.5 py-0.5 text-[11px] font-semibold text-muted">{item.status}</span>
                          </div>
                          {item.context && <p className="mt-1 text-xs text-muted">{item.context}</p>}
                          {source && (
                            <a href={source} target="_blank" rel="noopener" className="mt-1 inline-flex items-center gap-1 text-xs text-brand hover:underline">
                              View source <ExternalLink size={11} />
                            </a>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                )}
              </section>
            </>
          )}
        </div>
      </div>
      {lead && (
        <>
          <ComposeEmail lead={lead} open={composer === "email"} onClose={() => setComposer("")} />
          <WhatsAppShare
            lead={lead}
            open={composer === "whatsapp"}
            onClose={() => setComposer("")}
            onOpened={() => setSuggested("WHATSAPP")}
          />
        </>
      )}
    </dialog>
  );
}


const PLATFORMS: Array<[RegExp, string]> = [
  [/linkedin\.com/i, "LinkedIn"],
  [/instagram\.com/i, "Instagram"],
  [/facebook\.com|fb\.com/i, "Facebook"],
  [/youtube\.com|youtu\.be/i, "YouTube"],
  [/(^|\/\/)(www\.)?(x|twitter)\.com/i, "X / Twitter"],
  [/wa\.me|whatsapp\.com/i, "WhatsApp"],
];

function platformOf(url: string) {
  return PLATFORMS.find(([re]) => re.test(url))?.[1] ?? "Profile";
}

/**
 * Social profiles the business publishes on its own website, plus one-click
 * searches to find the owner / purchase manager on LinkedIn and the brand on
 * Instagram & Facebook (opened in your own logged-in browser).
 */
function SocialSection({ lead }: { lead: Lead }) {
  const name = (lead.business_name || "").trim();
  const place = [lead.city_name, lead.state_name].filter(Boolean)[0] || "";
  const q = encodeURIComponent;
  const profiles = (lead.social_links || []).map((u) => [u, safeHttpUrl(u)] as const).filter(([, safe]) => safe);
  const searches = name
    ? [
        ["Owner / purchase manager on LinkedIn", `https://www.linkedin.com/search/results/people/?keywords=${q(`${name} ${place}`.trim())}`],
        ["Company on LinkedIn", `https://www.linkedin.com/search/results/companies/?keywords=${q(name)}`],
        ["Instagram page", `https://www.google.com/search?q=${q(`"${name}" ${place} site:instagram.com`)}`],
        ["Facebook page", `https://www.google.com/search?q=${q(`"${name}" ${place} site:facebook.com`)}`],
        ["IndiaMART listing", `https://dir.indiamart.com/search.mp?ss=${q(`${name} ${place}`.trim())}`],
      ]
    : [];
  return (
    <section className="rounded-2xl border border-border p-4">
      <h3 className="flex items-center gap-2 font-display text-sm font-bold">
        <Share2 size={15} className="text-brand" /> Social media &amp; decision makers
      </h3>
      {profiles.length > 0 ? (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {profiles.map(([raw, safe]) => (
            <a key={raw} href={safe!} target="_blank" rel="noopener" className="inline-flex items-center gap-1 rounded-lg border border-border px-2.5 py-1 text-xs font-semibold hover:border-brand hover:text-brand">
              {platformOf(raw)} <ExternalLink size={11} />
            </a>
          ))}
        </div>
      ) : (
        <p className="mt-2 text-xs text-muted">No social profiles found on its website yet.</p>
      )}
      {searches.length > 0 && (
        <>
          <p className="mt-3 text-[11px] font-bold tracking-wider text-muted uppercase">Find</p>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {searches.map(([label, href]) => (
              <a key={label} href={href} target="_blank" rel="noopener" className="inline-flex items-center gap-1 rounded-lg bg-surface-2 px-2.5 py-1 text-xs font-semibold hover:text-brand">
                <Search size={11} /> {label}
              </a>
            ))}
          </div>
        </>
      )}
    </section>
  );
}


/** Remove a lead that is not a buyer (archived, restorable), or restore it. */
function RemoveButton({ lead }: { lead: Lead }) {
  const archive = useArchiveLead();
  const toast = useToast();
  const removed = Boolean(lead.archived);
  return (
    <button
      type="button"
      className="btn-ghost text-hot"
      disabled={archive.isPending}
      onClick={() => {
        if (!removed && !window.confirm(`Remove "${lead.business_name}" from the dashboard? It can be restored from Removed leads.`)) return;
        archive.mutate(
          { id: lead.id, archived: !removed },
          { onSuccess: () => toast(removed ? "Lead restored" : "Lead removed"), onError: (e) => toast(e.message, "error") },
        );
      }}
    >
      {removed ? "Restore lead" : "Remove lead"}
    </button>
  );
}

/** Answers the buyer's reply with the price list PDF, in the same email thread. */
function PriceListButton({ leadId }: { leadId: number }) {
  const send = useSendPriceList();
  const toast = useToast();
  const run = (force = false) =>
    send.mutate(
      { id: leadId, force },
      {
        onSuccess: (r) => toast(r.message, r.status === "SENT" ? "success" : "error"),
        onError: (e) => {
          if (e.message.includes("already sent") && window.confirm("The price list was already sent to this lead. Send it again?")) run(true);
          else toast(e.message, "error");
        },
      },
    );
  return (
    <button
      type="button"
      className="btn-primary"
      disabled={send.isPending}
      title="Reply in their email thread with the price list PDF and ask for products, monthly quantity and city"
      onClick={() => window.confirm("Send the price list PDF as a reply in this buyer's email thread?") && run()}
    >
      <FileText size={15} /> {send.isPending ? "Sending…" : "Send price list"}
    </button>
  );
}
