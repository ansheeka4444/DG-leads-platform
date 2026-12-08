export type Segment = "B2B" | "B2C";
export type Tier = "HIGH" | "MEDIUM" | "LOW";
export type SortOrder = "persona" | "fit" | "priority" | "reply" | "big" | "reach" | "followup" | "contacted" | "score" | "recent" | "name";
export type Stage = "TO_APPROACH" | "APPROACHED" | "REVERTED";
export type Outcome = "INTERESTED" | "FOLLOW_UP" | "NOT_INTERESTED" | "CONVERTED";
export type Channel = "CALL" | "EMAIL" | "WHATSAPP" | "SOCIAL" | "VISIT" | "MEETING" | "OTHER";
export type CampaignChannel = "email" | "whatsapp";
export type ActivityType = "APPROACH" | "RESPONSE" | "NOTE";
export type ReachChannel = "phone" | "whatsapp" | "email" | "decision_maker" | "website" | "social";

export interface Lead {
  id: number;
  business_name: string | null;
  city: string | null;
  city_name: string;
  state_name: string;
  segment: Segment;
  /** Business type used to pick the outreach template */
  audience: string;
  audience_label: string;
  category: string | null;
  address: string | null;
  phone: string | null;
  email: string | null;
  website: string | null;
  source_name: string | null;
  source_url: string | null;
  osm_id: string | null;
  latitude: number | null;
  longitude: number | null;
  score: number | null;
  confidence: string | null;
  buyer_fit_score: number | null;
  buyer_fit_tier: Tier | null;
  buyer_fit_keywords: string[];
  buyer_fit_reasons: string[];
  updated_at: string | null;
  outreach_status: Stage;
  outreach_outcome: Outcome | null;
  contact_person: string | null;
  designation: string | null;
  contact_phone: string | null;
  contact_email: string | null;
  last_channel: Channel | null;
  approach_count: number;
  last_contacted_at: string | null;
  responded_at: string | null;
  next_follow_up: string | null;
  reach_score: number;
  reach_channels: ReachChannel[];
  /** wa.me digits when the phone is a valid mobile, else "" */
  whatsapp_number: string;
  social_links: string[];
  consent_status?: string;
  /** Makes products with sugar / jaggery (uses Dhampur Green as an ingredient) */
  ingredient_user?: boolean;
  /** Reply chance A (best) to D, see lead_engine/lead_quality.py */
  quality_grade?: "A" | "B" | "C" | "D" | null;
  quality_score?: number | null;
  quality_reasons?: string[];
  /** Consumer persona the business serves (Communication Kit), see lead_engine/personas.py */
  persona?: string | null;
  /** Sugar-based products named on the lead's own website ("dhampur" = mentions Dhampur) */
  web_signals?: string[];
  /** Leads sharing this brand name (chain size) */
  branch_count?: number;
  /** 0-100: how big a buyer this is (chain, company, factory, popularity) */
  size_score?: number;
  size_reasons?: string[];
  big_buyer?: boolean;
  /** Sending mailbox that emailed this lead: care / horeca / horeca2 / mailbox4 / mailbox5 */
  emailed_by?: string | null;
  archived?: number;
  archived_reason?: string | null;
  /** Google Maps popularity */
  review_count?: number;
  rating?: number | null;
}

export interface OutreachState {
  lead_id: number;
  status: Stage;
  outcome?: Outcome | null;
  contact_person?: string | null;
  designation?: string | null;
  contact_phone?: string | null;
  contact_email?: string | null;
  last_channel?: Channel | null;
  approach_count: number;
  approached_at?: string | null;
  last_contacted_at?: string | null;
  responded_at?: string | null;
  next_follow_up?: string | null;
}

export interface Activity {
  id: number;
  lead_id: number;
  activity_type: ActivityType;
  channel: Channel | null;
  outcome: Outcome | null;
  notes: string | null;
  created_by: string | null;
  created_at: string;
}

