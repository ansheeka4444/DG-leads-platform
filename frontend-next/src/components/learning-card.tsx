"use client";

import { Brain, Loader2, RefreshCw } from "lucide-react";
import { useLearning, useTrainEngine } from "@/lib/api";
import { formatNumber, relativeTime } from "@/lib/format";
import { cn } from "./ui";
import { useToast } from "./toast";

/** Which buyer types actually reply, and how that changes the best-first order. */
export function LearningCard() {
  const toast = useToast();
  const learning = useLearning();
  const train = useTrainEngine();
  const s = learning.data;
  if (!s) return null;
  const max = Math.max(1, ...s.table.map((t) => t.raw_reply_rate));

  return (
    <section className="card p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 font-display text-base font-bold">
            <Brain size={16} className="text-brand" /> What the engine learned from replies
          </h2>
          <p className="mt-1 max-w-2xl text-xs text-muted">
            From {formatNumber(s.approached)} approached leads and {formatNumber(s.replies)} replies (average {s.baseline_rate}%). Business
            types that reply more get extra priority, so best-first queues and campaigns reach them first. Confidence:{" "}
            <b className="text-fg">{s.confidence}</b>
            {s.confidence === "low" && " (few replies yet, so changes stay small and sharpen as more replies come in)"}. Retrains
            automatically after every reply check · last {relativeTime(s.trained_at)}.
          </p>
        </div>
        <button
          type="button"
          className="btn-ghost"
          disabled={train.isPending}
          onClick={() => train.mutate(undefined, { onSuccess: () => toast("Engine retrained"), onError: (e) => toast(e.message, "error") })}
        >
          {train.isPending ? <Loader2 size={15} className="animate-spin" /> : <RefreshCw size={15} />} Retrain now
        </button>
      </div>
      <div className="mt-4 overflow-x-auto">
        <table className="w-full min-w-[640px] text-left text-sm">
          <thead className="text-[11px] font-bold tracking-wider text-muted uppercase">
            <tr>
              <th className="py-1.5">Business type</th>
              <th className="py-1.5 text-right">Approached</th>
              <th className="py-1.5 text-right">Replied</th>
              <th className="py-1.5 text-right">Bounced</th>
              <th className="py-1.5 pl-4">Reply rate</th>
              <th className="py-1.5 text-right">Priority</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border tabular-nums">
            {s.table.map((t) => (
              <tr key={t.audience}>
                <td className="py-2 font-semibold">{t.label}</td>
                <td className="py-2 text-right">{formatNumber(t.approached)}</td>
                <td className="py-2 text-right">{formatNumber(t.replied)}</td>
                <td className="py-2 text-right text-muted">{formatNumber(t.bounced)}</td>
                <td className="py-2 pl-4">
                  <span className="inline-flex items-center gap-2">
                    <span className="h-1.5 w-20 overflow-hidden rounded-full bg-surface-2">
                      <span className="block h-full rounded-full bg-chart-response" style={{ width: `${(100 * t.raw_reply_rate) / max}%` }} />
                    </span>
                    {t.raw_reply_rate}%
                  </span>
                </td>
                <td className={cn("py-2 text-right font-bold", t.bonus > 0 ? "text-brand" : t.bonus < 0 ? "text-hot" : "text-muted")}>
                  {t.bonus > 0 ? `+${t.bonus}` : t.bonus}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
