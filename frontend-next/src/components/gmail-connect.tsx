"use client";

import { CheckCircle2, ExternalLink, KeyRound, Loader2, Mail, MailCheck, Plus, Repeat, Unplug } from "lucide-react";
import { useState } from "react";
import { type MailboxStatus, useEmailAccounts, useGmailConnection } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { useToast } from "./toast";
import { cn } from "./ui";


/** One sending mailbox: connect with a Gmail App Password, test, disconnect. */
function MailboxCard({ box, dailyLimit }: { box: MailboxStatus; dailyLimit: number }) {
  const toast = useToast();
  const { connect, disconnect, test } = useGmailConnection();
  const [username, setUsername] = useState(box.address);
  const [password, setPassword] = useState("");
  const [replacing, setReplacing] = useState(false);
  const empty = !box.address && !box.connected;
  const showForm = !box.ready || replacing;
  const used = Math.min(100, Math.round((100 * box.sent_last_24h) / Math.max(1, dailyLimit)));

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    connect.mutate(
      { username, password, account: box.account },
      {
        onSuccess: (s) => {
          setPassword("");
          setReplacing(false);
          toast(`${box.label} connected: emails can now be sent from ${s.from}`);
        },
        onError: (e) => toast(e.message, "error"),
      },
    );
  };

  return (
    <article className={cn("card flex flex-col p-4", box.ready ? "border-brand/40" : "border-warm/50")}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="flex items-center gap-1.5 font-display text-sm font-bold">
            <Mail size={15} className="text-brand" /> {box.label}
            {box.account === "care" && <span className="text-[11px] font-normal text-muted">· main</span>}
          </h3>
          <p className="truncate text-sm font-semibold">{box.address || "Empty slot"}</p>
          <p className="text-[11px] text-muted">
            {empty ? "Add any Gmail / Google Workspace address to send more emails per day." : "Used by Email all (one mailbox, every mailbox, or split)."}
          </p>
        </div>
        <span
          className={cn(
            "inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-bold",
            box.ready ? "bg-brand text-white dark:text-bg" : "bg-warm-soft text-fg",
          )}
        >
          {box.ready ? <CheckCircle2 size={11} /> : empty ? <Plus size={11} /> : <KeyRound size={11} />}{" "}
          {box.ready ? "Connected" : empty ? "Empty" : "Not connected"}
        </span>
      </div>

      {!showForm ? (
        <>
          <div className="mt-3">
            <div className="flex justify-between text-[11px] text-muted">
              <span>Sent today</span>
              <span className="tabular-nums">
                {formatNumber(box.sent_last_24h)} / {formatNumber(dailyLimit)} · {formatNumber(box.remaining_today)} left
              </span>
            </div>
            <div className="mt-1 h-1.5 rounded-full bg-surface-2">
              <div className={cn("h-full rounded-full", used > 90 ? "bg-hot" : "bg-brand")} style={{ width: `${used}%` }} />
            </div>
          </div>
          <div className="mt-auto flex flex-wrap gap-2 pt-3">
            <button
              type="button"
              className="btn-ghost h-8 text-xs"
              disabled={test.isPending}
              onClick={() =>
                test.mutate(
                  { to: null, account: box.account },
                  { onSuccess: (r) => toast(`${r.message}: check the inbox`), onError: (e) => toast(e.message, "error") },
                )
              }
            >
              {test.isPending ? <Loader2 size={13} className="animate-spin" /> : <MailCheck size={13} />} Test email
            </button>
            <button
              type="button"
              className="btn-ghost h-8 text-xs"
              onClick={() => {
                setUsername("");
                setPassword("");
                setReplacing(true);
              }}
            >
              <Repeat size={13} /> Replace
            </button>
            <button
              type="button"
              className="btn-ghost h-8 text-xs"
              onClick={() => disconnect.mutate(box.account, { onSuccess: () => toast(`${box.label} disconnected`) })}
            >
              <Unplug size={13} /> Disconnect
            </button>
          </div>
        </>
      ) : (
        <form onSubmit={submit} className="mt-3 space-y-2">
          {replacing && (
            <p className="rounded-lg bg-warm-soft px-2 py-1.5 text-[11px]">
              Replacing {box.address}: enter the new address and its App Password. {box.address} keeps working until the new one connects.
            </p>
          )}
          <input
            className="field"
            type="email"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            placeholder="name@dhampurgreen.com"
            required
            aria-label="Gmail address"
          />
          <div className="relative">
            <KeyRound size={14} className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-muted" />
            <input
              className="field pl-9 tracking-wider"
              type="password"
              autoComplete="off"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="16-letter App Password"
              aria-label="App password"
              required
            />
          </div>
          {(() => {
            const letters = password.replace(/\s/g, "");
            const valid = /^[A-Za-z]{16}$/.test(letters);
            if (!letters) return null;
            return (
              <p className={cn("text-[11px]", valid ? "text-brand" : "text-hot")}>
                {valid
                  ? "✓ Looks like an App Password (16 letters)"
                  : `${letters.length} characters: this looks like the normal Google password. Paste the 16-letter App Password instead.`}
              </p>
            );
          })()}
          <button
            type="submit"
            className="btn-primary w-full justify-center"
            disabled={connect.isPending || !/^[A-Za-z]{16}$/.test(password.replace(/\s/g, ""))}
          >
            {connect.isPending ? <Loader2 size={15} className="animate-spin" /> : <CheckCircle2 size={15} />} Connect {box.label}
          </button>
          <a
            href={`https://myaccount.google.com/apppasswords${username || box.address ? `?authuser=${encodeURIComponent(username || box.address)}` : ""}`}
            target="_blank"
            rel="noopener"
            className="btn-ghost w-full justify-center text-xs"
          >
            <KeyRound size={13} /> Get the App Password{username || box.address ? ` for ${username || box.address}` : ""}
            <ExternalLink size={11} />
          </a>
          {replacing && (
            <button type="button" className="btn-ghost w-full justify-center text-xs" onClick={() => setReplacing(false)}>
              Cancel
            </button>
          )}
          <ol className="list-decimal space-y-0.5 pl-4 text-[11px] text-muted">
            <li>The button opens Google{username || box.address ? ` as ${username || box.address}` : ""}. Sign in with that mailbox if asked.</li>
            <li>If Google asks, turn on 2-Step Verification first (Security page).</li>
            <li>Type “Dhampur leads”, click Create, and copy the 16-letter code shown in the yellow box.</li>
            <li>Paste that code above (spaces are fine) and click Connect.</li>
          </ol>
        </form>
      )}
    </article>
  );
}