export interface ActivityWithLead extends Activity {
  business_name: string | null;
  city_name: string;
  state_name: string;
  category: string | null;
}

export interface FollowUp {
  lead_id: number;
  next_follow_up: string;
  status: Stage;
  outcome: Outcome | null;
  contact_person: string | null;
  designation: string | null;
  business_name: string | null;
  city_name: string;
  state_name: string;
  category: string | null;
  phone: string | null;
  email: string | null;
}

export interface PortfolioSummary {
  /** Every approach made (follow-ups included) */
  approaches_total?: number;
  approaches_today?: number;
  emails_by_mailbox?: Array<{ mailbox: string; address: string; total: number; leads?: number; last_24h: number }>;
  total_leads: number;
  stages: Record<Stage, number>;
  outcomes: Record<Outcome, number>;
  by_segment: Record<Segment, Record<Stage, number>>;
  hot_by_stage: Record<Stage, number>;
  hot_reachable_to_approach: number;
  approachable_to_approach: number;
  unreachable_leads: number;
  response_rate: number;
  conversion_rate: number;
  channels: Array<{ channel: Channel; total: number }>;
  follow_ups: FollowUp[];
  overdue_follow_ups: number;
  due_today: number;
  recent_activity: ActivityWithLead[];
  timeline: Array<{ day: string; APPROACH: number; RESPONSE: number }>;
}

export interface Paginated<T> {
  total: number;
  limit: number;
  offset: number;
  items: T[];
}

export interface SegmentStats {
  total: number;
  with_contact: number;
  high_fit: number;
  medium_fit: number;
  with_whatsapp: number;
}

export interface FacetOption {
  name: string;
  total: number;
}

export interface LeadFacets {
  segments: Record<Segment, SegmentStats>;
  states: FacetOption[];
  cities: Array<FacetOption & { state: string }>;
  categories: Array<FacetOption & { segment: Segment }>;
  audiences: Array<FacetOption & { label: string }>;
  personas?: Array<FacetOption & { label: string; num: number; priority: string; cluster: string }>;
}

export interface ContactEvidence {
  id: number;
  contact_type: string;
  contact_value: string;
  status: string;
  source_url: string | null;
  source_type: string | null;
  context: string | null;
}

export interface DiscoveryJob {
  job_id: string;
  state: string | null;
  status: "PENDING" | "RUNNING" | "COMPLETED" | "FAILED" | "CANCELLED" | string;
  total_locations: number;
  processed_locations: number;
  skipped_locations: number;
  discovered_count: number;
  saved_count: number;
  evidence_count: number;
  failed_locations: string[];
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  updated_at: string;
}

export interface DiscoveryPlan {
  mode: "bulk" | "custom_location";
  states?: string[];
  state: string | null;
  total_batches: number;
  total_locations: number;
  batches: Array<{ batch_index: number; locations: string[] }>;
}

/** Filters understood by /leads, /leads/facets and the export endpoints. */
export interface LeadFilters {
  segment?: Segment | "";
  state?: string;
  city_name?: string;
  category?: string;
  search?: string;
  min_buyer_fit?: string;
  tier?: Tier | "";
  has_contact?: "true" | "";
  stage?: Stage | "";
  outcome?: Outcome | "";
  /** "true" = only leads we can reach somehow */
  reachable?: "true" | "";
  audience?: string;
  origin?: "inbound" | "discovered" | "";
  /** "true" = businesses that use sugar / jaggery as an ingredient */
  ingredient_user?: "true" | "";
  /** "true" = big buyers (chains, companies, factories, popular places) */
  big?: "true" | "";
  /** Lead source section: google, justdial, website, rocketreach, ... */
  source?: string;
  /** "true" = removed (archived) leads */
  archived?: "true" | "";
  /** Leads emailed from this mailbox */
  mailbox?: string;
  /** Reply chance: "best" = grade A + B */
  quality?: string;
  /** Consumer persona key, or "start_here" for the kit's six Start-here personas */
  persona?: string;
  /** Funnel next step: reply | call | email | first_call */
  next_step?: string;
}

