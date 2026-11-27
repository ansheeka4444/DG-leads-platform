import type { Channel, Outcome, Segment, Stage, Tier } from "./types";

export const formatNumber = (value: number | null | undefined) =>
  Number(value ?? 0).toLocaleString("en-IN");

export const humanize = (value: string | null | undefined) => {
  const text = String(value ?? "").replaceAll("_", " ").trim();
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : "";
};

export const percent = (part: number, whole: number) => (whole ? Math.round((part / whole) * 100) : 0);

export const relativeTime = (iso: string | null | undefined) => {
  if (!iso) return "—";
  const seconds = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
  const rtf = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
  const units: Array<[Intl.RelativeTimeFormatUnit, number]> = [
    ["day", 86_400],
    ["hour", 3_600],
    ["minute", 60],
  ];
  for (const [unit, size] of units) {
    if (Math.abs(seconds) >= size) return rtf.format(-Math.round(seconds / size), unit);
  }
  return "just now";
};

export const tierOf = (tier: string | null | undefined): Tier => {
  const value = String(tier ?? "LOW").toUpperCase();
  return value === "HIGH" || value === "MEDIUM" ? value : "LOW";
};

export const TIER_LABEL: Record<Tier, string> = { HIGH: "Hot", MEDIUM: "Warm", LOW: "Cold" };

export const SEGMENT_META: Record<Segment, { title: string; subtitle: string; examples: string }> = {
  B2B: {
    title: "B2B",
    subtitle: "Institutional & bulk",
    examples: "Manufacturers, wholesalers, sweet shops, bakeries, caterers, HoReCa",
  },
  B2C: {
    title: "B2C",
    subtitle: "Retail outlets",
    examples: "Supermarkets, grocery & convenience stores",
  },
};

export const safeHttpUrl = (value: string | null | undefined) => {
  if (!value) return null;
  const url = /^https?:\/\//i.test(value) ? value : `https://${value}`;
  try {
    return new URL(url).toString();
  } catch {
    return null;
  }
};

export const STAGE_META: Record<Stage, { label: string; tone: string }> = {
  TO_APPROACH: { label: "To approach", tone: "bg-surface-2 text-muted" },
  APPROACHED: { label: "Approached", tone: "bg-b2b-soft text-b2b" },
  REVERTED: { label: "Reverted", tone: "bg-brand-soft text-brand" },
};

export const OUTCOME_META: Record<Outcome, { label: string; tone: string; dot: string }> = {
  INTERESTED: { label: "Interested", tone: "bg-brand-soft text-brand", dot: "bg-brand" },
  FOLLOW_UP: { label: "Follow-up", tone: "bg-warm-soft text-[color-mix(in_oklch,var(--warm)_70%,var(--fg))]", dot: "bg-warm" },
  NOT_INTERESTED: { label: "Not interested", tone: "bg-cold-soft text-muted", dot: "bg-cold" },
  CONVERTED: { label: "Order placed", tone: "bg-hot-soft text-hot", dot: "bg-hot" },
};

export const CHANNEL_LABEL: Record<Channel, string> = {
  CALL: "Call",
  EMAIL: "Email",
  WHATSAPP: "WhatsApp",
  SOCIAL: "Social media",
  VISIT: "Visit",
  MEETING: "Meeting",
  OTHER: "Other",
};

/** "2026-11-27" (or an ISO timestamp) -> "27 Nov" */
export const formatDay = (iso: string | null | undefined) =>
  iso ? new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" }) : "—";

const localISO = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

export const todayISO = () => localISO(new Date());

export const addDaysISO = (days: number) => {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return localISO(d);
};
