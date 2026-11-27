"use client";

import { CheckCircle2, ExternalLink, FlaskConical, KeyRound, Loader2, MailCheck, Unplug } from "lucide-react";
import { useState } from "react";
import { useGmailConnection, useOutreachStatus } from "@/lib/api";
import { useToast } from "./toast";

/**
 * Connect the care@dhampurgreen.com Gmail account so every email (single and
 * "Email all") is sent through Gmail and lands in its Sent folder.
 */
export function GmailConnect() {
  const toast = useToast();
  const status = useOutreachStatus();
  const { connect, disconnect, test } = useGmailConnection();
  const [username, setUsername] = useState("care@dhampurgreen.com");
  const [password, setPassword] = useState("");
  const email = status.data?.email;
  const live = email?.mode === "smtp" && email.ready;

  if (!email) return <div id="gmail" className="skeleton h-24 rounded-2xl" />;

  if (live) {
    return (
      <section id="gmail" className="card flex flex-wrap items-center justify-between gap-3 border-brand/40 bg-brand-soft p-4">
        <div className="flex items-center gap-3">
          <span className="grid size-10 place-items-center rounded-xl bg-brand text-white dark:text-bg">
            <CheckCircle2 size={20} />
          </span>
          <div>
            <h2 className="font-display text-base font-bold">Gmail connected · {email.from}</h2>
            <p className="text-xs text-muted">
              Every email — single or “Email all” — is sent from this Gmail account, appears in its Sent folder, and moves the lead to Approached.
            </p>
          </div>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            className="btn-ghost h-9"
            disabled={test.isPending}
            onClick={() =>
              test.mutate(null, {
                onSuccess: (r) => toast(`${r.message} — check the inbox and Sent folder`),
                onError: (e) => toast(e.message, "error"),
              })
            }
          >
            {test.isPending ? <Loader2 size={14} className="animate-spin" /> : <MailCheck size={14} />} Send me a test email
          </button>
          <button
            type="button"
            className="btn-ghost h-9"
            onClick={() => disconnect.mutate(undefined, { onSuccess: () => toast("Disconnected — back to test mode") })}
          >
            <Unplug size={14} /> Disconnect
          </button>
        </div>
      </section>
    );
  }

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    connect.mutate(
      { username, password },
      {
        onSuccess: (s) => {
          setPassword("");
          toast(`Gmail connected — emails will be sent from ${s.from}`);
        },
        onError: (e) => toast(e.message, "error"),
      },
    );
  };

  return (
    <section id="gmail" className="card border-warm/50 p-5">
      <div className="flex items-start gap-3">
        <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-warm-soft">
          <FlaskConical size={20} />
        </span>
        <div className="min-w-0 flex-1">
          <h2 className="font-display text-base font-bold">Connect Gmail to send real emails</h2>
          <p className="text-xs text-muted">
            Right now emails are only saved as test files. Connect the care@dhampurgreen.com Gmail account to send every email through Gmail and count
            each delivered email as Approached.
          </p>

          <ol className="mt-3 list-decimal space-y-1 pl-5 text-xs text-muted">
            <li>Sign in to Google with care@dhampurgreen.com and turn on 2-Step Verification.</li>
            <li>
              Open{" "}
              <a href="https://myaccount.google.com/apppasswords" target="_blank" rel="noopener" className="inline-flex items-center gap-0.5 font-semibold text-brand hover:underline">
                App passwords <ExternalLink size={11} />
              </a>
              , create one named “Dhampur leads” and copy the 16-letter code.
            </li>
            <li>Paste it below. It is checked with Gmail first and stored only on this computer (.env file).</li>
          </ol>

          <form onSubmit={submit} className="mt-4 grid gap-2 sm:grid-cols-[1fr_1fr_auto]">
            <label className="block">
              <span className="sr-only">Gmail address</span>
              <input className="field" type="email" value={username} onChange={(e) => setUsername(e.target.value)} placeholder="care@dhampurgreen.com" required />
            </label>
            <label className="relative block">
              <span className="sr-only">App password</span>
              <KeyRound size={15} className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-muted" />
              <input
                className="field pl-9 tracking-wider"
                type="password"
                autoComplete="off"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="xxxx xxxx xxxx xxxx"
                required
              />
            </label>
            <button type="submit" className="btn-primary" disabled={connect.isPending || !password.trim()}>
              {connect.isPending ? <Loader2 size={15} className="animate-spin" /> : <CheckCircle2 size={15} />} Connect Gmail
            </button>
          </form>
          <p className="mt-2 text-[11px] text-muted">
            Google Workspace: if “App passwords” is missing, the Workspace admin needs to allow 2-Step Verification and app passwords for this user.
          </p>
        </div>
      </div>
    </section>
  );
}
