import { AlertTriangle, CheckCircle2, Clock3, Flame, Globe2, Loader2, MapPin, PauseCircle, Users, Wheat, X } from "lucide-react";
import { isJobActive, isJobStalled, useCancelJob } from "@/lib/api";
import { formatNumber, percent, relativeTime } from "@/lib/format";
import type { DiscoveryJob } from "@/lib/types";
import { useToast } from "./toast";
import { cn, ProgressBar } from "./ui";

type Kind = "import" | "hot" | "enrich" | "signals" | "rocketreach" | "google" | "custom" | "batch";

function kindOf(job: DiscoveryJob): Kind {
  const s = job.state ?? "";
  if (s.startsWith("OSM IMPORT: ")) return "import";
  if (s.startsWith("HOT: ")) return "hot";
  if (s.startsWith("ENRICH: website products")) return "signals";
  if (s.startsWith("ENRICH: ")) return "enrich";
  if (s.startsWith("ROCKETREACH")) return "rocketreach";
  if (s.startsWith("GOOGLE MAPS: ")) return "google";
  if (s.startsWith("CUSTOM: ")) return "custom";
  return "batch";
}

/** Title, icon, progress unit and the three numbers that matter for each job type. */
const KIND: Record<Kind, { title: (scope: string) => string; icon: typeof MapPin; unit: string; stats: (j: DiscoveryJob) => Array<[string, number]> }> = {
  import: {
    title: (s) => `Full India import · ${s}`,
    icon: Globe2,
    unit: "states",
    stats: (j) => [["Businesses checked", j.discovered_count], ["New leads added", j.saved_count], ["New contacts proven", j.evidence_count]],
  },
  hot: {
    title: (s) => `Hot-lead refresh · ${s}`,
    icon: Flame,
    unit: "states",
    stats: (j) => [["Businesses checked", j.discovered_count], ["New leads added", j.saved_count], ["New contacts proven", j.evidence_count]],
  },
  enrich: {
    title: () => "Finding phone & email on websites",
    icon: MapPin,
    unit: "websites",
    stats: (j) => [["New contacts", j.discovered_count], ["Websites read", j.saved_count], ["Contacts proven", j.evidence_count]],
  },
  signals: {
    title: () => "Website scan · products, WhatsApp & social pages",
    icon: Wheat,
    unit: "websites",
    stats: (j) => [["New contacts", j.discovered_count], ["Websites read", j.saved_count], ["Contacts proven", j.evidence_count]],
  },
  rocketreach: {
    title: () => "RocketReach · decision makers at big buyers",
    icon: Users,
    unit: "companies",
    stats: (j) => [["People found", j.discovered_count], ["Verified emails", j.saved_count], ["Errors", j.failed_locations?.length ?? 0]],
  },
  google: {
    title: (s) => `Google Maps search · ${s}`,
    icon: MapPin,
    unit: "searches",
    stats: (j) => [["Businesses found", j.discovered_count], ["New leads", j.saved_count], ["Errors", j.failed_locations?.length ?? 0]],
  },
  custom: {
    title: (s) => `Location search · ${s}`,
    icon: MapPin,
    unit: "locations",
    stats: (j) => [["Businesses found", j.discovered_count], ["Saved", j.saved_count], ["Failed", j.failed_locations?.length ?? 0]],
  },
  batch: {
    title: (s) => `City batch · ${s}`,
    icon: MapPin,
    unit: "cities",
    stats: (j) => [["Businesses found", j.discovered_count], ["Saved", j.saved_count], ["Failed cities", j.failed_locations?.length ?? 0]],
  },
};

const STATUS: Record<string, { label: string; tone: string; icon: typeof CheckCircle2 }> = {
  RUNNING: { label: "Running", tone: "bg-brand text-white dark:text-bg", icon: Loader2 },
  PENDING: { label: "Starting", tone: "bg-brand text-white dark:text-bg", icon: Loader2 },
  STALLED: { label: "Stalled", tone: "bg-hot text-white", icon: PauseCircle },
  COMPLETED: { label: "Done", tone: "bg-brand-soft text-brand", icon: CheckCircle2 },
  FAILED: { label: "Failed", tone: "bg-hot-soft text-hot", icon: AlertTriangle },
  CANCELLED: { label: "Stopped", tone: "bg-surface-2 text-muted", icon: X },
  INTERRUPTED: { label: "Interrupted", tone: "bg-warm-soft text-fg", icon: PauseCircle },
};

