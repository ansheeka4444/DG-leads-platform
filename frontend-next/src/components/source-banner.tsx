"use client";

import { Building, Globe2, MapPin, ShoppingBag, Users } from "lucide-react";
import Link from "next/link";

const SOURCES: Record<string, { title: string; icon: typeof MapPin; body: React.ReactNode; action?: [string, string] }> = {
  google: {
    title: "Google Maps leads",
    icon: MapPin,
    body: (
      <>
        Businesses found on Google Maps through Google&apos;s official Places API: mithai, biscuit, namkeen and beverage
        makers, bakeries, caterers and sugar wholesalers, each with phone, website and Google review count. Connect the
        Google key once on Lead discovery, then search any city or state.
      </>
    ),
    action: ["/discovery/", "Search Google Maps"],
  },
  justdial: {
    title: "JustDial leads",
    icon: Building,
    body: (
      <>
        Enquiries you receive as a JustDial advertiser. In your JustDial business panel, export the leads (Excel), then use{" "}
        <b>Import a lead list</b> on Lead discovery with source &quot;JustDial&quot;. They are scored, de-duplicated and land
        here. JustDial listings are not scraped: that breaks JustDial&apos;s terms, and messaging people who never asked puts
        the Dhampur Green WhatsApp number at risk of a ban.
      </>
    ),
    action: ["/discovery/", "Import JustDial export"],
  },
  website: {
    title: "Website & Shopify leads",
    icon: ShoppingBag,
    body: (
      <>
        People who left their details on dhampurgreen.com: contact-form enquiries are pulled from the mailbox every 15
        minutes (buyers only), and Shopify customers can be added from Shopify admin → Customers → <b>Export</b> → Import a
        lead list with source &quot;Shopify customers&quot;. Anonymous visitors from Google search are counted on the
        Website &amp; search page; Google does not reveal who they are.
      </>
    ),
    action: ["/discovery/", "Import Shopify customers"],
  },
  rocketreach: {
    title: "Companies with decision makers (RocketReach)",
    icon: Users,
    body: <>Big buyers where RocketReach found the owner, director or purchase head. See every person on the Decision makers page.</>,
    action: ["/people/", "Open Decision makers"],
  },
  imported: {
    title: "Imported lists",
    icon: Globe2,
    body: <>Leads from uploaded CSV / Excel lists: IndiaMART, TradeIndia, JustDial, trade fairs, Shopify customers.</>,
    action: ["/discovery/", "Import a list"],
  },
};

export const SOURCE_LABELS: Record<string, string> = Object.fromEntries(
  Object.entries(SOURCES).map(([k, v]) => [k, v.title]),
);

export function SourceBanner({ source, total }: { source: string; total: number }) {
  const meta = SOURCES[source];
  if (!meta) return null;
  const Icon = meta.icon;
  return (
    <section className="card mb-4 flex flex-wrap items-start justify-between gap-3 p-4">
      <div className="flex max-w-3xl gap-3">
        <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-brand-soft text-brand">
          <Icon size={18} />
        </span>
        <div>
          <h2 className="font-display text-base font-bold">
            {meta.title} <span className="font-normal text-muted">· {total.toLocaleString("en-IN")}</span>
          </h2>
          <p className="mt-0.5 text-sm text-muted">{meta.body}</p>
        </div>
      </div>
      {meta.action && (
        <Link href={meta.action[0]} className="btn-primary">
          {meta.action[1]}
        </Link>
      )}
    </section>
  );
}
