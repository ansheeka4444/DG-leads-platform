import { AlertTriangle, CheckCircle2, Flame, Loader2, MapPin } from "lucide-react";
import { isJobActive } from "@/lib/api";
import { formatNumber, percent, relativeTime } from "@/lib/format";
import type { DiscoveryJob } from "@/lib/types";
import { cn, ProgressBar } from "./ui";

const isImport = (job: DiscoveryJob) => (job.state ?? "").startsWith("OSM IMPORT: ");
const isEnrich = (job: DiscoveryJob) => (job.state ?? "").startsWith("ENRICH: ");

export function jobTitle(job: DiscoveryJob) {
  const scope = job.state || "ALL INDIA";
  if (isImport(job)) return `Full India import · ${scope.slice(12)}`;
  if (isEnrich(job)) return "Contact enrichment · crawling lead websites";
  if (scope.startsWith("HOT: ")) return `Hot-lead sweep · ${scope.slice(5)}`;
  if (scope.startsWith("CUSTOM: ")) return `Custom location · ${scope.slice(8)}`;
  return `Batch discovery · ${scope}`;
}

export function JobCard({ job, compact }: { job: DiscoveryJob; compact?: boolean }) {
  const active = isJobActive(job);
  const done = job.processed_locations ?? 0;
  const progress = percent(done, job.total_locations || 1);
  const failed = job.failed_locations?.length ?? 0;
  const isHot = (job.state ?? "").startsWith("HOT: ") || isImport(job);
  const unit = isImport(job) ? "states" : isEnrich(job) ? "websites" : "cities";
  const stats: Array<[string, number]> = isEnrich(job)
    ? [["Contacts found", job.discovered_count], ["Websites crawled", job.saved_count], ["Evidence", job.evidence_count]]
    : [["Discovered", job.discovered_count], ["Saved", job.saved_count], isImport(job) ? ["Evidence", job.evidence_count] : ["Failed cities", failed]];

  return (
    <article className={cn("rounded-2xl border border-border p-4", active && "border-brand/50 bg-brand-soft/40")}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="flex items-center gap-2 text-sm font-bold">
            {isHot ? <Flame size={15} className="shrink-0 text-hot" /> : <MapPin size={15} className="shrink-0 text-brand" />}
            <span className="truncate">{jobTitle(job)}</span>
          </h3>
          <p className="mt-0.5 text-xs text-muted">
            Started {relativeTime(job.started_at ?? job.created_at)}
            {job.completed_at && ` · finished ${relativeTime(job.completed_at)}`}
          </p>
        </div>
        <span
          className={cn(
            "inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-bold",
            active && "bg-brand text-white dark:text-bg",
            job.status === "COMPLETED" && "bg-brand-soft text-brand",
            job.status === "FAILED" && "bg-hot-soft text-hot",
          )}
        >
          {active ? <Loader2 size={11} className="animate-spin" /> : job.status === "COMPLETED" ? <CheckCircle2 size={11} /> : <AlertTriangle size={11} />}
          {job.status}
        </span>
      </div>

      <div className="mt-3 flex items-center gap-3">
        <ProgressBar value={progress} className="flex-1" tone={job.status === "FAILED" ? "bg-hot" : "bg-brand"} />
        <span className="w-24 text-right text-xs font-semibold tabular-nums">
          {formatNumber(done)}/{formatNumber(job.total_locations)} {unit}
        </span>
      </div>

      {!compact && (
        <dl className="mt-3 grid grid-cols-3 gap-2 text-center">
          {stats.map(([label, value]) => (
            <div key={label} className="rounded-lg bg-surface-2 py-2">
              <dd className="font-display text-base font-extrabold tabular-nums">{formatNumber(value)}</dd>
              <dt className="text-[10.5px] text-muted">{label}</dt>
            </div>
          ))}
        </dl>
      )}
      {job.error_message && <p className="mt-2 text-xs text-muted">{job.error_message}</p>}
    </article>
  );
}
