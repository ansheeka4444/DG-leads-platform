"use client";

import { DatabaseZap, Factory, Flame, Globe2, Loader2, MapPinned, Radar, Rocket, Search, Sparkles, Wheat, Zap } from "lucide-react";
import { useState } from "react";
import {
  isJobActive,
  useJobs,
  useStartCustomDiscovery,
  useStartHotDiscovery,
  useStartIndiaImport,
  useStartWebSignals,
  useStates,
} from "@/lib/api";
import { InboundSources } from "@/components/inbound-sources";
import { GoogleMapsCard, ImportListCard } from "@/components/lead-sources";
import { RocketReachCard } from "@/components/decision-makers";
import { JobCard, jobTitle } from "@/components/job-card";
import { useToast } from "@/components/toast";
import { EmptyState, PageHeader } from "@/components/ui";

const HOT_SOURCES = [
  "Food & beverage manufacturers",
  "Wholesalers & distributors",
  "Sweet shops & confectioners",
  "Bakeries & pastry shops",
  "Dairies, ice-cream & beverages",
  "Caterers",
  "Supermarkets & food stores",
];

export default function DiscoveryPage() {
  const toast = useToast();
  const states = useStates();
  const jobs = useJobs(10);
  const startHot = useStartHotDiscovery();
  const startCustom = useStartCustomDiscovery();
  const startImport = useStartIndiaImport();
  const startSignals = useStartWebSignals();
  const [signalLimit, setSignalLimit] = useState("300");
  const [scope, setScope] = useState("");
  const [showOld, setShowOld] = useState(false);
  const [location, setLocation] = useState("");
  const [importScope, setImportScope] = useState("");
  const [horeca, setHoreca] = useState(false);

  const running = jobs.data?.items.find(isJobActive);
  const stateList = states.data?.states ?? [];

  const launchImport = () =>
    startImport.mutate(
      { state: importScope || null, include_horeca: horeca },
      {
        onSuccess: (job) => toast(`Full import started for ${job.state === "ALL INDIA" ? "all of India" : job.state}`),
        onError: (error) => toast(error.message, "error"),
      },
    );

  const launchSignals = () =>
    startSignals.mutate(
      { limit: Number(signalLimit) },
      {
        onSuccess: (job) => toast(`Reading ${job.limit} lead websites for products, WhatsApp & social pages`),
        onError: (error) => toast(error.message, "error"),
      },
    );

  const launchHot = () =>
    startHot.mutate(
      { state: scope || null, force: false },
      {
        onSuccess: (job) => toast(`Hot-lead refresh started for ${job.state === "ALL INDIA" ? "all of India" : job.state}`),
        onError: (error) => toast(error.message, "error"),
      },
    );

  const launchCustom = (event: React.FormEvent) => {
    event.preventDefault();
    const value = location.trim();
    if (!value) return;
    startCustom.mutate(value, {
      onSuccess: () => {
        toast(`Discovery started for ${value}`);
        setLocation("");
      },
      onError: (error) => toast(error.message, "error"),
    });
  };

  return (
    <>
      <PageHeader
        title="Lead discovery"
        description="Find new buyers from OpenStreetMap in every state, city, town and village of India."
      />

      <div className="grid gap-5 xl:grid-cols-[1.15fr_0.85fr]">
        <div className="space-y-5">
          <section className="card overflow-hidden">
            <div className="border-b border-border bg-gradient-to-br from-brand-soft via-surface to-b2b-soft p-5 sm:p-6">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-brand px-2.5 py-1 text-[11px] font-bold text-white dark:text-bg">
                <Globe2 size={12} /> Recommended · every city
              </span>
              <h2 className="mt-3 font-display text-xl font-extrabold">Full India import</h2>
              <p className="mt-1 max-w-xl text-sm text-muted">
                Downloads the complete OpenStreetMap data for India (≈1.7 GB, cached for a week) and imports every mapped buyer in all 36
                states and UTs — each lead tagged with its state and nearest city, town or village. Then crawls websites of the hottest leads
                that are missing contacts. Independent of the busy public search servers.
              </p>
            </div>
            <div className="grid gap-4 p-5 sm:grid-cols-[1fr_auto] sm:items-end sm:p-6">
              <div className="space-y-3">
                <label className="block">
                  <span className="mb-1.5 block text-xs font-bold text-muted">Coverage</span>
                  <select className="field" value={importScope} onChange={(e) => setImportScope(e.target.value)}>
                    <option value="">All India · 36 states & UTs</option>
                    {stateList.map((s) => (
                      <option key={s} value={s}>
                        {s}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="flex items-center gap-2 text-sm text-muted">
                  <input type="checkbox" checked={horeca} onChange={(e) => setHoreca(e.target.checked)} className="size-4 accent-[var(--brand)]" />
                  Also import restaurants, cafés & hotels (many more, mostly cold leads)
                </label>
              </div>
              <button type="button" className="btn-primary h-11 px-5" disabled={startImport.isPending || Boolean(running)} onClick={launchImport}>
                {startImport.isPending ? <Loader2 size={16} className="animate-spin" /> : <DatabaseZap size={16} />}
                {running ? "A job is running" : "Import leads"}
              </button>
            </div>
          </section>

          <section className="card overflow-hidden">
            <div className="border-b border-border bg-gradient-to-br from-brand-soft via-surface to-hot-soft p-5 sm:p-6">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-brand px-2.5 py-1 text-[11px] font-bold text-white dark:text-bg">
                <Wheat size={12} /> Ingredient users · better leads
              </span>
              <h2 className="mt-3 font-display text-xl font-extrabold">Find who uses sugar &amp; jaggery as an ingredient</h2>
              <p className="mt-1 max-w-xl text-sm text-muted">
                Reads the websites of relevant leads (ingredient users and hot leads first) and records the sugar-based products each one
                makes: mithai, cakes, jams, sauces, chikki, beverages and so on. It also flags any site that mentions Dhampur Green or
                Dhampur Sugar, saves the WhatsApp number the business publishes, and saves its LinkedIn, Instagram and Facebook pages.
                Each lead is then re-scored.
              </p>
            </div>
            <div className="grid gap-4 p-5 sm:grid-cols-[1fr_auto] sm:items-end sm:p-6">
              <label className="block">
                <span className="mb-1.5 block text-xs font-bold text-muted">Websites to read</span>
                <select className="field" value={signalLimit} onChange={(e) => setSignalLimit(e.target.value)}>
                  {["100", "300", "1000", "3000"].map((n) => (
                    <option key={n} value={n}>
                      {n} websites{n === "300" ? " · about 15 minutes" : ""}
                    </option>
                  ))}
                </select>
              </label>
              <button type="button" className="btn-primary h-11 px-5" disabled={startSignals.isPending || Boolean(running)} onClick={launchSignals}>
                {startSignals.isPending ? <Loader2 size={16} className="animate-spin" /> : <Wheat size={16} />}
                {running ? "A job is running" : "Scan websites"}
              </button>
            </div>
          </section>

          <RocketReachCard busy={Boolean(running)} />

          <GoogleMapsCard states={stateList} busy={Boolean(running)} />

          <ImportListCard />

          <InboundSources />

          <section className="card overflow-hidden">
            <div className="relative border-b border-border bg-gradient-to-br from-hot-soft via-surface to-brand-soft p-5 sm:p-6">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-hot px-2.5 py-1 text-[11px] font-bold text-white">
                <Flame size={12} /> Fast · about 5–15 minutes
              </span>
              <h2 className="mt-3 font-display text-xl font-extrabold">Hot-lead refresh</h2>
              <p className="mt-1 max-w-xl text-sm text-muted">
                Re-reads the India business map saved on this computer (no slow city-by-city searching), re-scores every buyer, then visits
                the websites of up to 600 hot leads that still have no phone or email to find them.
              </p>
              <ul className="mt-4 flex flex-wrap gap-1.5">
                {HOT_SOURCES.map((s) => (
                  <li key={s} className="rounded-full border border-border bg-surface/80 px-2.5 py-1 text-xs font-medium">
                    {s}
                  </li>
                ))}
              </ul>
            </div>

            <div className="grid gap-4 p-5 sm:grid-cols-[1fr_auto] sm:items-end sm:p-6">
              <div className="space-y-3">
                <label className="block">
                  <span className="mb-1.5 block text-xs font-bold text-muted">Coverage</span>
                  <select className="field" value={scope} onChange={(e) => setScope(e.target.value)}>
                    <option value="">All India · 36 states &amp; UTs</option>
                    {stateList.map((s) => (
                      <option key={s} value={s}>
                        {s}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <button type="button" className="btn-primary h-11 px-5" disabled={startHot.isPending || Boolean(running)} onClick={launchHot}>
                {startHot.isPending ? <Loader2 size={16} className="animate-spin" /> : <Rocket size={16} />}
                {running ? "Wait: a job is running" : "Start refresh"}
              </button>
            </div>
          </section>

          <section className="card p-5 sm:p-6">
            <h2 className="flex items-center gap-2 font-display text-base font-bold">
              <MapPinned size={18} className="text-brand" /> Search one location
            </h2>
            <p className="mt-1 text-sm text-muted">Any city, district or locality — e.g. “Dhampur, Bijnor, Uttar Pradesh”. Runs the full zone search with website enrichment.</p>
            <form onSubmit={launchCustom} className="mt-4 flex flex-col gap-2 sm:flex-row">
              <label className="relative flex-1">
                <span className="sr-only">Location</span>
                <Search size={16} className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-muted" />
                <input
                  value={location}
                  onChange={(e) => setLocation(e.target.value)}
                  maxLength={200}
                  placeholder="City, district or locality in India"
                  className="field pl-9"
                />
              </label>
              <button type="submit" className="btn-ghost" disabled={!location.trim() || startCustom.isPending}>
                {startCustom.isPending ? <Loader2 size={15} className="animate-spin" /> : <Radar size={15} />} Discover
              </button>
            </form>
          </section>

          <section className="card p-5 sm:p-6">
            <h2 className="font-display text-base font-bold">How hot leads are scored</h2>
            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              {[
                [Factory, "Category weight", "Manufacturers and wholesalers score highest, then confectioners, bakeries, dairies and supermarkets."],
                [Sparkles, "Business signals", "Names with words like traders, foods, agro, mithai, sweets, bakery or catering add points."],
                [Zap, "Reachability", "A phone number, email or website adds points — hot leads should be contactable."],
                [Flame, "Tiers", "Hot ≥ 70 · Warm 35–69 · Cold < 35 (out of 100)."],
              ].map(([Icon, title, text]) => {
                const I = Icon as typeof Flame;
                return (
                  <div key={title as string} className="flex gap-3 rounded-xl bg-surface-2 p-3.5">
                    <I size={18} className="mt-0.5 shrink-0 text-brand" />
                    <div>
                      <strong className="text-sm">{title as string}</strong>
                      <p className="mt-0.5 text-xs text-muted">{text as string}</p>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        </div>

        <section className="card h-fit p-5 sm:p-6">
          <h2 className="font-display text-base font-bold">Discovery jobs</h2>
          <p className="mt-1 text-xs text-muted">
            {running ? (
              <>
                Running now: <b className="text-fg">{jobTitle(running)}</b>. New jobs can start when it finishes.
              </>
            ) : (
              "No job running. Progress updates automatically while one runs."
            )}
          </p>
          <div className="mt-4 space-y-3">
            {jobs.isPending &&
              Array.from({ length: 3 }, (_, i) => <div key={i} className="skeleton h-28 rounded-2xl" />)}
            {jobs.data?.items.length === 0 && (
              <EmptyState icon={Radar} title="No discovery jobs yet">
                <p className="text-sm text-muted">Start a hot-lead sweep to find buyers.</p>
              </EmptyState>
            )}
            {(showOld ? jobs.data?.items : jobs.data?.items.slice(0, 4))?.map((job) => <JobCard key={job.job_id} job={job} />)}
            {(jobs.data?.items.length ?? 0) > 4 && (
              <button type="button" className="btn-ghost w-full justify-center text-xs" onClick={() => setShowOld((v) => !v)}>
                {showOld ? "Show fewer" : `Show ${(jobs.data?.items.length ?? 0) - 4} older jobs`}
              </button>
            )}
          </div>
        </section>
      </div>
    </>
  );
}