export interface AudienceOption {
  key: string;
  label: string;
  short: string;
}

export interface MessageTemplate {
  audience: string;
  label: string;
  short: string;
  email_subject: string;
  email_body: string;
  whatsapp_body: string;
  customised: boolean;
  updated_at: string | null;
  has_custom_banner: boolean;
  kind?: "persona" | "audience";
  persona?: {
    num: number;
    cluster: string;
    priority: string;
    who: string;
    reach: string;
    headline: string;
    key_message: string;
    hero_products: string[];
    signature: string;
    watch_outs: string;
  };
}

export interface MessageDraft {
  lead_id: number;
  audience: string;
  audience_label: string;
  email_to: string;
  email_subject: string;
  email_body: string;
  whatsapp_body: string;
  whatsapp_number: string;
  banner_url: string;
}

export interface OutreachStatus {
  email: { mode: "mock" | "smtp"; ready: boolean; from: string; message: string };
  indiamart: {
    configured: boolean;
    sync_minutes: number;
    last_synced_until: string | null;
    last_result: { status: string; message: string; at: string; created?: number } | null;
  };
  webhook: { configured: boolean; path: string };
  default_banner_custom: boolean;
  audiences: AudienceOption[];
  inbound_sources: string[];
  google_places?: { configured: boolean; max_requests: number; queries: string[] };
  import_sources?: string[];
  /** Banner numbers WhatsApp messages are sent from */
  company?: {
    sender_name: string;
    company_email: string;
    company_phone: string;
    company_phone_2: string;
    whatsapp: string;
    whatsapp_link: string;
  };
}

export interface SentMessage {
  id: number;
  channel: string;
  audience: string | null;
  recipient: string | null;
  subject: string | null;
  status: "SENT" | "MOCK" | "FAILED" | string;
  error: string | null;
  created_by: string | null;
  created_at: string;
}

export interface ManualLeadInput {
  business_name?: string;
  contact_name?: string;
  phone?: string;
  email?: string;
  city?: string;
  state?: string;
  audience?: string;
  source: string;
  message?: string;
}

export interface CampaignPreview {
  channel: CampaignChannel;
  live: boolean;
  mode: string;
  ready: boolean;
  status_message: string;
  from: string;
  matching: number;
  will_send: number;
  /** WhatsApp: enquirers / customers without a recorded permission */
  permission_candidates?: number;
  /** Leads reached (with sender "each" one lead gets several emails) */
  will_reach?: number;
  /** Second emails to leads that did not reply to the first one */
  follow_ups?: number;
  /** Leads in this list that have any email address */
  with_email_total?: number;
  skipped: Record<string, number>;
  daily: { limit: number; sent_last_24h: number; remaining: number };
  interval_seconds: number;
  estimated_minutes: number;
  by_audience: Array<{ audience: string; label: string; count: number; subject: string }>;
  /** Email: how the list is split across the sending mailboxes */
  by_sender?: Array<{ account: string; address: string; count: number; remaining_today: number | null }>;
  sample: Array<{ lead_id: number; email: string; audience: string; business_name: string; city: string }>;
}

export type CampaignStatus = "QUEUED" | "RUNNING" | "CANCELLING" | "COMPLETED" | "CANCELLED" | "FAILED" | "INTERRUPTED";

