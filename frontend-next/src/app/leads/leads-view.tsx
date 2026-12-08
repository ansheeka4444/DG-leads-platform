"use client";

import {
  ChevronLeft,
  ChevronRight,
  Download,
  FileSpreadsheet,
  Flame,
  Globe2,
  Mail,
  Mails,
  Share2,
  MapPin,
  MessageCircle,
  Inbox,
  UserPlus,
  Phone,
  PhoneCall,
  Contact,
  Search,
  SearchX,
  Store,
  Building2,
  Wheat,
  Crown,
  X,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { apiUrl, downloadFile, toQuery, useEmailAccounts, useFacets, useLeads, useLogActivity } from "@/lib/api";
import { formatDay, formatNumber, humanize, OUTCOME_META, percent, relativeTime, SEGMENT_META, STAGE_META, todayISO } from "@/lib/format";
import type { Lead, LeadFacets, LeadFilters, Outcome, Segment, SortOrder, Stage, Tier } from "@/lib/types";
import { useDebouncedCallback, useUrlState } from "@/lib/use-url-state";
import { CityCombobox } from "@/components/city-combobox";
import { AddLeadDialog } from "@/components/add-lead";
import { BulkEmailDialog } from "@/components/bulk-email";
import { OutreachQueue, type QueueChannel } from "@/components/outreach-queue";
import { LeadDrawer, type LeadAction } from "@/components/lead-drawer";
import { useToast } from "@/components/toast";
import { cn, EmptyState, FitMeter, PageHeader, ReachIndicator, SegmentBadge, StageBadge } from "@/components/ui";
import { SOURCE_LABELS, SourceBanner } from "@/components/source-banner";
import { openWhatsAppChat } from "@/components/whatsapp-banner-send";
import { PERSONA_LABELS } from "@/lib/personas";

const DEFAULTS = {
  segment: "",
  tier: "",
  state: "",
  city: "",
  category: "",
  q: "",
  contact: "",
  show: "approachable",
  audience: "",
  origin: "",
  ingredient: "",
  quality: "",
  persona: "",
  next_step: "",
  big: "",
  source: "",
  mailbox: "",
  removed: "",
  act: "",
  stage: "TO_APPROACH", // approached leads stay hidden until asked for ("all")
  outcome: "",
  sort: "persona",
  page: "1",
  size: "25",
  lead: "",
};

const PAGE_SIZES = ["25", "50", "100"];

const NEXT_STEP_LABELS: Record<string, string> = {
  reply: "Next: answer their reply",
  call: "Next: call / WhatsApp (emails unanswered)",
  email: "Next: follow-up email",
  first_call: "Next: first call (hot, phone only)",
};

/* ---------------- segment tabs ---------------- */

function SegmentTabs({
  value,
  onChange,
  stats,
}: {
  value: string;
  onChange: (segment: Segment | "") => void;
  stats?: { B2B: { total: number; high_fit: number; with_contact: number }; B2C: { total: number; high_fit: number; with_contact: number } };
}) {
  const b2b = stats?.B2B ?? { total: 0, high_fit: 0, with_contact: 0 };
  const b2c = stats?.B2C ?? { total: 0, high_fit: 0, with_contact: 0 };
  const all = { total: b2b.total + b2c.total, high_fit: b2b.high_fit + b2c.high_fit, with_contact: b2b.with_contact + b2c.with_contact };

  const tabs = [
    { key: "", title: "All leads", subtitle: "Every segment", icon: Globe2, data: all, accent: "brand" },
    { key: "B2B", title: SEGMENT_META.B2B.title, subtitle: SEGMENT_META.B2B.subtitle, icon: Building2, data: b2b, accent: "b2b" },
    { key: "B2C", title: SEGMENT_META.B2C.title, subtitle: SEGMENT_META.B2C.subtitle, icon: Store, data: b2c, accent: "b2c" },
  ] as const;

  const accents = {
    brand: { ring: "border-brand ring-brand/30", icon: "bg-brand text-white dark:text-bg", soft: "bg-brand-soft text-brand", bar: "bg-brand" },
    b2b: { ring: "border-b2b ring-b2b/30", icon: "bg-b2b text-white dark:text-bg", soft: "bg-b2b-soft text-b2b", bar: "bg-b2b" },
    b2c: { ring: "border-b2c ring-b2c/30", icon: "bg-b2c text-white dark:text-bg", soft: "bg-b2c-soft text-b2c", bar: "bg-b2c" },
  };

  return (
    <div role="tablist" aria-label="Lead segment" className="grid gap-3 sm:grid-cols-3">
      {tabs.map((tab) => {
        const active = value === tab.key;
        const a = accents[tab.accent];
        const Icon = tab.icon;
        return (
          <button
            key={tab.title}
            role="tab"
            aria-selected={active}
            type="button"
            onClick={() => onChange(tab.key)}
            className={cn(
              "card relative flex items-center gap-4 overflow-hidden p-4 text-left transition hover:-translate-y-0.5",
              active && cn("ring-4", a.ring),
            )}
          >
            <span className={cn("grid size-11 shrink-0 place-items-center rounded-xl transition", active ? a.icon : a.soft)}>
              <Icon size={20} />
            </span>
            <span className="min-w-0 flex-1">
              <span className="text-xs font-semibold text-muted">
                <b className="text-fg">{tab.title}</b> · {tab.subtitle}
              </span>
              <strong className="block font-display text-2xl font-extrabold tabular-nums">{formatNumber(tab.data.total)}</strong>
              <span className="flex flex-wrap gap-x-3 text-[11px] text-muted">
                <span className="inline-flex items-center gap-1">
                  <Flame size={11} className="text-hot" />
                  {formatNumber(tab.data.high_fit)} hot
                </span>
                <span className="inline-flex items-center gap-1">
                  <PhoneCall size={11} />
                  {formatNumber(tab.data.with_contact)} reachable
                </span>
              </span>
            </span>
            <span className="absolute inset-x-0 bottom-0 h-1 bg-surface-2">
              <span className={cn("block h-full transition-[width] duration-500", a.bar)} style={{ width: `${percent(tab.data.total, all.total)}%` }} />
            </span>
          </button>
        );
      })}
    </div>
  );
}

/* ---------------- table / cards ---------------- */

/** "via Mailbox 2 · horeca@…" for leads emailed from one of the sending mailboxes. */
function EmailedBy({ mailbox }: { mailbox?: string | null }) {
  const accounts = useEmailAccounts();
  if (!mailbox) return null;
  const box = accounts.data?.accounts.find((a) => a.account === mailbox);
  return (
    <div className="text-[11px] font-semibold text-b2b" title={box?.address}>
      ✉ via {box?.label ?? mailbox}
      {box?.address ? ` · ${box.address.split("@")[0]}@` : ""}
    </div>
  );
}

function OutreachCell({ lead }: { lead: Lead }) {
  const overdue = lead.next_follow_up && lead.next_follow_up < todayISO();
  return (
    <div className="space-y-1">
      <StageBadge stage={lead.outreach_status} outcome={lead.outreach_outcome} />
      <EmailedBy mailbox={lead.emailed_by} />
      {lead.next_follow_up ? (
        <div className={cn("text-[11px] font-semibold", overdue ? "text-hot" : "text-muted")}>
          {overdue ? "Overdue · " : "Follow-up "}
          {formatDay(lead.next_follow_up)}
        </div>
      ) : lead.last_contacted_at ? (
        <div className="text-[11px] text-muted">Contacted {relativeTime(lead.last_contacted_at)}</div>
      ) : null}
    </div>
  );
}

function ContactCell({ lead }: { lead: Lead }) {
  const logActivity = useLogActivity();
  if (!lead.phone && !lead.email && !lead.contact_person) {
    return <span className="text-xs text-muted">{lead.website ? "Via website" : lead.reach_channels.includes("social") ? "Via social profile" : "No contact yet"}</span>;
  }
  return (
    <div className="space-y-1 text-[13px]">
      {lead.contact_person && (
        <div className="text-xs font-semibold">
          {lead.contact_person}
          {lead.designation && <span className="font-normal text-muted"> · {lead.designation}</span>}
        </div>
      )}
      {lead.phone && (
        <a href={`tel:${lead.phone}`} onClick={(e) => e.stopPropagation()} className="flex items-center gap-1.5 hover:text-brand">
          <Phone size={12} className="text-muted" />
          {lead.phone}
        </a>
      )}
      {lead.whatsapp_number && (
        <a
          href={`https://web.whatsapp.com/send?phone=${lead.whatsapp_number}`}
          onClick={(e) => {
            // Open the WhatsApp app directly (web only as a fallback).
            e.preventDefault();
            e.stopPropagation();
            if (!openWhatsAppChat(lead.whatsapp_number)) return;
            // A WhatsApp sent from this site marks the lead Approached.
            if (lead.outreach_status === "TO_APPROACH") {
              logActivity.mutate({
                id: lead.id,
                body: { activity_type: "APPROACH", channel: "WHATSAPP", notes: "WhatsApp chat opened from the leads list" },
              });
            }
          }}
          className="flex items-center gap-1.5 hover:text-brand"
        >
          <MessageCircle size={12} className="text-muted" />
          WhatsApp
        </a>
      )}
      {lead.email && (
        <a href={`mailto:${lead.email}`} onClick={(e) => e.stopPropagation()} className="flex items-center gap-1.5 break-all hover:text-brand">
          <Mail size={12} className="shrink-0 text-muted" />
          {lead.email}
        </a>
      )}
    </div>
  );
}

function RowActions({ lead, onOpen }: { lead: Lead; onOpen: (id: number, action?: LeadAction) => void }) {
  const cls =
    "inline-flex h-8 items-center gap-1.5 rounded-lg border border-border px-2.5 text-xs font-semibold whitespace-nowrap hover:border-brand hover:text-brand";
  return (
    <div className="flex justify-end gap-1.5">
      {lead.whatsapp_number && (
        <button type="button" className={cls} title="WhatsApp with banner" onClick={(e) => { e.stopPropagation(); onOpen(lead.id, "whatsapp"); }}>
          <MessageCircle size={13} />
        </button>
      )}
      {(lead.email || lead.contact_email) && (
        <button type="button" className={cls} onClick={(e) => { e.stopPropagation(); onOpen(lead.id, "email"); }}>
          <Mail size={13} /> Email
        </button>
      )}
    </div>
  );
}

function SourceBadge({ lead }: { lead: Lead }) {
  const usesDhampur = lead.web_signals?.includes("dhampur");
  return (
    <>
      {(lead.quality_grade === "A" || lead.quality_grade === "B") && (
        <span title={(lead.quality_reasons ?? []).join(" · ")} className="rounded-md bg-brand px-1.5 py-0.5 text-[10.5px] font-bold text-white dark:text-bg">
          Reply chance {lead.quality_grade}
        </span>
      )}
      {lead.big_buyer && (
        <span title={(lead.size_reasons ?? []).join(" · ")} className="inline-flex items-center gap-0.5 rounded-md bg-hot px-1.5 py-0.5 text-[10.5px] font-bold text-white">
          <Crown size={10} />
          {(lead.branch_count ?? 1) >= 2 ? `Chain · ${lead.branch_count}` : "Big buyer"}
        </span>
      )}
      {lead.source_name && lead.source_name !== "OpenStreetMap" && (
        <span className="rounded-md bg-hot-soft px-1.5 py-0.5 text-[10.5px] font-bold text-hot">{lead.source_name}</span>
      )}
      {usesDhampur ? (
        <span title="Its website mentions Dhampur products" className="rounded-md bg-brand px-1.5 py-0.5 text-[10.5px] font-bold text-white">
          Mentions Dhampur
        </span>
      ) : lead.ingredient_user ? (
        <span title="Makes products with sugar / jaggery" className="rounded-md bg-brand-soft px-1.5 py-0.5 text-[10.5px] font-bold text-brand">
          Ingredient user
        </span>
      ) : null}
    </>
  );
}

/* ---------------- personas ---------------- */

function PersonaTabs({
  value,
  personas,
  onChange,
}: {
  value: string;
  personas?: LeadFacets["personas"];
  onChange: (persona: string) => void;
}) {
  if (!personas?.length) return null;
  const rank = { "Start here": 0, Later: 1, Caution: 2 } as Record<string, number>;
  const sorted = [...personas].sort((a, b) => (rank[a.priority] ?? 3) - (rank[b.priority] ?? 3) || b.total - a.total);
  const all = personas.reduce((n, p) => n + p.total, 0);
  const startHere = personas.filter((p) => p.priority === "Start here").reduce((n, p) => n + p.total, 0);
  const tab = (key: string, label: string, total: number, tone: string, title?: string) => {
    const active = value === key;
    return (
      <button
        key={key || "all"}
        type="button"
        role="tab"
        aria-selected={active}
        title={title}
        onClick={() => onChange(active && key ? "" : key)}
        className={cn(
          "inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full border px-3 text-xs font-semibold transition",
          active ? "border-brand bg-brand text-white dark:text-bg" : cn("border-border hover:border-brand hover:text-brand", tone),
        )}
      >
        {label}
        <span className={cn("text-[10px]", active ? "opacity-80" : "text-muted")}>{formatNumber(total)}</span>
      </button>
    );
  };
  return (
    <div role="tablist" aria-label="Personas" className="mt-4 flex gap-1.5 overflow-x-auto pb-1 [scrollbar-width:thin]">
      {tab("", "All personas", all, "")}
      {tab("start_here", "★ Start here", startHere, "border-brand/50 text-brand", "The kit's six launch personas")}
      {sorted.map((p) =>
        tab(
          p.name,
          `${p.priority === "Start here" ? "★ " : ""}${p.label}`,
          p.total,
          p.priority === "Caution" ? "text-muted" : "",
          PERSONA_LABELS[p.name]?.headline,
        ),
      )}
    </div>
  );
}

function PersonaCell({ persona }: { persona?: string | null }) {
  const meta = persona ? PERSONA_LABELS[persona] : undefined;
  if (!persona || !meta) return <span className="text-xs text-muted">—</span>;
  return (
    <div className="flex max-w-[240px] items-center gap-2.5">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={apiUrl(`/outreach/banner/${persona}`)}
        alt={meta.label}
        loading="lazy"
        className="h-11 w-16 shrink-0 rounded-md border border-border object-cover"
      />
      <div className="min-w-0">
        <div className="flex items-center gap-1 text-xs font-bold">
          {meta.label}
          {meta.priority === "Start here" && <span title="Start-here persona" className="text-brand">★</span>}
        </div>
        <div className="line-clamp-2 text-[11px] leading-snug text-muted italic">“{meta.headline}”</div>
      </div>
    </div>
  );
}

function LeadsTable({ leads, loading, onOpen }: { leads: Lead[]; loading: boolean; onOpen: (id: number, action?: LeadAction) => void }) {
  if (loading && leads.length === 0) {
    return (
      <div className="space-y-2 p-4">
        {Array.from({ length: 8 }, (_, i) => (
          <div key={i} className="skeleton h-14" />
        ))}
      </div>
    );
  }

  return (
    <>
      {/* Desktop table */}
      <div className="hidden max-h-[68vh] overflow-auto md:block">
        <table className="w-full min-w-[1240px] border-collapse text-left text-sm">
          <thead className="sticky top-0 z-10 bg-surface-2 text-[11px] font-bold tracking-wider text-muted uppercase">
            <tr>
              <th className="px-4 py-3">Business</th>
              <th className="px-4 py-3">Persona</th>
              <th className="px-4 py-3">Location</th>
              <th className="px-4 py-3">Buyer fit</th>
              <th className="px-4 py-3">Reach &amp; contact</th>
              <th className="px-4 py-3">Outreach</th>
              <th className="px-4 py-3 text-right">Action</th>
            </tr>
          </thead>
          <tbody className={cn("divide-y divide-border transition-opacity", loading && "opacity-60")}>
            {leads.map((lead) => (
              <tr
                key={lead.id}
                onClick={() => onOpen(lead.id)}
                className="cursor-pointer transition hover:bg-surface-2/70"
              >
                <td className="max-w-[320px] px-4 py-3">
                  <button
                    type="button"
                    className="text-left font-semibold hover:text-brand hover:underline"
                    onClick={(e) => {
                      e.stopPropagation();
                      onOpen(lead.id);
                    }}
                  >
                    {lead.business_name || "Unnamed business"}
                  </button>
                  <div className="mt-1 flex items-center gap-2 text-xs text-muted">
                    <SegmentBadge segment={lead.segment} />
                    <SourceBadge lead={lead} />
                    {lead.audience_label}
                  </div>
                </td>
                <td className="px-4 py-3">
                  <PersonaCell persona={lead.persona} />
                </td>
                <td className="px-4 py-3">
                  <div className="font-medium">{lead.city_name || "—"}</div>
                  <div className="text-xs text-muted">{lead.state_name || "State unknown"}</div>
                </td>
                <td className="px-4 py-3">
                  <FitMeter score={lead.buyer_fit_score} tier={lead.buyer_fit_tier} />
                </td>
                <td className="px-4 py-3">
                  <ReachIndicator score={lead.reach_score} channels={lead.reach_channels} />
                  <div className="mt-1.5">
                    <ContactCell lead={lead} />
                  </div>
                </td>
                <td className="px-4 py-3">
                  <OutreachCell lead={lead} />
                </td>
                <td className="px-4 py-3 text-right">
                  <RowActions lead={lead} onOpen={onOpen} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Mobile cards */}
      <ul className={cn("divide-y divide-border md:hidden", loading && "opacity-60")}>
        {leads.map((lead) => (
          <li key={lead.id}>
            <button type="button" onClick={() => onOpen(lead.id)} className="w-full space-y-2.5 p-4 text-left">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <strong className="block font-semibold">{lead.business_name || "Unnamed business"}</strong>
                  <span className="mt-1 flex items-center gap-2 text-xs text-muted">
                    <SegmentBadge segment={lead.segment} /> <SourceBadge lead={lead} /> {lead.audience_label}
                  </span>
                </div>
                <ChevronRight size={18} className="mt-1 shrink-0 text-muted" />
              </div>
              <PersonaCell persona={lead.persona} />
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1 text-xs text-muted">
                  <MapPin size={12} /> {[lead.city_name, lead.state_name].filter(Boolean).join(", ")}
                </span>
                <FitMeter score={lead.buyer_fit_score} tier={lead.buyer_fit_tier} />
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <ReachIndicator score={lead.reach_score} channels={lead.reach_channels} />
                <OutreachCell lead={lead} />
              </div>
              <ContactCell lead={lead} />
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}

/* ---------------- page ---------------- */

export function LeadsView() {
  const [state, setState] = useUrlState(DEFAULTS);
  const toast = useToast();
  const searchRef = useRef<HTMLInputElement>(null);
  const [searchDraft, setSearchDraft] = useState(state.q);

  useEffect(() => setSearchDraft(state.q), [state.q]);

  const page = Math.max(1, Number(state.page) || 1);
  const pageSize = PAGE_SIZES.includes(state.size) ? Number(state.size) : 25;

  const filters: LeadFilters = useMemo(
    () => ({
      segment: state.segment as Segment | "",
      tier: state.tier as Tier | "",
      state: state.state,
      city_name: state.city,
      category: state.category,
      search: state.q,
      has_contact: state.contact === "1" ? "true" : "",
      reachable: state.show === "all" ? "" : "true",
      audience: state.audience,
      origin: state.origin === "inbound" ? "inbound" : "",
      ingredient_user: state.ingredient === "1" ? "true" : "",
      big: state.big === "1" ? "true" : "",
      source: state.source,
      mailbox: state.mailbox,
      quality: state.quality,
      persona: state.persona,
      next_step: state.next_step,
      archived: state.removed === "1" ? "true" : "",
      stage: (state.stage === "all" ? "" : state.stage) as Stage | "",
      outcome: state.outcome as Outcome | "",
    }),
    [state.segment, state.tier, state.state, state.city, state.category, state.q, state.contact, state.stage, state.outcome, state.show, state.audience, state.origin, state.ingredient, state.big, state.source, state.mailbox, state.quality, state.persona, state.next_step, state.removed],
  );

  // "To approach" is only the page's default view. An email campaign still
  // reaches leads another mailbox approached (each mailbox works individually).
  const emailFilters: LeadFilters = useMemo(
    () => (state.stage === DEFAULTS.stage ? { ...filters, stage: "" } : filters),
    [filters, state.stage],
  );

  const leads = useLeads(filters, page, pageSize, state.sort as SortOrder);
  const facets = useFacets(filters);

  const total = leads.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const items = leads.data?.items ?? [];

  // Narrowing filters can leave us past the last page.
  useEffect(() => {
    if (leads.data && page > pages) setState({ page: String(pages) });
  }, [leads.data, page, pages, setState]);

  // "/" focuses search.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (e.key === "/" && !target?.closest("input, textarea, select")) {
        e.preventDefault();
        searchRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const update = (patch: Partial<typeof DEFAULTS>) => setState({ page: "1", ...patch });
  const commitSearch = useDebouncedCallback((value: string) => update({ q: value.trim() }), 350);

  const stateOptions = facets.data?.states ?? [];
  const cityOptions = facets.data?.cities ?? [];
  const audienceOptions = facets.data?.audiences ?? [];
  const emailAccounts = useEmailAccounts();
  const mailboxOptions = (emailAccounts.data?.accounts ?? []).filter((a) => a.address);
  const [adding, setAdding] = useState(false);
  const [bulkOpen, setBulkOpen] = useState(false);
  const [waBulkOpen, setWaBulkOpen] = useState(false);
  const [queueChannel, setQueueChannel] = useState<QueueChannel | null>(null);

  const chips: Array<[keyof typeof DEFAULTS, string]> = [];
  if (state.segment) chips.push(["segment", state.segment]);
  if (state.tier) chips.push(["tier", state.tier === "HIGH" ? "Hot leads" : state.tier === "MEDIUM" ? "Warm leads" : "Cold leads"]);
  if (state.state) chips.push(["state", state.state]);
  if (state.city) chips.push(["city", state.city]);
  if (state.category) chips.push(["category", humanize(state.category)]);
  if (state.persona)
    chips.push(["persona", state.persona === "start_here" ? "Start-here personas" : `Persona: ${PERSONA_LABELS[state.persona]?.label ?? humanize(state.persona)}`]);
  if (state.next_step) chips.push(["next_step", NEXT_STEP_LABELS[state.next_step] ?? state.next_step]);
  if (state.audience) chips.push(["audience", audienceOptions.find((a) => a.name === state.audience)?.label ?? humanize(state.audience)]);
  if (state.origin) chips.push(["origin", "Inbound enquiries"]);
  if (state.quality) chips.push(["quality", state.quality === "best" ? "Best reply chance (A + B)" : `Reply chance ${state.quality}`]);
  if (state.ingredient) chips.push(["ingredient", "Ingredient users"]);
  if (state.big) chips.push(["big", "Big buyers"]);
  if (state.source) chips.push(["source", SOURCE_LABELS[state.source] ?? state.source]);
  if (state.mailbox) chips.push(["mailbox", `Emailed from ${mailboxOptions.find((m) => m.account === state.mailbox)?.address ?? state.mailbox}`]);
  if (state.removed) chips.push(["removed", "Removed leads"]);
  if (state.contact) chips.push(["contact", "Has phone/email"]);
  if (state.stage !== DEFAULTS.stage) chips.push(["stage", state.stage === "all" ? "All stages" : STAGE_META[state.stage as Stage]?.label ?? state.stage]);
  if (state.outcome) chips.push(["outcome", OUTCOME_META[state.outcome as Outcome]?.label ?? state.outcome]);
  if (state.q) chips.push(["q", `“${state.q}”`]);

  const clearAll = () => setState({ ...DEFAULTS, sort: state.sort, size: state.size });

  const exportFiltered = async (kind: "csv" | "xlsx") => {
    const suffix = [state.segment, state.tier === "HIGH" ? "hot" : "", state.state, state.city]
      .filter(Boolean)
      .join("_")
      .replace(/\s+/g, "-")
      .toLowerCase();
    try {
      await downloadFile(`/leads/export.${kind}${toQuery({ ...filters })}`, `dhampur_green_leads${suffix ? `_${suffix}` : ""}.${kind}`);
      toast(`Exported ${formatNumber(total)} leads`);
    } catch (error) {
      toast(error instanceof Error ? error.message : "Export failed", "error");
    }
  };

  const scope = [
    state.tier === "HIGH" ? "hot" : "",
    state.segment || "",
    state.show === "all" ? "" : "approachable",
    total === 1 ? "lead" : "leads",
    state.city ? `in ${state.city}` : state.state ? `in ${state.state}` : "across India",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <>
      {state.source && <SourceBanner source={state.source} total={total} />}
      <PageHeader
        title={state.source ? SOURCE_LABELS[state.source] ?? "Leads" : "Leads"}
        description="B2B and B2C buyers across India — filter by state and city, focus on hot leads, and reach out."
        actions={
          <>
            <button type="button" className="btn-ghost" onClick={() => setAdding(true)}>
              <UserPlus size={15} /> Add lead
            </button>
            <button type="button" className="btn-ghost" onClick={() => void exportFiltered("csv")}>
              <Download size={15} /> CSV
            </button>
            <button type="button" className="btn-primary" onClick={() => void exportFiltered("xlsx")}>
              <FileSpreadsheet size={15} /> Export Excel
            </button>
          </>
        }
      />

      <SegmentTabs value={state.segment} stats={facets.data?.segments} onChange={(segment) => update({ segment, category: "" })} />
      <PersonaTabs value={state.persona} personas={facets.data?.personas} onChange={(persona) => update({ persona })} />

      <section className="card mt-5">
        <div className="space-y-4 border-b border-border p-4 sm:p-5">
          <div className="grid gap-3 lg:grid-cols-[minmax(240px,2fr)_repeat(4,minmax(0,1fr))]">
            <label className="relative block">
              <span className="sr-only">Search leads</span>
              <Search size={16} className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-muted" />
              <input
                ref={searchRef}
                type="search"
                value={searchDraft}
                onChange={(e) => {
                  setSearchDraft(e.target.value);
                  commitSearch(e.target.value);
                }}
                placeholder="Search name, phone, email, address…"
                className="field pl-9 pr-10"
              />
              <kbd className="pointer-events-none absolute top-1/2 right-3 hidden -translate-y-1/2 rounded border border-border px-1.5 text-[10px] text-muted sm:block">/</kbd>
            </label>

            <select aria-label="State" className="field" value={state.state} onChange={(e) => update({ state: e.target.value, city: "" })}>
              <option value="">All states ({stateOptions.length})</option>
              {state.state && !stateOptions.some((s) => s.name === state.state) && <option value={state.state}>{state.state}</option>}
              {stateOptions.map((s) => (
                <option key={s.name} value={s.name}>
                  {s.name} · {formatNumber(s.total)}
                </option>
              ))}
            </select>

            <CityCombobox
              options={cityOptions}
              value={state.city}
              stateFilter={state.state}
              onSelect={(city, cityState) => update(city ? { city, state: cityState || state.state } : { city: "" })}
            />

            <select aria-label="Emailed from" className="field" value={state.mailbox} onChange={(e) => update({ mailbox: e.target.value })}>
              <option value="">Emailed from: any mailbox</option>
              {mailboxOptions.map((m) => (
                <option key={m.account} value={m.account}>
                  Emailed from {m.label} · {m.address}
                </option>
              ))}
            </select>

            <select aria-label="Consumer persona" className="field" value={state.persona} onChange={(e) => update({ persona: e.target.value })}>
              <option value="">All personas (Communication Kit)</option>
              <option value="start_here">★ Start-here personas · {formatNumber((facets.data?.personas ?? []).filter((p) => p.priority === "Start here").reduce((n, p) => n + p.total, 0))}</option>
              {Array.from(new Set((facets.data?.personas ?? []).map((p) => p.cluster))).map((cluster) => (
                <optgroup key={cluster} label={cluster}>
                  {(facets.data?.personas ?? [])
                    .filter((p) => p.cluster === cluster)
                    .map((p) => (
                      <option key={p.name} value={p.name}>
                        {p.num}. {p.label} · {formatNumber(p.total)}
                        {p.priority === "Start here" ? " · Start here" : p.priority === "Caution" ? " · Caution" : ""}
                      </option>
                    ))}
                </optgroup>
              ))}
            </select>

            <select aria-label="Business type" className="field" value={state.audience} onChange={(e) => update({ audience: e.target.value, category: "" })}>
              <option value="">All business types</option>
              {audienceOptions.map((a) => (
                <option key={a.name} value={a.name}>
                  {a.label} · {formatNumber(a.total)}
                </option>
              ))}
            </select>

            <select aria-label="Sort" className="field" value={state.sort} onChange={(e) => update({ sort: e.target.value })}>
              <option value="persona">Sort: Start-here personas first</option>
              <option value="priority">Sort: Best first (fit, size, reach)</option>
              <option value="reply">Sort: Best reply chance</option>
              <option value="fit">Sort: Hottest</option>
              <option value="big">Sort: Biggest buyers</option>
              <option value="reach">Sort: Reachable</option>
              <option value="followup">Sort: Follow-up due</option>
              <option value="contacted">Sort: Last contacted</option>
              <option value="score">Sort: Contact data</option>
              <option value="recent">Sort: Updated</option>
              <option value="name">Sort: Name A–Z</option>
            </select>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {([
              ["HIGH", "Hot", "data-[on=true]:bg-hot data-[on=true]:border-hot"],
              ["MEDIUM", "Warm", "data-[on=true]:bg-warm data-[on=true]:border-warm"],
              ["LOW", "Cold", "data-[on=true]:bg-cold data-[on=true]:border-cold"],
            ] as const).map(([tier, label, onStyle]) => (
              <button
                key={tier}
                type="button"
                data-on={state.tier === tier}
                aria-pressed={state.tier === tier}
                onClick={() => update({ tier: state.tier === tier ? "" : tier })}
                className={cn(
                  "inline-flex h-8 items-center gap-1.5 rounded-full border border-border px-3 text-xs font-semibold transition hover:border-fg/40 data-[on=true]:text-white",
                  onStyle,
                )}
              >
                {tier === "HIGH" && <Flame size={13} />}
                {label}
              </button>
            ))}
            <button
              type="button"
              aria-pressed={state.show !== "all"}
              data-on={state.show !== "all"}
              onClick={() => update({ show: state.show === "all" ? "approachable" : "all" })}
              title="Only leads with a phone, WhatsApp, email, website or social profile"
              className="inline-flex h-8 items-center gap-1.5 rounded-full border border-border px-3 text-xs font-semibold transition hover:border-fg/40 data-[on=true]:border-brand data-[on=true]:bg-brand data-[on=true]:text-white"
            >
              <Contact size={13} /> Approachable only
            </button>
            <button
              type="button"
              aria-pressed={state.origin === "inbound"}
              data-on={state.origin === "inbound"}
              onClick={() => update({ origin: state.origin === "inbound" ? "" : "inbound", sort: state.origin === "inbound" ? state.sort : "recent" })}
              title="Buyers who contacted us: IndiaMART, website, Google Ads, phone, exhibitions"
              className="inline-flex h-8 items-center gap-1.5 rounded-full border border-border px-3 text-xs font-semibold transition hover:border-fg/40 data-[on=true]:border-hot data-[on=true]:bg-hot data-[on=true]:text-white"
            >
              <Inbox size={13} /> Inbound enquiries
            </button>
            <button
              type="button"
              aria-pressed={state.quality === "best"}
              data-on={state.quality === "best"}
              onClick={() => update({ quality: state.quality === "best" ? "" : "best", sort: state.quality === "best" ? state.sort : "reply" })}
              title="Leads where the message reaches an owner, buyer or somebody who wrote to us (reply chance A or B)"
              className="inline-flex h-8 items-center gap-1.5 rounded-full border border-border px-3 text-xs font-semibold transition hover:border-fg/40 data-[on=true]:border-brand data-[on=true]:bg-brand data-[on=true]:text-white"
            >
              <Crown size={13} /> Best reply chance
            </button>
            <button
              type="button"
              aria-pressed={state.ingredient === "1"}
              data-on={state.ingredient === "1"}
              onClick={() => update({ ingredient: state.ingredient === "1" ? "" : "1" })}
              title="Businesses that make products with sugar / jaggery: sweet makers, bakeries, beverage, jam, sauce and food manufacturers"
              className="inline-flex h-8 items-center gap-1.5 rounded-full border border-border px-3 text-xs font-semibold transition hover:border-fg/40 data-[on=true]:border-brand data-[on=true]:bg-brand data-[on=true]:text-white"
            >
              <Wheat size={13} /> Ingredient users
            </button>
            <button
              type="button"
              aria-pressed={state.big === "1"}
              data-on={state.big === "1"}
              onClick={() => update({ big: state.big === "1" ? "" : "1", sort: state.big === "1" ? state.sort : "big" })}
              title="Relevant chains with many branches, registered companies, factories and very popular places"
              className="inline-flex h-8 items-center gap-1.5 rounded-full border border-border px-3 text-xs font-semibold transition hover:border-fg/40 data-[on=true]:border-hot data-[on=true]:bg-hot data-[on=true]:text-white"
            >
              <Crown size={13} /> Big buyers
            </button>
            <button
              type="button"
              aria-pressed={state.contact === "1"}
              data-on={state.contact === "1"}
              onClick={() => update({ contact: state.contact === "1" ? "" : "1" })}
              className="inline-flex h-8 items-center gap-1.5 rounded-full border border-border px-3 text-xs font-semibold transition hover:border-fg/40 data-[on=true]:border-brand data-[on=true]:bg-brand data-[on=true]:text-white"
            >
              <PhoneCall size={13} /> Direct phone/email
            </button>

            <span className="mx-1 hidden h-5 w-px bg-border sm:block" />
            {(["TO_APPROACH", "APPROACHED", "REVERTED"] as Stage[]).map((stage) => (
              <button
                key={stage}
                type="button"
                data-on={state.stage === stage}
                aria-pressed={state.stage === stage}
                onClick={() => update({ stage: state.stage === stage ? "all" : stage, outcome: "" })}
                className="inline-flex h-8 items-center rounded-full border border-border px-3 text-xs font-semibold transition hover:border-fg/40 data-[on=true]:border-b2b data-[on=true]:bg-b2b data-[on=true]:text-white"
              >
                {STAGE_META[stage].label}
              </button>
            ))}
            <button
              type="button"
              data-on={state.stage === "all"}
              aria-pressed={state.stage === "all"}
              onClick={() => update({ stage: "all", outcome: "" })}
              className="inline-flex h-8 items-center rounded-full border border-border px-3 text-xs font-semibold transition hover:border-fg/40 data-[on=true]:border-b2b data-[on=true]:bg-b2b data-[on=true]:text-white"
            >
              All stages
            </button>
            {state.stage === "REVERTED" && (
              <select
                aria-label="Response outcome"
                className="field h-8 w-auto py-0 text-xs"
                value={state.outcome}
                onChange={(e) => update({ outcome: e.target.value })}
              >
                <option value="">All responses</option>
                {(Object.keys(OUTCOME_META) as Outcome[]).map((o) => (
                  <option key={o} value={o}>
                    {OUTCOME_META[o].label}
                  </option>
                ))}
              </select>
            )}
            <span className="mx-1 hidden h-5 w-px bg-border sm:block" />

            <span className="text-[11px] font-bold tracking-wider text-muted uppercase">Top cities</span>
            <div className="flex max-w-full gap-1.5 overflow-x-auto [scrollbar-width:none]">
              {cityOptions.slice(0, 8).map((c) => {
                const active = c.name === state.city;
                return (
                  <button
                    key={`${c.state}|${c.name}`}
                    type="button"
                    aria-pressed={active}
                    onClick={() => update(active ? { city: "" } : { city: c.name, state: c.state })}
                    className={cn(
                      "inline-flex h-8 shrink-0 items-center gap-1.5 rounded-full border px-3 text-xs font-semibold transition",
                      active ? "border-brand bg-brand text-white dark:text-bg" : "border-border hover:border-brand hover:text-brand",
                    )}
                  >
                    {c.name}
                    <span className={cn("text-[10px]", active ? "opacity-80" : "text-muted")}>{formatNumber(c.total)}</span>
                  </button>
                );
              })}
            </div>
          </div>

          {chips.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              {chips.map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => update(key === "state" ? { state: "", city: "" } : { [key]: DEFAULTS[key] })}
                  className="inline-flex items-center gap-1 rounded-lg bg-brand-soft px-2.5 py-1 text-xs font-semibold text-brand hover:opacity-80"
                  aria-label={`Remove filter ${label}`}
                >
                  {label} <X size={12} />
                </button>
              ))}
              <button type="button" onClick={clearAll} className="px-1 text-xs font-semibold text-muted underline hover:text-hot">
                Clear all
              </button>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-baseline justify-between gap-2 px-4 pt-4 sm:px-5" aria-live="polite">
          <strong className="font-display text-base">
            {formatNumber(total)} {scope}
          </strong>
          <div className="flex items-center gap-3">
            {total > 0 && (
              <span className="text-xs text-muted">
                {formatNumber((page - 1) * pageSize + 1)}–{formatNumber(Math.min(page * pageSize, total))} of {formatNumber(total)}
              </span>
            )}
            {total > 0 && (
              <div className="flex flex-wrap gap-1.5">
                <button
                  type="button"
                  className="btn-primary h-9"
                  onClick={() => setBulkOpen(true)}
                  title="Email every lead in this list — each gets the template for its business type, with the banner"
                >
                  <Mails size={15} /> Email all
                </button>
                <button
                  type="button"
                  className="btn-ghost h-9"
                  onClick={() => setWaBulkOpen(true)}
                  title="WhatsApp every lead in this list: automatic for opted-in leads, one click per lead for the rest"
                >
                  <MessageCircle size={15} /> WhatsApp all
                </button>
                <button
                  type="button"
                  className="btn-ghost h-9"
                  onClick={() => setQueueChannel("social")}
                  title="Message leads on their social media profiles, one click per lead"
                >
                  <Share2 size={15} /> Social media
                </button>
              </div>
            )}
          </div>
        </div>

        <div className="mt-3 border-t border-border">
          {leads.error ? (
            <EmptyState icon={SearchX} title="Could not load leads">
              <p className="text-sm text-muted">{leads.error.message}</p>
            </EmptyState>
          ) : !leads.isPending && items.length === 0 ? (
            <EmptyState icon={SearchX} title="No leads match these filters">
              <p className="text-sm text-muted">Try another segment, state or city — or clear the filters.</p>
              <button type="button" className="btn-ghost mt-2" onClick={clearAll}>
                Clear filters
              </button>
            </EmptyState>
          ) : (
            <LeadsTable leads={items} loading={leads.isFetching} onOpen={(id, action) => setState({ lead: String(id), act: action ?? "" })} />
          )}
        </div>

        <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-4 py-3 sm:px-5">
          <label className="flex items-center gap-2 text-xs text-muted">
            Rows
            <select className="field h-8 w-20 text-xs" value={String(pageSize)} onChange={(e) => update({ size: e.target.value })}>
              {PAGE_SIZES.map((size) => (
                <option key={size}>{size}</option>
              ))}
            </select>
          </label>
          <span className="text-xs font-semibold">
            Page {page} of {pages}
          </span>
          <div className="flex gap-1.5">
            <button type="button" className="btn-icon" disabled={page <= 1} onClick={() => setState({ page: String(page - 1) })} aria-label="Previous page">
              <ChevronLeft size={16} />
            </button>
            <button type="button" className="btn-icon" disabled={page >= pages} onClick={() => setState({ page: String(page + 1) })} aria-label="Next page">
              <ChevronRight size={16} />
            </button>
          </div>
        </footer>
      </section>

      <LeadDrawer
        leadId={state.lead ? Number(state.lead) : null}
        onClose={() => setState({ lead: "", act: "" })}
        initialAction={(state.act as LeadAction) || ""}
        onActionConsumed={() => setState({ act: "" })}
      />
      <AddLeadDialog open={adding} onClose={() => setAdding(false)} onCreated={(id) => setState({ lead: String(id) })} />
      <BulkEmailDialog
        open={waBulkOpen}
        onClose={() => setWaBulkOpen(false)}
        filters={filters}
        channel="whatsapp"
        onOpenQueue={() => setQueueChannel("whatsapp")}
        scopeLabel={`${formatNumber(total)} ${scope}${chips.length ? ` · ${chips.map(([, label]) => label).join(" · ")}` : ""}`}
      />
      <OutreachQueue
        open={queueChannel !== null}
        onClose={() => setQueueChannel(null)}
        channel={queueChannel ?? "whatsapp"}
        filters={filters}
        scopeLabel={`${formatNumber(total)} ${scope}${chips.length ? ` · ${chips.map(([, label]) => label).join(" · ")}` : ""}`}
      />
      <BulkEmailDialog
        open={bulkOpen}
        onClose={() => setBulkOpen(false)}
        filters={emailFilters}
        scopeLabel={`${formatNumber(total)} ${scope}${chips.length ? ` · ${chips.map(([, label]) => label).join(" · ")}` : ""}`}
      />
    </>
  );
}
