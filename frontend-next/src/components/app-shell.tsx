"use client";

import {
  Building2,
  Contact,
  Compass,
  Download,
  Filter,
  Globe2,
  Flame,
  LayoutDashboard,
  BriefcaseBusiness,
  Inbox,
  LayoutTemplate,
  LogOut,
  Menu,
  Moon,
  Store,
  Sun,
  Users,
  Wheat,
  Crown,
  UserSearch,
  MapPin,
  Building,
  ShoppingBag,
  Share2,
  Trash2,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { apiUrl, downloadFile, useFacets, useHealth, usePersonas, usePortfolio } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { useToast } from "./toast";
import { cn } from "./ui";

interface NavItem {
  href: string;
  label: string;
  icon: typeof Users;
  match: (path: string, params: URLSearchParams) => boolean;
  badge?: "hot" | "followups";
}

const isLeads = (p: string) => p.startsWith("/leads");

const NAV: NavItem[] = [
  { href: "/", label: "Overview", icon: LayoutDashboard, match: (p) => p === "/" },
  { href: "/social/", label: "Delight Social Studio", icon: Share2, match: (p) => p.startsWith("/social") },
  { href: "/personas/", label: "Personas", icon: Contact, match: (p) => p.startsWith("/personas") },
  { href: "/portfolio/", label: "Portfolio", icon: BriefcaseBusiness, match: (p) => p.startsWith("/portfolio"), badge: "followups" },
  { href: "/funnel/", label: "Customer funnel", icon: Filter, match: (p) => p.startsWith("/funnel") },
  {
    href: "/leads/?next_step=reply&stage=all&show=all&sort=priority",
    label: "Replies waiting",
    icon: Inbox,
    match: (p, q) => isLeads(p) && q.get("next_step") === "reply",
  },
  { href: "/website/", label: "Website & search", icon: Globe2, match: (p) => p.startsWith("/website") },
  { href: "/people/", label: "Decision makers", icon: UserSearch, match: (p) => p.startsWith("/people") },
  {
    href: "/leads/?source=google&show=all&sort=priority",
    label: "Google Maps leads",
    icon: MapPin,
    match: (p, q) => isLeads(p) && q.get("source") === "google",
  },
  {
    href: "/leads/?source=justdial&show=all&sort=recent",
    label: "JustDial leads",
    icon: Building,
    match: (p, q) => isLeads(p) && q.get("source") === "justdial",
  },
  {
    href: "/leads/?source=website&show=all&sort=recent",
    label: "Website & Shopify leads",
    icon: ShoppingBag,
    match: (p, q) => isLeads(p) && q.get("source") === "website",
  },
  {
    href: "/leads/?removed=1&show=all&sort=recent",
    label: "Removed leads",
    icon: Trash2,
    match: (p, q) => isLeads(p) && q.get("removed") === "1",
  },
  {
    href: "/leads/",
    label: "Leads",
    icon: Users,
    match: (p, q) => isLeads(p) && !q.get("segment") && q.get("tier") !== "HIGH" && q.get("origin") !== "inbound" && q.get("ingredient") !== "1" && !q.get("quality") && q.get("big") !== "1" && !q.get("source") && q.get("removed") !== "1" && !q.get("mailbox") && !q.get("persona") && !q.get("next_step"),
  },
  {
    href: "/leads/?tier=HIGH",
    label: "Hot leads",
    icon: Flame,
    match: (p, q) => isLeads(p) && q.get("tier") === "HIGH" && !q.get("segment") && !q.get("persona"),
    badge: "hot",
  },
  { href: "/leads/?segment=B2B", label: "B2B leads", icon: Building2, match: (p, q) => isLeads(p) && q.get("segment") === "B2B" },
  { href: "/leads/?segment=B2C", label: "B2C leads", icon: Store, match: (p, q) => isLeads(p) && q.get("segment") === "B2C" },
  {
    href: "/leads/?origin=inbound&sort=recent",
    label: "Inbound enquiries",
    icon: Inbox,
    match: (p, q) => isLeads(p) && q.get("origin") === "inbound",
  },
  {
    href: "/leads/?quality=best&sort=reply",
    label: "Best reply chance",
    icon: Flame,
    match: (p, q) => isLeads(p) && q.get("quality") === "best",
  },
  {
    href: "/leads/?big=1&sort=big",
    label: "Big buyers",
    icon: Crown,
    match: (p, q) => isLeads(p) && q.get("big") === "1",
  },
  {
    href: "/leads/?ingredient=1&sort=fit",
    label: "Ingredient users",
    icon: Wheat,
    match: (p, q) => isLeads(p) && q.get("ingredient") === "1",
  },
  { href: "/templates/", label: "Message templates", icon: LayoutTemplate, match: (p) => p.startsWith("/templates") },
  { href: "/discovery/", label: "Lead discovery", icon: Compass, match: (p) => p.startsWith("/discovery") },
];

/** One sidebar entry per Communication Kit persona (Start here first), with its banner. */
function PersonaNav({ pathname, params, onNavigate }: { pathname: string; params: URLSearchParams; onNavigate?: () => void }) {
  const personas = usePersonas();
  const rank = { "Start here": 0, Later: 1, Caution: 2 } as Record<string, number>;
  const items = [...(personas.data?.items ?? [])].sort(
    (a, b) => (rank[a.priority] ?? 3) - (rank[b.priority] ?? 3) || (b.stats?.total ?? 0) - (a.stats?.total ?? 0),
  );
  if (!items.length) return null;
  return (
    <div className="mt-4">
      <p className="px-3 pb-1 text-[10.5px] font-bold tracking-wider text-muted uppercase">Persona categories</p>
      {items.map((p) => {
        const active = isLeads(pathname) && params.get("persona") === p.key;
        return (
          <Link
            key={p.key}
            href={`/leads/?persona=${p.key}&show=all`}
            onClick={onNavigate}
            aria-current={active ? "page" : undefined}
            title={p.headline}
            className={cn(
              "flex items-center gap-2.5 rounded-xl px-3 py-1.5 text-[13px] font-medium transition",
              active ? "bg-brand-soft text-brand" : "text-muted hover:bg-surface-2 hover:text-fg",
              !p.stats?.total && "opacity-50",
            )}
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={apiUrl(`/outreach/banner/${p.key}`)} alt="" loading="lazy" className="h-5 w-7 shrink-0 rounded object-cover" />
            <span className="flex-1 truncate">
              {p.label}
              {p.priority === "Start here" && <span className="ml-1 text-brand">★</span>}
            </span>
            <span className="text-[10px] tabular-nums" title="Still to approach">
              {formatNumber(p.stats?.to_approach ?? 0)}
            </span>
          </Link>
        );
      })}
    </div>
  );
}

/** Shown on the hosted (internet) address, where the dashboard has a login. */
function LogoutButton() {
  const [hosted, setHosted] = useState(false);
  useEffect(() => setHosted(!["localhost", "127.0.0.1"].includes(window.location.hostname)), []);
  if (!hosted) return null;
  return (
    <a href="/logout" className="btn-icon" aria-label="Log out" title="Log out">
      <LogOut size={16} />
    </a>
  );
}

function ThemeToggle() {
  const [dark, setDark] = useState(false);
  useEffect(() => setDark(document.documentElement.classList.contains("dark")), []);

  const toggle = () => {
    const next = !dark;
    setDark(next);
    document.documentElement.classList.toggle("dark", next);
    try {
      localStorage.setItem("dg-theme", next ? "dark" : "light");
    } catch {
      /* storage unavailable */
    }
  };

  return (
    <button type="button" onClick={toggle} className="btn-icon" aria-label={dark ? "Switch to light mode" : "Switch to dark mode"}>
      {dark ? <Sun size={16} /> : <Moon size={16} />}
    </button>
  );
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const params = useSearchParams();
  const health = useHealth();
  const facets = useFacets({ reachable: "true" });
  const toast = useToast();
  const portfolio = usePortfolio();
  const hot = facets.data ? facets.data.segments.B2B.high_fit + facets.data.segments.B2C.high_fit : null;
  const due = portfolio.data ? portfolio.data.overdue_follow_ups + portfolio.data.due_today : 0;

  const exportAll = async (kind: "csv" | "xlsx") => {
    try {
      await downloadFile(`/leads/export.${kind}`, `dhampur_green_leads.${kind}`);
      toast(`Exported all leads (${kind.toUpperCase()})`);
    } catch (error) {
      toast(error instanceof Error ? error.message : "Export failed", "error");
    }
  };

  return (
    <div className="flex h-full flex-col gap-6 p-4">
      <div className="flex items-center gap-3 px-2 pt-2">
        <div className="grid size-10 place-items-center rounded-xl bg-brand font-display text-sm font-extrabold text-white dark:text-bg">DG</div>
        <div>
          <strong className="block font-display text-[15px] leading-tight">Dhampur Green</strong>
          <span className="text-[10px] font-bold tracking-[0.18em] text-muted">LEAD INTELLIGENCE</span>
        </div>
      </div>

      <nav className="flex flex-col gap-0.5" aria-label="Main">
        {NAV.map((item) => {
          const active = item.match(pathname, params);
          const Icon = item.icon;
          return (
            <Link
              key={item.label}
              href={item.href}
              onClick={onNavigate}
              aria-current={active ? "page" : undefined}
              className={cn(
                "group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition",
                active ? "bg-brand-soft text-brand" : "text-muted hover:bg-surface-2 hover:text-fg",
              )}
            >
              <Icon size={18} className={cn(item.badge === "hot" && "text-hot")} />
              <span className="flex-1">{item.label}</span>
              {item.badge === "hot" && hot !== null && (
                <span className="rounded-full bg-hot px-2 py-0.5 text-[10px] font-bold text-white">{formatNumber(hot)}</span>
              )}
              {item.badge === "followups" && due > 0 && (
                <span className="rounded-full bg-warm px-2 py-0.5 text-[10px] font-bold text-black" title="Follow-ups due today or overdue">
                  {formatNumber(due)} due
                </span>
              )}
            </Link>
          );
        })}
        <PersonaNav pathname={pathname} params={params} onNavigate={onNavigate} />
      </nav>

      <div className="flex flex-col gap-0.5">
        <span className="px-3 pb-1 text-[10px] font-bold tracking-[0.16em] text-muted">EXPORT</span>
        {(["csv", "xlsx"] as const).map((kind) => (
          <button
            key={kind}
            type="button"
            onClick={() => void exportAll(kind)}
            className="flex items-center gap-3 rounded-xl px-3 py-2 text-sm text-muted transition hover:bg-surface-2 hover:text-fg"
          >
            <Download size={16} /> All leads ({kind === "csv" ? "CSV" : "Excel"})
          </button>
        ))}
      </div>

      <div className="mt-auto flex items-center justify-between rounded-xl border border-border px-3 py-2.5">
        <span className="flex items-center gap-2 text-xs font-semibold">
          <span
            className={cn(
              "size-2 rounded-full",
              health.isPending ? "bg-warm" : health.isSuccess ? "bg-emerald-500 shadow-[0_0_0_3px] shadow-emerald-500/20" : "bg-red-500",
            )}
          />
          {health.isPending ? "Connecting…" : health.isSuccess ? "API connected" : "API offline"}
        </span>
        <ThemeToggle />
        <LogoutButton />
      </div>
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  const pathname = usePathname();
  useEffect(() => setOpen(false), [pathname]);

  // Delight Foods Social Studio is a separate branded platform, not a section
  // inside the Dhampur Green lead dashboard.
  if (pathname.startsWith("/social")) return <>{children}</>;

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[260px_1fr]">
      <aside className="sticky top-0 hidden h-dvh border-r border-border bg-surface lg:block">
        <Sidebar />
      </aside>

      {/* Mobile top bar + drawer */}
      <header className="sticky top-0 z-30 flex items-center justify-between border-b border-border bg-surface/85 px-4 py-3 backdrop-blur lg:hidden">
        <div className="flex items-center gap-2">
          <div className="grid size-8 place-items-center rounded-lg bg-brand font-display text-xs font-extrabold text-white dark:text-bg">DG</div>
          <strong className="font-display text-sm">Dhampur Green</strong>
        </div>
        <button type="button" className="btn-icon" onClick={() => setOpen(true)} aria-label="Open menu">
          <Menu size={18} />
        </button>
      </header>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true">
          <button type="button" aria-label="Close menu" className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={() => setOpen(false)} />
          <aside className="animate-in absolute inset-y-0 left-0 w-72 border-r border-border bg-surface">
            <button type="button" className="btn-icon absolute right-3 top-3" onClick={() => setOpen(false)} aria-label="Close menu">
              <X size={16} />
            </button>
            <Sidebar onNavigate={() => setOpen(false)} />
          </aside>
        </div>
      )}

      <main className="mx-auto w-full max-w-[1600px] px-4 py-6 sm:px-6 lg:px-10 lg:py-9">{children}</main>
    </div>
  );
}
