"use client";

import { FileUp, Loader2, MapPin, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { type ImportResult, useImportList, useOutreachStatus, useStartGoogleDiscovery } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { useToast } from "./toast";

/**
 * Google Maps (official Places API): many more Indian businesses than
 * OpenStreetMap, with phone, website and review counts (a size signal).
 */
export function GoogleMapsCard({ states, busy }: { states: string[]; busy: boolean }) {
  const toast = useToast();
  const status = useOutreachStatus();
  const start = useStartGoogleDiscovery();
  const [city, setCity] = useState("");
  const [state, setState] = useState("");
  const [budget, setBudget] = useState("100");
  const configured = status.data?.google_places?.configured ?? false;

  const launch = () =>
    start.mutate(
      { state: city ? null : state || null, city: city.trim() || null, max_requests: Number(budget), pages: 1 },
      {
        onSuccess: (job) => toast(`Searching Google Maps in ${job.scope}`),
        onError: (error) => toast(error.message, "error"),
      },
    );

  return (
    <section className="card overflow-hidden">
      <div className="border-b border-border bg-gradient-to-br from-b2b-soft via-surface to-brand-soft p-5 sm:p-6">
        <span className="inline-flex items-center gap-1.5 rounded-full bg-b2b px-2.5 py-1 text-[11px] font-bold text-white dark:text-bg">
          <MapPin size={12} /> Google Maps · official API
        </span>
        <h2 className="mt-3 font-display text-xl font-extrabold">Find bigger buyers on Google Maps</h2>
        <p className="mt-1 max-w-xl text-sm text-muted">
          Searches for mithai, biscuit, namkeen, confectionery, beverage and food manufacturers, bakeries, caterers and sugar
          wholesalers in each city. Each result comes with its phone, website and number of Google reviews, which helps pick out
          the big buyers. Results are merged with leads you already have.
        </p>
      </div>
      {configured ? (
        <div className="grid gap-4 p-5 sm:grid-cols-[1fr_1fr_auto] sm:items-end sm:p-6">
          <label className="block">
            <span className="mb-1.5 block text-xs font-bold text-muted">City (optional)</span>
            <input className="field" placeholder="e.g. Lucknow, Uttar Pradesh" value={city} onChange={(e) => setCity(e.target.value)} />
          </label>
          <label className="block">
            <span className="mb-1.5 block text-xs font-bold text-muted">or a whole state</span>
            <select className="field" value={state} disabled={Boolean(city)} onChange={(e) => setState(e.target.value)}>
              <option value="">All India (main cities)</option>
              {states.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </label>
          <div className="flex items-end gap-2">
            <label className="block">
              <span className="mb-1.5 block text-xs font-bold text-muted">Searches</span>
              <select className="field" value={budget} onChange={(e) => setBudget(e.target.value)}>
                {["20", "100", "300", "1000"].map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
            </label>
            <button type="button" className="btn-primary h-11 px-5" disabled={start.isPending || busy} onClick={launch}>
              {start.isPending ? <Loader2 size={16} className="animate-spin" /> : <MapPin size={16} />}
              {busy ? "A job is running" : "Search"}
            </button>
          </div>
        </div>
      ) : (
        <div className="space-y-2 p-5 text-sm text-muted sm:p-6">
          <p className="font-semibold text-fg">Not connected yet. To switch it on (about 5 minutes, once):</p>
          <ol className="list-decimal space-y-1 pl-5">
            <li>
              Open <b>console.cloud.google.com</b>, create a project and turn on billing (Google gives a free monthly
              allowance; after that, searches are billed).
            </li>
            <li>Turn on <b>Places API (New)</b> under APIs &amp; Services, then create an <b>API key</b>.</li>
            <li>
              Add the line <code className="rounded bg-surface-2 px-1">GOOGLE_PLACES_API_KEY=your-key</code> to the{" "}
              <code className="rounded bg-surface-2 px-1">.env</code> file, then restart the dashboard.
            </li>
          </ol>
        </div>
      )}
    </section>
  );
}

const DEFAULT_SOURCES = ["IndiaMART", "JustDial", "TradeIndia", "Trade fair", "Company registry", "Distributor", "Other"];

/** Upload a CSV / Excel lead list from any platform you have access to. */
export function ImportListCard() {
  const toast = useToast();
  const status = useOutreachStatus();
  const importList = useImportList();
  const input = useRef<HTMLInputElement>(null);
  const [source, setSource] = useState("IndiaMART");
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const sources = status.data?.import_sources ?? DEFAULT_SOURCES;

  const upload = () => {
    if (!file) return toast("Choose a .csv or .xlsx file first", "error");
    let createdBy = "";
    try {
      createdBy = localStorage.getItem("dg-logged-by") ?? "";
    } catch {
      /* private mode */
    }
    importList.mutate(
      { file, source, createdBy },
      {
        onSuccess: (r) => {
          setResult(r);
          toast(`Imported ${formatNumber(r.new)} new leads, updated ${formatNumber(r.merged)}`);
        },
        onError: (error) => toast(error.message, "error"),
      },
    );
  };

  return (
    <section className="card overflow-hidden">
      <div className="border-b border-border bg-gradient-to-br from-hot-soft via-surface to-b2b-soft p-5 sm:p-6">
        <span className="inline-flex items-center gap-1.5 rounded-full bg-hot px-2.5 py-1 text-[11px] font-bold text-white">
          <FileUp size={12} /> IndiaMART · JustDial · TradeIndia · trade fairs
        </span>
        <h2 className="mt-3 font-display text-xl font-extrabold">Import a lead list</h2>
        <p className="mt-1 max-w-xl text-sm text-muted">
          Upload a CSV or Excel file. Typical sources: an export from your IndiaMART or TradeIndia seller panel, leads from a
          JustDial advertiser account, an exhibitor list from a food or bakery trade fair, or a distributor&apos;s customer list.
          Columns such as Company Name, Contact Person, Designation, Mobile, Email, City and State are recognised automatically.
          Every row is scored, and matching phone numbers or emails are merged with leads you already have.
        </p>
      </div>
      <div className="grid gap-4 p-5 sm:grid-cols-[1fr_1fr_auto] sm:items-end sm:p-6">
        <label className="block">
          <span className="mb-1.5 block text-xs font-bold text-muted">Where the list is from</span>
          <select className="field" value={source} onChange={(e) => setSource(e.target.value)}>
            {sources.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
        <div>
          <span className="mb-1.5 block text-xs font-bold text-muted">File</span>
          <input
            ref={input}
            type="file"
            accept=".csv,.xlsx,.xlsm,.txt"
            className="hidden"
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null);
              setResult(null);
            }}
          />
          <button type="button" className="btn-ghost h-11 w-full justify-start truncate" onClick={() => input.current?.click()}>
            <Upload size={15} /> {file ? file.name : "Choose CSV / Excel…"}
          </button>
        </div>
        <button type="button" className="btn-primary h-11 px-5" disabled={!file || importList.isPending} onClick={upload}>
          {importList.isPending ? <Loader2 size={16} className="animate-spin" /> : <FileUp size={16} />}
          Import
        </button>
      </div>
      {result && (
        <p className="border-t border-border px-5 py-3 text-sm text-muted sm:px-6">
          <b className="text-fg">{formatNumber(result.new)}</b> new · <b className="text-fg">{formatNumber(result.merged)}</b>{" "}
          updated · {formatNumber(result.skipped)} skipped (no name or contact) · {formatNumber(result.hot)} hot ·{" "}
          {formatNumber(result.ingredient_users)} ingredient users. Columns used: {result.columns.join(", ")}.
        </p>
      )}
    </section>
  );
}
