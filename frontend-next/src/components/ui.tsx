import clsx, { type ClassValue } from "clsx";
import { Flame, Globe, Mail, MessageCircle, Phone, Share2, UserRoundCheck, type LucideIcon } from "lucide-react";
import { OUTCOME_META, STAGE_META, TIER_LABEL, tierOf } from "@/lib/format";
import type { Outcome, ReachChannel, Segment, Stage, Tier } from "@/lib/types";

export const cn = (...classes: ClassValue[]) => clsx(classes);

export function StageBadge({ stage, outcome }: { stage: Stage; outcome?: Outcome | null }) {
  const meta = outcome && stage === "REVERTED" ? OUTCOME_META[outcome] : STAGE_META[stage];
  return (
    <span className={cn("inline-flex items-center rounded-md px-1.5 py-0.5 text-[11px] font-bold whitespace-nowrap", meta.tone)}>
      {stage === "REVERTED" && outcome ? `Reverted · ${meta.label}` : meta.label}
    </span>
  );
}

const REACH_ICONS: Array<[ReachChannel, LucideIcon, string]> = [
  ["phone", Phone, "Phone"],
  ["whatsapp", MessageCircle, "WhatsApp"],
  ["email", Mail, "Email"],
  ["decision_maker", UserRoundCheck, "Decision maker"],
  ["website", Globe, "Website"],
  ["social", Share2, "Social profile"],
];

/** Which ways we can reach the lead, plus the 0-100 reachability score. */
export function ReachIndicator({ score, channels }: { score: number; channels: ReachChannel[] }) {
  const tone = score >= 55 ? "text-brand" : score >= 30 ? "text-[color-mix(in_oklch,var(--warm)_75%,var(--fg))]" : "text-muted";
  return (
    <div className="flex items-center gap-2" title={`Reachability ${score}/100`}>
      <span className={cn("w-7 text-right font-display text-sm font-extrabold tabular-nums", tone)}>{score}</span>
      <span className="flex gap-0.5">
        {REACH_ICONS.map(([key, Icon, label]) => {
          const on = channels.includes(key);
          return (
            <span
              key={key}
              aria-label={`${label}: ${on ? "available" : "missing"}`}
              className={cn("grid size-5 place-items-center rounded", on ? "bg-brand-soft text-brand" : "bg-surface-2 text-muted/40")}
            >
              <Icon size={11} strokeWidth={2.4} />
            </span>
          );
        })}
      </span>
    </div>
  );
}

const TIER_STYLES: Record<Tier, string> = {
  HIGH: "bg-hot-soft text-hot",
  MEDIUM: "bg-warm-soft text-[color-mix(in_oklch,var(--warm)_75%,var(--fg))]",
  LOW: "bg-cold-soft text-muted",
};

export function TierBadge({ tier, className }: { tier: string | null | undefined; className?: string }) {
  const value = tierOf(tier);
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-bold", TIER_STYLES[value], className)}>
      {value === "HIGH" && <Flame size={11} strokeWidth={2.5} />}
      {TIER_LABEL[value]}
    </span>
  );
}

export function SegmentBadge({ segment }: { segment: Segment }) {
  return (
    <span
      className={cn(
        "inline-flex rounded-md px-1.5 py-0.5 text-[10.5px] font-extrabold tracking-wide",
        segment === "B2B" ? "bg-b2b-soft text-b2b" : "bg-b2c-soft text-b2c",
      )}
    >
      {segment}
    </span>
  );
}

const METER_COLOR: Record<Tier, string> = { HIGH: "bg-hot", MEDIUM: "bg-warm", LOW: "bg-cold" };

export function FitMeter({ score, tier }: { score: number | null; tier: string | null }) {
  const value = Math.max(0, Math.min(100, Number(score ?? 0)));
  const t = tierOf(tier);
  return (
    <div className="flex items-center gap-2.5" title={`Buyer-fit ${value}/100`}>
      <span className="w-7 text-right font-display text-sm font-extrabold tabular-nums">{value}</span>
      <span className="h-1.5 w-16 overflow-hidden rounded-full bg-surface-2">
        <span className={cn("block h-full rounded-full transition-[width] duration-500", METER_COLOR[t])} style={{ width: `${value}%` }} />
      </span>
      <TierBadge tier={t} />
    </div>
  );
}

export function StatCard({
  label,
  value,
  hint,
  icon: Icon,
  tone = "brand",
  loading,
}: {
  label: string;
  value: string;
  hint?: string;
  icon: LucideIcon;
  tone?: "brand" | "hot" | "b2b" | "b2c";
  loading?: boolean;
}) {
  const tones = {
    brand: "bg-brand-soft text-brand",
    hot: "bg-hot-soft text-hot",
    b2b: "bg-b2b-soft text-b2b",
    b2c: "bg-b2c-soft text-b2c",
  };
  return (
    <article className="card p-5">
      <div className="flex items-center justify-between text-xs font-semibold text-muted">
        {label}
        <span className={cn("grid size-8 place-items-center rounded-lg", tones[tone])}>
          <Icon size={16} />
        </span>
      </div>
      {loading ? (
        <div className="skeleton mt-3 h-8 w-24" />
      ) : (
        <strong className="mt-2 block font-display text-3xl font-extrabold tracking-tight">{value}</strong>
      )}
      {hint && <p className="mt-1 text-xs text-muted">{hint}</p>}
    </article>
  );
}

export function ProgressBar({ value, className, tone = "bg-brand" }: { value: number; className?: string; tone?: string }) {
  return (
    <div className={cn("h-2 overflow-hidden rounded-full bg-surface-2", className)}>
      <div className={cn("h-full rounded-full transition-[width] duration-700", tone)} style={{ width: `${Math.max(0, Math.min(100, value))}%` }} />
    </div>
  );
}

export function PageHeader({ title, description, actions }: { title: string; description?: string; actions?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="font-display text-2xl font-extrabold tracking-tight sm:text-[28px]">{title}</h1>
        {description && <p className="mt-1 max-w-2xl text-sm text-muted">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export function EmptyState({ icon: Icon, title, children }: { icon: LucideIcon; title: string; children?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-2 px-4 py-14 text-center">
      <span className="grid size-12 place-items-center rounded-full bg-brand-soft text-brand">
        <Icon size={22} />
      </span>
      <strong className="font-display text-base">{title}</strong>
      {children}
    </div>
  );
}