/**
 * The three Dhampur Green sending mailboxes. "Email all" can send from any one
 * of them, or split the list across all connected mailboxes (same rules, no
 * lead emailed twice, follow-ups from the mailbox that sent the first email).
 */
export function GmailConnect() {
  const accounts = useEmailAccounts();
  const data = accounts.data;
  if (!data) return <div id="gmail" className="skeleton h-48 rounded-2xl" />;
  const connected = data.accounts.filter((a) => a.ready).length;

  return (
    <section id="gmail" className="space-y-3">
      <div>
        <h2 className="font-display text-base font-bold">Sending mailboxes · {connected} connected</h2>
        <p className="text-xs text-muted">
          Each mailbox can send about {formatNumber(data.daily_limit)} emails a day ({formatNumber(data.daily_limit * Math.max(1, connected))}{" "}
          a day with {connected} connected). Use <b>Replace</b> to swap an address, or an empty slot to add one. To connect one: sign in to Google as that address, turn on 2-Step
          Verification, open{" "}
          <a href="https://myaccount.google.com/apppasswords" target="_blank" rel="noopener" className="inline-flex items-center gap-0.5 font-semibold text-brand hover:underline">
            App passwords <ExternalLink size={11} />
          </a>
          , create one named “Dhampur leads” and paste the 16-letter code here. It is checked with Gmail first and stored only on this
          computer.
        </p>
      </div>
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {data.accounts.map((box) => (
          <MailboxCard key={box.account} box={box} dailyLimit={data.daily_limit} />
        ))}
      </div>
    </section>
  );
}
