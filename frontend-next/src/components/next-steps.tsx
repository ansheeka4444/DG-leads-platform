"use client";

import { ArrowRight, MailPlus, MessageSquareReply, PhoneCall, PhoneForwarded } from "lucide-react";
import Link from "next/link";
import { useFunnel } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { cn } from "./ui";

const ICONS = { reply: MessageSquareReply, call: PhoneCall, email: MailPlus, first_call: PhoneForwarded } as const;
const TONES: Record<string, string> = {
  reply: "border-hot/50 bg-hot/5",
  call: "border-brand/40",
  email: "",
  first_call: "",
};

/** The customer funnel's next step for every lead, in the order to work them: replies first. */
export function NextStepsCard({ title = "Today's actions: move buyers down the funnel" }: { title?: string }) {
  const report = useFunnel(30);
  const steps = report.data?.next_steps ?? [];
  return (
    <section>
      <h2 className="mb-2 font-display text-base font-bold">{title}</h2>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {report.isPending
          ? Array.from({ length: 4 }, (_, i) => <div key={i} className="skeleton h-28" />)
          : steps.map((step, i) => {
              const Icon = ICONS[step.key as keyof typeof ICONS] ?? ArrowRight;
              return (
                <Link
                  key={step.key}
                  href={step.href}
                  className={cn("card group flex flex-col gap-1 border p-4 transition hover:-translate-y-0.5", TONES[step.key])}
                >
                  <span className="flex items-center gap-2 text-xs font-semibold text-muted">
                    <span className="grid h-5 w-5 place-items-center rounded-full bg-surface-2 text-[10px] font-bold text-fg">{i + 1}</span>
                    <Icon size={14} className={step.key === "reply" ? "text-hot" : "text-brand"} />
                    {step.label}
                  </span>
                  <strong className={cn("font-display text-3xl font-extrabold tabular-nums", step.count ? "text-fg" : "text-muted")}>
                    {formatNumber(step.count)}
                  </strong>
                  <span className="flex items-center justify-between gap-2 text-xs text-muted">
                    {step.hint}
                    <ArrowRight size={14} className="shrink-0 text-brand transition group-hover:translate-x-0.5" />
                  </span>
                </Link>
              );
            })}
      </div>
    </section>
  );
}
