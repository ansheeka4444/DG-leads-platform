"use client";

import {
  CalendarClock,
  Check,
  Loader2,
  Mail,
  MessageCircle,
  MessageSquareReply,
  NotebookPen,
  Phone,
  Send,
  UserRoundCheck,
  Users,
  Footprints,
  Share2,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useLogActivity, useOutreach, useUpdateOutreach, type ActivityInput } from "@/lib/api";
import { addDaysISO, CHANNEL_LABEL, formatDay, OUTCOME_META, relativeTime, STAGE_META, todayISO } from "@/lib/format";
import type { Activity, ActivityType, Channel, Outcome, Stage } from "@/lib/types";
import { useToast } from "./toast";
import { cn, StageBadge } from "./ui";

const CHANNELS: Array<[Channel, LucideIcon]> = [
  ["CALL", Phone],
  ["EMAIL", Mail],
  ["WHATSAPP", MessageCircle],
  ["SOCIAL", Share2],
  ["VISIT", Footprints],
  ["MEETING", Users],
];

const OUTCOMES: Outcome[] = ["INTERESTED", "FOLLOW_UP", "NOT_INTERESTED", "CONVERTED"];
const STAGES: Stage[] = ["TO_APPROACH", "APPROACHED", "REVERTED"];
const DESIGNATIONS = ["Purchase Manager", "Procurement Head", "Owner", "Proprietor", "Store Manager", "Director", "Partner", "Chef / Kitchen Head"];
const AUTHOR_KEY = "dg-logged-by";

const TABS: Array<[ActivityType, string, LucideIcon]> = [
  ["APPROACH", "We approached", Send],
  ["RESPONSE", "They replied", MessageSquareReply],
  ["NOTE", "Note", NotebookPen],
];

function Chip({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cn(
        "inline-flex h-8 items-center gap-1.5 rounded-full border px-3 text-xs font-semibold transition",
        active ? "border-brand bg-brand text-white dark:text-bg" : "border-border hover:border-brand hover:text-brand",
      )}
    >
      {children}
    </button>
  );
}

function StageStepper({ stage, outcome, onChange, busy }: { stage: Stage; outcome?: Outcome | null; onChange: (s: Stage) => void; busy: boolean }) {
  const current = STAGES.indexOf(stage);
  return (
    <div>
      <ol className="grid grid-cols-3 gap-1.5">
        {STAGES.map((s, i) => (
          <li key={s}>
            <button
              type="button"
              disabled={busy}
              onClick={() => s !== stage && onChange(s)}
              title={`Set stage: ${STAGE_META[s].label}`}
              className={cn(
                "flex w-full flex-col items-start gap-1 rounded-xl border px-3 py-2 text-left transition",
                i <= current ? "border-brand/40 bg-brand-soft" : "border-border hover:border-brand/40",
              )}
            >
              <span className="flex items-center gap-1.5 text-[11px] font-bold text-muted">
                <span className={cn("grid size-4 place-items-center rounded-full text-[9px]", i <= current ? "bg-brand text-white dark:text-bg" : "bg-surface-2")}>
                  {i < current ? <Check size={10} strokeWidth={3} /> : i + 1}
                </span>
                Step {i + 1}
              </span>
              <span className={cn("text-xs font-bold", i <= current ? "text-brand" : "text-fg")}>{STAGE_META[s].label}</span>
            </button>
          </li>
        ))}
      </ol>
      {stage === "REVERTED" && outcome && (
        <p className="mt-2 text-xs text-muted">
          Response: <StageBadge stage={stage} outcome={outcome} />
        </p>
      )}
    </div>
  );
}