export interface EmailCampaign {
  id: number;
  name: string;
  channel: CampaignChannel;
  live: boolean;
  filters: Record<string, unknown>;
  skip_already_emailed: boolean;
  mode: string;
  status: CampaignStatus;
  total: number;
  sent: number;
  failed: number;
  skipped: number;
  message: string | null;
  created_by: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

/* ---------------- funnel & traffic ---------------- */

export interface FunnelStep {
  key: string;
  label: string;
  hint: string;
  count: number;
  pct_of_previous: number;
  pct_of_top: number;
}

export interface FunnelBreakdown {
  label: string;
  key?: string;
  total: number;
  hot: number;
  reachable: number;
  contacted: number;
  replied: number;
  interested: number;
  converted: number;
  reply_rate: number;
  contact_rate: number;
}

export interface PersonaStats extends FunnelBreakdown {
  key: string;
  num: number;
  priority: "Start here" | "Later" | "Caution";
  cluster: string;
  headline: string;
  to_approach: number;
  to_approach_reachable: number;
  approached_by: Record<string, number>;
}

export interface PersonaInfo {
  key: string;
  num: number;
  label: string;
  cluster: string;
  priority: "Start here" | "Later" | "Caution";
  who: string;
  reach: string;
  headline: string;
  key_message: string;
  hero_products: string[];
  signature: string;
  watch_outs: string;
  stats: PersonaStats | null;
}

export interface NextStep {
  key: "reply" | "call" | "email" | "first_call";
  label: string;
  hint: string;
  count: number;
  href: string;
}

export interface FunnelLeak {
  key: string;
  label: string;
  count: number;
  action: string;
  href: string;
}

export type InflowDay = { day: string } & Record<string, number | string>;

export interface FunnelReport {
  days: number;
  funnel: FunnelStep[];
  contacted_all: number;
  contacted_unqualified: number;
  inflow: { series: string[]; days: InflowDay[] };
  activity: { day: string; APPROACH: number; RESPONSE: number }[];
  channels: { channel: string; approached: number; replied: number; interested: number; reply_rate: number }[];
  email: { sent: number; test_mode: number; failed: number; bounced: number; unsubscribed: number };
  by_source: FunnelBreakdown[];
  by_audience: FunnelBreakdown[];
  by_persona?: PersonaStats[];
  by_state: FunnelBreakdown[];
  leaks: FunnelLeak[];
  next_steps?: NextStep[];
  follow_up_days: number;
  next_follow_up: string | null;
  median_reply_days: number | null;
  replies: {
    enabled: boolean;
    mailbox: string;
    check_minutes: number;
    last_result: { status: string; message: string; at: string } | null;
  };
}

/* ---------------- website & search ---------------- */

export interface SearchQueryRow {
  query: string;
  clicks: number;
  impressions: number;
  ctr: number;
  position: number;
  product: string;
  branded: boolean;
  intent: boolean;
}

export interface WebsiteReport {
  channels: string[];
  status: {
    key: { client_email: string; project_id: string } | null;
    days: number;
    ga_connected: boolean;
    gsc_connected: boolean;
    errors: Record<string, string>;
    refreshed_at: string | null;
    measurement_id: string;
    website: string;
  };
  ga: null | {
    source: "api" | "upload";
    updated_at: string;
    totals: { sessions: number; users: number; key_events: number; purchases: number; revenue?: number; new_users?: number };
    daily: InflowDay[];
    channels: { channel: string; sessions: number; users: number; key_events: number; purchases: number }[];
    sources: { source: string; channel: string; sessions: number; users: number; key_events: number }[];
    ai_assistants: { assistant: string; sessions: number; users: number; key_events: number }[];
    pages: { page: string; sessions: number; key_events: number }[];
    cities: { city: string; region: string; users: number }[];
  };
  gsc: null | {
    source: "api" | "upload";
    updated_at: string;
    totals: { clicks: number; impressions: number; ctr: number };
    daily: { day: string; clicks: number; impressions: number }[];
    products: { product: string; impressions: number; clicks: number; queries: number; top_query: string; ctr: number }[];
    branded: { clicks: number; impressions: number };
    queries: SearchQueryRow[];
    intent_queries: SearchQueryRow[];
    pages: { page: string; clicks: number; impressions: number }[];
  };
}

export interface DecisionMaker {
  id: number;
  lead_id: number;
  name: string | null;
  title: string | null;
  employer: string | null;
  location: string | null;
  linkedin_url: string | null;
  rank: number;
  email: string | null;
  email_grade: string | null;
  emails_invalid: number;
  phone: string | null;
  looked_up_at: string | null;
}