function duration(fromIso: string, toIso?: string | null) {
  const ms = Math.max(0, (toIso ? Date.parse(toIso) : Date.now()) - Date.parse(fromIso));
  const min = Math.round(ms / 60000);
  if (min < 1) return "under a minute";
  if (min < 60) return `${min} min`;
  return `${Math.floor(min / 60)} h ${min % 60} min`;
}

function scopeOf(job: DiscoveryJob) {
  const s = job.state ?? "";
  const i = s.indexOf(": ");
  const scope = i >= 0 ? s.slice(i + 2) : s || "ALL INDIA";
  return scope === "ALL INDIA" ? "All India" : scope;
}

export function jobTitle(job: DiscoveryJob) {
  return KIND[kindOf(job)].title(scopeOf(job));
}

export function JobCard({ job, compact }: { job: DiscoveryJob; compact?: boolean }) {
  const toast = useToast();
  const cancel = useCancelJob();
  const kind = KIND[kindOf(job)];
  const stalled = isJobStalled(job);
  const active = isJobActive(job);
  const status = STATUS[stalled ? "STALLED" : job.status] ?? { label: job.status, tone: "bg-surface-2 text-muted", icon: AlertTriangle };
  const done = job.processed_locations ?? 0;
  const total = job.total_locations || 1;
  const progress = percent(done, total);
  const started = job.started_at ?? job.created_at;
  const Icon = kind.icon;
  const StatusIcon = status.icon;

  // Time left from the pace so far (only once some progress exists).
  let eta = "";
  if (active && done > 0 && done < total) {
    const perUnit = (Date.now() - Date.parse(started)) / done;
    eta = duration(new Date(Date.now() - perUnit * (total - done)).toISOString());
  }

  return (
    <article className={cn("rounded-2xl border border-border p-4", active && "border-brand/50 bg-brand-soft/40", stalled && "border-hot/40")}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="flex items-center gap-2 text-sm font-bold">
            <Icon size={15} className={cn("shrink-0", kindOf(job) === "hot" ? "text-hot" : "text-brand")} />
            <span className="truncate">{kind.title(scopeOf(job))}</span>
          </h3>
          <p className="mt-0.5 flex items-center gap-1 text-xs text-muted">
            <Clock3 size={11} />
            {active
              ? `Running for ${duration(started)}${eta ? ` · about ${eta} left` : ""}`
              : stalled
                ? `No progress for ${duration(job.updated_at)}`
                : `${relativeTime(started)} · took ${duration(started, job.completed_at ?? job.updated_at)}`}
          </p>
        </div>
        <span className={cn("inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-bold", status.tone)}>
          <StatusIcon size={11} className={cn(active && "animate-spin")} />
          {status.label}
        </span>
      </div>

      <div className="mt-3 flex items-center gap-3">
        <ProgressBar value={progress} className="flex-1" tone={job.status === "FAILED" || stalled ? "bg-hot" : "bg-brand"} />
        <span className="shrink-0 text-right text-xs font-semibold tabular-nums">
          {formatNumber(done)}/{formatNumber(job.total_locations)} {kind.unit}
        </span>
      </div>

      {!compact && (
        <dl className="mt-3 grid grid-cols-3 gap-2 text-center">
          {kind.stats(job).map(([label, value]) => (
            <div key={label} className="rounded-lg bg-surface-2 py-2">
              <dd className={cn("font-display text-base font-extrabold tabular-nums", !value && "text-muted")}>{formatNumber(value)}</dd>
              <dt className="text-[10.5px] text-muted">{label}</dt>
            </div>
          ))}
        </dl>
      )}

      {stalled ? (
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-lg bg-hot-soft px-3 py-2 text-xs text-hot">
          This job stopped updating (usually because the dashboard was restarted). Clear it to start a new one.
          <button
            type="button"
            className="rounded-md bg-hot px-2 py-1 font-semibold text-white"
            disabled={cancel.isPending}
            onClick={() => cancel.mutate(job.job_id, { onSuccess: () => toast("Job cleared"), onError: (e) => toast(e.message, "error") })}
          >
            Clear job
          </button>
        </div>
      ) : (
        job.error_message && <p className="mt-2 text-xs text-muted">{job.error_message}</p>
      )}
    </article>
  );
}