function Timeline({ activities }: { activities: Activity[] }) {
  if (!activities.length) return <p className="text-sm text-muted">No outreach logged yet.</p>;
  const icon: Record<ActivityType, LucideIcon> = { APPROACH: Send, RESPONSE: MessageSquareReply, NOTE: NotebookPen };
  const title: Record<ActivityType, string> = { APPROACH: "Approached", RESPONSE: "Replied", NOTE: "Note" };
  return (
    <ol className="relative space-y-4 border-l border-border pl-5">
      {activities.map((a) => {
        const Icon = icon[a.activity_type];
        return (
          <li key={a.id} className="relative">
            <span
              className={cn(
                "absolute top-0 -left-[31px] grid size-6 place-items-center rounded-full border-2 border-surface",
                a.activity_type === "RESPONSE" ? "bg-brand text-white dark:text-bg" : a.activity_type === "APPROACH" ? "bg-b2b text-white dark:text-bg" : "bg-surface-2 text-muted",
              )}
            >
              <Icon size={11} />
            </span>
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
              <strong>{title[a.activity_type]}</strong>
              {a.channel && <span className="text-muted">via {CHANNEL_LABEL[a.channel]}</span>}
              {a.outcome && (
                <span className={cn("rounded-md px-1.5 py-0.5 text-[11px] font-bold", OUTCOME_META[a.outcome].tone)}>{OUTCOME_META[a.outcome].label}</span>
              )}
            </div>
            {a.notes && <p className="mt-1 whitespace-pre-wrap rounded-lg bg-surface-2 px-3 py-2 text-sm">{a.notes}</p>}
            <p className="mt-1 text-[11px] text-muted" title={new Date(a.created_at).toLocaleString("en-IN")}>
              {relativeTime(a.created_at)}
              {a.created_by && ` · by ${a.created_by}`}
            </p>
          </li>
        );
      })}
    </ol>
  );
}

export function OutreachPanel({ leadId, suggestedChannel }: { leadId: number; suggestedChannel?: Channel | null }) {
  const toast = useToast();
  const { data, isPending } = useOutreach(leadId);
  const log = useLogActivity();
  const update = useUpdateOutreach();

  const [tab, setTab] = useState<ActivityType>("APPROACH");
  const [channel, setChannel] = useState<Channel | null>(null);
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [notes, setNotes] = useState("");
  const [followUp, setFollowUp] = useState("");
  const [author, setAuthor] = useState("");
  const [contact, setContact] = useState({ contact_person: "", designation: "", contact_phone: "", contact_email: "" });

  useEffect(() => {
    try {
      setAuthor(localStorage.getItem(AUTHOR_KEY) ?? "");
    } catch {
      /* storage unavailable */
    }
  }, []);

  // Clicking Call / Email in the drawer pre-fills the approach form.
  useEffect(() => {
    if (suggestedChannel) {
      setTab(data?.outreach.status === "TO_APPROACH" || !data ? "APPROACH" : tab);
      setChannel(suggestedChannel);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [suggestedChannel]);

  const state = data?.outreach;
  useEffect(() => {
    setContact({
      contact_person: state?.contact_person ?? "",
      designation: state?.designation ?? "",
      contact_phone: state?.contact_phone ?? "",
      contact_email: state?.contact_email ?? "",
    });
  }, [state?.contact_person, state?.designation, state?.contact_phone, state?.contact_email]);

  const resetForm = () => {
    setNotes("");
    setOutcome(null);
    setFollowUp("");
  };

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    if (tab === "RESPONSE" && !outcome) return toast("Choose how they responded", "error");
    if (tab === "NOTE" && !notes.trim() && !followUp) return toast("Write a note or pick a follow-up date", "error");
    try {
      localStorage.setItem(AUTHOR_KEY, author.trim());
    } catch {
      /* storage unavailable */
    }
    const body: ActivityInput = {
      activity_type: tab,
      channel: tab === "NOTE" ? null : channel,
      outcome: tab === "RESPONSE" ? outcome : null,
      notes: notes.trim() || null,
      next_follow_up: followUp || null,
      created_by: author.trim() || null,
    };
    log.mutate(
      { id: leadId, body },
      {
        onSuccess: () => {
          toast(tab === "APPROACH" ? "Approach logged" : tab === "RESPONSE" ? "Response saved" : "Note saved");
          resetForm();
        },
        onError: (error) => toast(error.message, "error"),
      },
    );
  };

  const saveContact = () =>
    update.mutate(
      { id: leadId, body: { ...contact, created_by: author.trim() || null } },
      { onSuccess: () => toast("Decision-maker saved"), onError: (e) => toast(e.message, "error") },
    );

  const setStage = (status: Stage) =>
    update.mutate(
      { id: leadId, body: { status, created_by: author.trim() || null } },
      { onSuccess: () => toast(`Stage set to ${STAGE_META[status].label}`), onError: (e) => toast(e.message, "error") },
    );

  const setFollowUpDate = (value: string) =>
    update.mutate(
      { id: leadId, body: { next_follow_up: value || null } },
      { onSuccess: () => toast(value ? `Follow-up set for ${formatDay(value)}` : "Follow-up cleared"), onError: (e) => toast(e.message, "error") },
    );

  if (isPending || !state) return <div className="skeleton h-48 rounded-2xl" />;

  const overdue = state.next_follow_up && state.next_follow_up < todayISO();

  return (
    <section className="space-y-4 rounded-2xl border border-border p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 font-display text-sm font-bold">
          <Send size={15} className="text-brand" /> Outreach
        </h3>
        <span className="text-xs text-muted">
          {state.approach_count ? `${state.approach_count} approach${state.approach_count > 1 ? "es" : ""}` : "Not approached yet"}
          {state.last_contacted_at && ` · last ${relativeTime(state.last_contacted_at)}`}
        </span>
      </div>

      <StageStepper stage={state.status} outcome={state.outcome ?? null} onChange={setStage} busy={update.isPending} />

      <div className={cn("flex flex-wrap items-center gap-2 rounded-xl px-3 py-2 text-sm", overdue ? "bg-hot-soft text-hot" : "bg-surface-2")}>
        <CalendarClock size={15} />
        <span className="font-semibold">
          {state.next_follow_up ? `Follow-up ${overdue ? "overdue · " : ""}${formatDay(state.next_follow_up)}` : "No follow-up scheduled"}
        </span>
        <input
          type="date"
          aria-label="Follow-up date"
          value={state.next_follow_up ?? ""}
          onChange={(e) => setFollowUpDate(e.target.value)}
          className="ml-auto h-8 rounded-lg border border-border bg-surface px-2 text-xs text-fg"
        />
      </div>

      {/* Log activity */}
      <form onSubmit={submit} className="space-y-3 rounded-xl bg-surface-2/60 p-3">
        <div role="tablist" className="grid grid-cols-3 gap-1 rounded-xl bg-surface p-1">
          {TABS.map(([key, label, Icon]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={tab === key}
              onClick={() => setTab(key)}
              className={cn(
                "flex items-center justify-center gap-1.5 rounded-lg py-2 text-xs font-bold transition",
                tab === key ? "bg-brand text-white shadow-sm dark:text-bg" : "text-muted hover:text-fg",
              )}
            >
              <Icon size={13} /> {label}
            </button>
          ))}
        </div>

        {suggestedChannel && tab === "APPROACH" && channel === suggestedChannel && (
          <p className="text-xs text-muted">Just reached out via {CHANNEL_LABEL[suggestedChannel]}? Log it here so the team knows.</p>
        )}

        {tab !== "NOTE" && (
          <div className="flex flex-wrap gap-1.5">
            {CHANNELS.map(([key, Icon]) => (
              <Chip key={key} active={channel === key} onClick={() => setChannel(channel === key ? null : key)}>
                <Icon size={12} /> {CHANNEL_LABEL[key]}
              </Chip>
            ))}
          </div>
        )}

        {tab === "RESPONSE" && (
          <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
            {OUTCOMES.map((o) => (
              <button
                key={o}
                type="button"
                aria-pressed={outcome === o}
                onClick={() => setOutcome(o)}
                className={cn(
                  "flex items-center justify-center gap-1.5 rounded-xl border px-2 py-2 text-xs font-bold transition",
                  outcome === o ? cn("border-transparent", OUTCOME_META[o].tone, "ring-2 ring-current") : "border-border hover:border-fg/30",
                )}
              >
                <span className={cn("size-2 rounded-full", OUTCOME_META[o].dot)} />
                {OUTCOME_META[o].label}
              </button>
            ))}
          </div>
        )}

        <textarea
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          rows={3}
          maxLength={4000}
          placeholder={
            tab === "RESPONSE"
              ? "What did they say? e.g. Wants a quote for 2 tonnes of sulphur-free sugar, monthly"
              : tab === "APPROACH"
                ? "What did you share? e.g. Sent product catalogue and price list"
                : "Internal note"
          }
          className="field h-auto py-2"
        />

        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-semibold text-muted">Follow-up</span>
          {[
            ["Tomorrow", 1],
            ["3 days", 3],
            ["1 week", 7],
          ].map(([label, days]) => (
            <Chip key={label as string} active={followUp === addDaysISO(days as number)} onClick={() => setFollowUp(followUp === addDaysISO(days as number) ? "" : addDaysISO(days as number))}>
              {label}
            </Chip>
          ))}
          <input
            type="date"
            aria-label="Custom follow-up date"
            value={followUp}
            min={todayISO()}
            onChange={(e) => setFollowUp(e.target.value)}
            className="h-8 rounded-lg border border-border bg-surface px-2 text-xs"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input
            value={author}
            onChange={(e) => setAuthor(e.target.value)}
            maxLength={80}
            placeholder="Logged by (your name)"
            aria-label="Logged by"
            className="field h-9 max-w-52 flex-1 text-xs"
          />
          <button type="submit" className="btn-primary ml-auto h-9" disabled={log.isPending}>
            {log.isPending ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />}
            {tab === "APPROACH" ? "Log approach" : tab === "RESPONSE" ? "Save response" : "Save note"}
          </button>
        </div>
      </form>

      {/* Decision maker */}
      <div className="space-y-2.5 rounded-xl border border-border p-3">
        <div className="flex items-center justify-between gap-2">
          <h4 className="flex items-center gap-2 text-sm font-bold">
            <UserRoundCheck size={15} className="text-brand" /> Decision maker
          </h4>
          <span className="text-[11px] text-muted">Purchase Manager / owner boosts reachability</span>
        </div>
        <div className="grid gap-2 sm:grid-cols-2">
          <input className="field h-9 text-sm" placeholder="Name" value={contact.contact_person} maxLength={120}
            onChange={(e) => setContact({ ...contact, contact_person: e.target.value })} aria-label="Contact name" />
          <input className="field h-9 text-sm" placeholder="Designation" list={`designations-${leadId}`} value={contact.designation} maxLength={120}
            onChange={(e) => setContact({ ...contact, designation: e.target.value })} aria-label="Designation" />
          <datalist id={`designations-${leadId}`}>
            {DESIGNATIONS.map((d) => (
              <option key={d} value={d} />
            ))}
          </datalist>
          <input className="field h-9 text-sm" placeholder="Direct phone" inputMode="tel" value={contact.contact_phone} maxLength={40}
            onChange={(e) => setContact({ ...contact, contact_phone: e.target.value })} aria-label="Direct phone" />
          <input className="field h-9 text-sm" placeholder="Direct email" type="email" value={contact.contact_email} maxLength={160}
            onChange={(e) => setContact({ ...contact, contact_email: e.target.value })} aria-label="Direct email" />
        </div>
        <button type="button" className="btn-ghost h-9 w-full" disabled={update.isPending} onClick={saveContact}>
          {update.isPending ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />} Save decision maker
        </button>
      </div>

      <div>
        <h4 className="mb-3 text-sm font-bold">History</h4>
        <Timeline activities={data.activities} />
      </div>
    </section>
  );
}
