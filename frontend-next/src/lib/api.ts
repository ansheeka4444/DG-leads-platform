import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  DecisionMaker,
  WebsiteReport,
  FunnelReport,
  PersonaInfo,
  Activity,
  ActivityType,
  Channel,
  ContactEvidence,
  OutreachState,
  Outcome,
  PortfolioSummary,
  Stage,
  DiscoveryJob,
  DiscoveryPlan,
  Lead,
  LeadFacets,
  CampaignChannel,
  CampaignPreview,
  EmailCampaign,
  LeadFilters,
  ManualLeadInput,
  MessageDraft,
  MessageTemplate,
  OutreachStatus,
  SentMessage,
  Paginated,
  SortOrder,
} from "./types";

export const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "";

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

type Params = Record<string, string | number | boolean | null | undefined>;

export function toQuery(params: Params): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === null || value === undefined || value === "") continue;
    search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

export async function patchJSON<T>(path: string, body: unknown): Promise<T> {
  return (await request(path, { method: "PATCH", body: JSON.stringify(body) })).json() as Promise<T>;
}

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  // Hosted with a password and the session ran out: back to the login page.
  if (response.status === 401 && !API_BASE && typeof window !== "undefined") {
    window.location.href = `/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`;
  }
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const data = (await response.json()) as { detail?: unknown };
      if (typeof data.detail === "string") message = data.detail;
    } catch {
      /* non-JSON body */
    }
    throw new ApiError(message, response.status);
  }
  return response;
}

export async function getJSON<T>(path: string, signal?: AbortSignal): Promise<T> {
  return (await request(path, signal ? { signal } : {})).json() as Promise<T>;
}

export async function postJSON<T>(path: string, body: unknown): Promise<T> {
  return (await request(path, { method: "POST", body: JSON.stringify(body) })).json() as Promise<T>;
}

export async function downloadFile(path: string, filename: string): Promise<void> {
  const blob = await (await request(path)).blob();
  const url = URL.createObjectURL(blob);
  const anchor = Object.assign(document.createElement("a"), { href: url, download: filename });
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

/* ---------------- query hooks ---------------- */

export function useLeads(filters: LeadFilters, page: number, pageSize: number, sort: SortOrder) {
  const query = toQuery({ ...filters, sort, limit: pageSize, offset: (page - 1) * pageSize });
  return useQuery({
    queryKey: ["leads", query],
    queryFn: ({ signal }) => getJSON<Paginated<Lead>>(`/leads${query}`, signal),
    placeholderData: keepPreviousData,
  });
}

export function useFacets(filters: LeadFilters = {}) {
  const query = toQuery({ ...filters });
  return useQuery({
    queryKey: ["facets", query],
    queryFn: ({ signal }) => getJSON<LeadFacets>(`/leads/facets${query}`, signal),
    placeholderData: keepPreviousData,
  });
}

export function useLead(id: number | null) {
  return useQuery({
    queryKey: ["lead", id],
    enabled: id !== null,
    queryFn: async ({ signal }) => {
      const [lead, evidence] = await Promise.all([
        getJSON<Lead>(`/leads/${id}`, signal),
        getJSON<{ evidence: ContactEvidence[] }>(`/leads/${id}/evidence`, signal),
      ]);
      return { lead, evidence: evidence.evidence ?? [] };
    },
  });
}

export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: ({ signal }) => getJSON<{ status: string }>("/health", signal),
    refetchInterval: 30_000,
    retry: false,
  });
}

/** A RUNNING job that has not updated for 20 minutes lost its worker (e.g. a restart). */
const STALL_MS = 20 * 60 * 1000;
const isStalled = (job: DiscoveryJob) =>
  (job.status === "RUNNING" || job.status === "PENDING") && Date.now() - Date.parse(job.updated_at) > STALL_MS;
const isActive = (job: DiscoveryJob) => (job.status === "RUNNING" || job.status === "PENDING") && !isStalled(job);
export { isStalled as isJobStalled };

export function useCancelJob() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) => postJSON<{ ok: boolean }>(`/discovery/jobs/${jobId}/cancel`, {}),
    onSuccess: () => client.invalidateQueries({ queryKey: ["jobs"] }),
  });
}

export function useJobs(limit = 8) {
  return useQuery({
    queryKey: ["jobs", limit],
    queryFn: ({ signal }) => getJSON<{ items: DiscoveryJob[] }>(`/discovery/jobs?limit=${limit}`, signal),
    // Poll while any job is still running so progress bars stay live.
    refetchInterval: (q) => (q.state.data?.items.some(isActive) ? 5_000 : 30_000),
  });
}

export function useStates() {
  return useQuery({
    queryKey: ["discovery-states"],
    queryFn: ({ signal }) => getJSON<DiscoveryPlan>("/discovery/plan?batch_size=10", signal),
    staleTime: Infinity,
  });
}

export function useStartHotDiscovery() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { state: string | null; limit?: number | null; force?: boolean }) =>
      postJSON<{ job_id: string; total_locations: number; state: string }>("/discovery/hot-run", body),
    onSuccess: () => client.invalidateQueries({ queryKey: ["jobs"] }),
  });
}

export function useStartGoogleDiscovery() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { state: string | null; city: string | null; max_requests: number; pages: number }) =>
      postJSON<{ job_id: string; scope: string }>("/discovery/google", body),
    onSuccess: () => client.invalidateQueries({ queryKey: ["jobs"] }),
  });
}

export interface ImportResult {
  rows: number;
  new: number;
  merged: number;
  skipped: number;
  hot: number;
  ingredient_users: number;
  columns: string[];
}

export function useImportList() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ file, source, createdBy }: { file: File; source: string; createdBy?: string }) => {
      const form = new FormData();
      form.append("file", file);
      form.append("source", source);
      if (createdBy) form.append("created_by", createdBy);
      const r = await fetch(`${API_BASE}/leads/import`, { method: "POST", body: form });
      if (!r.ok) throw new ApiError(((await r.json().catch(() => ({}))) as { detail?: string }).detail ?? "Import failed", r.status);
      return (await r.json()) as ImportResult;
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["leads"] });
      void client.invalidateQueries({ queryKey: ["facets"] });
    },
  });
}

export function useStartWebSignals() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { limit: number }) =>
      postJSON<{ job_id: string; limit: number }>("/discovery/web-signals", body),
    onSuccess: () => client.invalidateQueries({ queryKey: ["jobs"] }),
  });
}

export function useStartIndiaImport() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { state: string | null; include_horeca: boolean; refresh_extract?: boolean }) =>
      postJSON<{ job_id: string; state: string; total_locations: number }>("/discovery/india-import", body),
    onSuccess: () => client.invalidateQueries({ queryKey: ["jobs"] }),
  });
}

export function useStartCustomDiscovery() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (customLocation: string) =>
      postJSON<{ job_id: string }>("/discovery/run", {
        custom_location: customLocation,
        batch_size: 1,
        batch_index: 1,
        delay: 3,
        force: false,
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["jobs"] }),
  });
}

export { isActive as isJobActive };

/* ---------------- outreach / portfolio ---------------- */

export interface OutreachResponse {
  outreach: OutreachState;
  activities: Activity[];
}

export interface ActivityInput {
  activity_type: ActivityType;
  channel?: Channel | null;
  outcome?: Outcome | null;
  notes?: string | null;
  next_follow_up?: string | null;
  created_by?: string | null;
}

export interface OutreachPatch {
  contact_person?: string | null;
  designation?: string | null;
  contact_phone?: string | null;
  contact_email?: string | null;
  next_follow_up?: string | null;
  status?: Stage;
  outcome?: Outcome | null;
  created_by?: string | null;
}

export function useOutreach(id: number | null) {
  return useQuery({
    queryKey: ["outreach", id],
    enabled: id !== null,
    queryFn: ({ signal }) => getJSON<OutreachResponse>(`/leads/${id}/outreach`, signal),
  });
}

function useOutreachMutation<V>(fn: (id: number, body: V) => Promise<OutreachResponse>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: V }) => fn(id, body),
    onSuccess: (data, { id }) => {
      client.setQueryData(["outreach", id], data);
      // Stage / reach changes affect lists, counts and the portfolio.
      void client.invalidateQueries({ queryKey: ["leads"] });
      void client.invalidateQueries({ queryKey: ["lead", id] });
      void client.invalidateQueries({ queryKey: ["portfolio"] });
    },
  });
}

export const useLogActivity = () =>
  useOutreachMutation<ActivityInput>((id, body) => postJSON<OutreachResponse>(`/leads/${id}/activities`, body));

export const useUpdateOutreach = () =>
  useOutreachMutation<OutreachPatch>((id, body) => patchJSON<OutreachResponse>(`/leads/${id}/outreach`, body));

export function usePortfolio() {
  return useQuery({
    queryKey: ["portfolio"],
    queryFn: ({ signal }) => getJSON<PortfolioSummary>("/portfolio/summary", signal),
  });
}

/* ---------------- messaging, templates, inbound ---------------- */

/** Absolute URL for an API-relative path (banner images etc.). */
export const apiUrl = (path: string) => `${API_BASE}${path}`;

export function useOutreachStatus() {
  return useQuery({
    queryKey: ["outreach-status"],
    queryFn: ({ signal }) => getJSON<OutreachStatus>("/outreach/status", signal),
    staleTime: 60_000,
  });
}

export function useDraft(leadId: number | null, audience: string | null, senderName: string) {
  const query = toQuery({ audience, sender_name: senderName });
  return useQuery({
    queryKey: ["draft", leadId, query],
    enabled: leadId !== null,
    queryFn: ({ signal }) => getJSON<MessageDraft>(`/leads/${leadId}/draft${query}`, signal),
    staleTime: 0,
  });
}

export function useEmailPreview(audience: string, body: string) {
  return useQuery<{ html: string }>({
    queryKey: ["email-preview", audience, body],
    enabled: Boolean(audience),
    queryFn: async ({ signal }) =>
      (await request("/outreach/preview", { method: "POST", body: JSON.stringify({ audience, body }), signal })).json() as Promise<{ html: string }>,
    placeholderData: keepPreviousData,
  });
}

export function useSendEmail() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      body,
    }: {
      id: number;
      body: { to: string; subject: string; body: string; audience: string; created_by?: string | null; sender?: MailboxKey | "each" };
    }) =>
      postJSON<OutreachResponse & { status: "SENT" | "MOCK"; message: string; failed_from?: string[] }>(`/leads/${id}/email`, body),
    onSuccess: (data, { id }) => {
      client.setQueryData(["outreach", id], { outreach: data.outreach, activities: data.activities });
      void client.invalidateQueries({ queryKey: ["leads"] });
      void client.invalidateQueries({ queryKey: ["lead", id] });
      void client.invalidateQueries({ queryKey: ["portfolio"] });
      void client.invalidateQueries({ queryKey: ["messages", id] });
    },
  });
}

export function useSendPriceList() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, force = false }: { id: number; force?: boolean }) =>
      postJSON<{ status: "SENT" | "MOCK"; to: string; mailbox: string; message: string }>(`/leads/${id}/price-list`, { force }),
    onSuccess: (_data, { id }) => {
      void client.invalidateQueries({ queryKey: ["outreach", id] });
      void client.invalidateQueries({ queryKey: ["leads"] });
      void client.invalidateQueries({ queryKey: ["lead", id] });
      void client.invalidateQueries({ queryKey: ["messages", id] });
      void client.invalidateQueries({ queryKey: ["funnel"] });
    },
  });
}

export function useLeadMessages(leadId: number | null) {
  return useQuery({
    queryKey: ["messages", leadId],
    enabled: leadId !== null,
    queryFn: ({ signal }) => getJSON<{ items: SentMessage[] }>(`/leads/${leadId}/messages`, signal),
  });
}

export function useTemplates() {
  return useQuery({
    queryKey: ["templates"],
    queryFn: ({ signal }) => getJSON<{ items: MessageTemplate[] }>("/outreach/templates", signal),
  });
}

export function useSaveTemplate() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ audience, body }: { audience: string; body: Pick<MessageTemplate, "email_subject" | "email_body" | "whatsapp_body"> }) =>
      request(`/outreach/templates/${audience}`, { method: "PUT", body: JSON.stringify(body) }).then((r) => r.json() as Promise<MessageTemplate>),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["templates"] });
      void client.invalidateQueries({ queryKey: ["draft"] });
    },
  });
}

export function useResetTemplate() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (audience: string) => request(`/outreach/templates/${audience}`, { method: "DELETE" }).then((r) => r.json() as Promise<MessageTemplate>),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["templates"] });
      void client.invalidateQueries({ queryKey: ["draft"] });
    },
  });
}

export function useBannerMutation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ audience, file }: { audience: string; file: File | null }) => {
      if (!file) return request(`/outreach/templates/${audience}/banner`, { method: "DELETE" }).then((r) => r.json());
      const form = new FormData();
      form.append("image", file);
      return fetch(`${API_BASE}/outreach/templates/${audience}/banner`, { method: "POST", body: form }).then(async (r) => {
        if (!r.ok) throw new ApiError(((await r.json().catch(() => ({}))) as { detail?: string }).detail ?? "Upload failed", r.status);
        return r.json();
      });
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["templates"] });
      void client.invalidateQueries({ queryKey: ["draft"] });
      void client.invalidateQueries({ queryKey: ["email-preview"] });
    },
  });
}

export function useAddLead() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: ManualLeadInput) => postJSON<{ lead_id: number; created: boolean }>("/leads/manual", body),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["leads"] });
      void client.invalidateQueries({ queryKey: ["facets"] });
      void client.invalidateQueries({ queryKey: ["portfolio"] });
    },
  });
}

export function useIndiaMartSync() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => postJSON<{ status: string; message: string }>("/integrations/indiamart/sync", {}),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["outreach-status"] });
      void client.invalidateQueries({ queryKey: ["leads"] });
      void client.invalidateQueries({ queryKey: ["portfolio"] });
    },
  });
}

/* ---------------- bulk email campaigns ---------------- */

export const isCampaignActive = (c: Pick<EmailCampaign, "status">) =>
  c.status === "QUEUED" || c.status === "RUNNING" || c.status === "CANCELLING";

export function useCampaignPreview(
  filters: LeadFilters,
  skipAlreadyEmailed: boolean,
  enabled: boolean,
  channel: CampaignChannel = "email",
  sender: EmailSender = "care",
  bestOnly = false,
) {
  return useQuery({
    queryKey: ["campaign-preview", channel, filters, skipAlreadyEmailed, sender, bestOnly],
    enabled,
    queryFn: () =>
      postJSON<CampaignPreview>("/campaigns/preview", { filters, channel, skip_already_emailed: skipAlreadyEmailed, sender, best_only: bestOnly }),
    staleTime: 0,
  });
}

export function useStartCampaign() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      filters: LeadFilters;
      channel: CampaignChannel;
      skip_already_emailed: boolean;
      created_by?: string | null;
      sender?: EmailSender;
      best_only?: boolean;
      keep_going?: boolean;
    }) =>
      // id is null when today's limit is used up and every-day sending starts later.
      postJSON<Omit<EmailCampaign, "id"> & { id: number | null; message?: string }>("/campaigns", body),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["campaigns"] }),
  });
}

export function useCampaign(id: number | null) {
  const client = useQueryClient();
  return useQuery({
    queryKey: ["campaign", id],
    enabled: id !== null,
    queryFn: async ({ signal }) => {
      const campaign = await getJSON<EmailCampaign>(`/campaigns/${id}`, signal);
      if (!isCampaignActive(campaign)) {
        // Sent emails change stages, counts and the portfolio.
        void client.invalidateQueries({ queryKey: ["leads"] });
        void client.invalidateQueries({ queryKey: ["portfolio"] });
        void client.invalidateQueries({ queryKey: ["campaigns"] });
      }
      return campaign;
    },
    refetchInterval: (q) => (q.state.data && !isCampaignActive(q.state.data) ? false : 2_000),
  });
}

export function useCampaigns(limit = 5) {
  return useQuery({
    queryKey: ["campaigns", limit],
    queryFn: ({ signal }) => getJSON<{ items: EmailCampaign[] }>(`/campaigns?limit=${limit}`, signal),
    refetchInterval: (q) => (q.state.data?.items.some(isCampaignActive) ? 3_000 : false),
  });
}

/** "Keep sending every day" Email all: on until every mailbox has emailed every lead. */
export interface AutoCampaign {
  active: boolean;
  sender?: EmailSender;
  message?: string;
  campaign_ids?: number[];
  checked_at?: string;
}

export function useAutoCampaign(enabled = true) {
  return useQuery({
    queryKey: ["campaign-auto"],
    enabled,
    refetchInterval: 60_000,
    queryFn: ({ signal }) => getJSON<AutoCampaign>("/campaigns/auto", signal),
  });
}

export function useStopAutoCampaign() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => postJSON<AutoCampaign>("/campaigns/auto/stop", {}),
    onSuccess: (data) => client.setQueryData(["campaign-auto"], data),
  });
}

export function useCancelCampaign() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => postJSON<EmailCampaign>(`/campaigns/${id}/cancel`, {}),
    onSuccess: (data) => {
      client.setQueryData(["campaign", data.id], data);
      void client.invalidateQueries({ queryKey: ["campaigns"] });
    },
  });
}

/* ---------------- Gmail sending account ---------------- */

export type MailboxKey = "care" | "horeca" | "horeca2" | "mailbox4" | "mailbox5";
export type EmailSender = MailboxKey | "all" | "each";

export interface MailboxStatus {
  account: MailboxKey;
  label: string;
  address: string;
  connected: boolean;
  ready: boolean;
  mode: string;
  message: string;
  sent_last_24h: number;
  remaining_today: number;
}

export function useArchiveLead() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, archived }: { id: number; archived: boolean }) =>
      postJSON<{ ok: boolean; archived: boolean }>(`/leads/${id}/archive`, { archived }),
    onSuccess: (_d, { id }) => {
      for (const key of ["leads", "facets", "portfolio", "funnel"]) void client.invalidateQueries({ queryKey: [key] });
      void client.invalidateQueries({ queryKey: ["lead", id] });
    },
  });
}

export function useEmailAccounts() {
  return useQuery({
    queryKey: ["email-accounts"],
    queryFn: ({ signal }) => getJSON<{ accounts: MailboxStatus[]; daily_limit: number }>("/outreach/email/accounts", signal),
    refetchInterval: 60_000,
  });
}

export function useGmailConnection() {
  const client = useQueryClient();
  const refresh = () => {
    void client.invalidateQueries({ queryKey: ["outreach-status"] });
    void client.invalidateQueries({ queryKey: ["email-accounts"] });
    void client.invalidateQueries({ queryKey: ["campaign-preview"] });
  };
  const connect = useMutation({
    mutationFn: (body: { username: string; password: string; from_name?: string; account: MailboxKey }) =>
      postJSON<OutreachStatus["email"]>("/outreach/email/connect", body),
    onSuccess: refresh,
  });
  const disconnect = useMutation({
    mutationFn: (account: MailboxKey) => postJSON<OutreachStatus["email"]>("/outreach/email/disconnect", { account }),
    onSuccess: refresh,
  });
  const test = useMutation({
    mutationFn: ({ to, account }: { to: string | null; account: MailboxKey }) =>
      postJSON<{ status: string; message: string }>("/outreach/email/test", { to, account }),
  });
  return { connect, disconnect, test };
}

export function usePersonas() {
  return useQuery({
    queryKey: ["personas"],
    queryFn: ({ signal }) => getJSON<{ items: PersonaInfo[] }>("/personas", signal),
    refetchInterval: 60_000,
  });
}

export function useFunnel(days: number) {
  return useQuery({
    queryKey: ["funnel", days],
    queryFn: ({ signal }) => getJSON<FunnelReport>(`/analytics/funnel?days=${days}`, signal),
    refetchInterval: 60_000,
  });
}

export function useCheckReplies() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => postJSON<{ status: string; message: string }>("/integrations/replies/check", {}),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["funnel"] });
      void client.invalidateQueries({ queryKey: ["leads"] });
    },
  });
}

export function useWebsite() {
  return useQuery({
    queryKey: ["website"],
    queryFn: ({ signal }) => getJSON<WebsiteReport>("/analytics/website", signal),
  });
}

async function uploadFile<T>(path: string, file: File): Promise<T> {
  const form = new FormData();
  form.append("file", file);
  const r = await fetch(`${API_BASE}${path}`, { method: "POST", body: form });
  if (!r.ok) throw new ApiError(((await r.json().catch(() => ({}))) as { detail?: string }).detail ?? "Upload failed", r.status);
  return (await r.json()) as T;
}

export function useWebsiteUpload(kind: "key" | "upload") {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => uploadFile<{ message: string }>(`/integrations/google-analytics/${kind}`, file),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["website"] }),
  });
}

export function useWebsiteRefresh() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => postJSON<{ errors: Record<string, string>; refreshed_at: string }>("/integrations/google-analytics/refresh", {}),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["website"] }),
  });
}

export function useDecisionMakers(leadId: number | null) {
  return useQuery({
    queryKey: ["decision-makers", leadId],
    queryFn: ({ signal }) => getJSON<{ items: DecisionMaker[] }>(`/leads/${leadId}/decision-makers`, signal),
    enabled: leadId !== null,
  });
}

export function useFindDecisionMakers() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ leadId, lookups }: { leadId: number; lookups: number }) =>
      postJSON<{ people: DecisionMaker[]; with_contact: number }>(`/leads/${leadId}/decision-makers`, { lookups }),
    onSuccess: (_d, v) => {
      void client.invalidateQueries({ queryKey: ["decision-makers", v.leadId] });
      void client.invalidateQueries({ queryKey: ["lead", v.leadId] });
      void client.invalidateQueries({ queryKey: ["leads"] });
    },
  });
}

export function useLookupDecisionMaker() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (person: DecisionMaker) =>
      postJSON<{ email: string; grade: string; invalid_emails: number; phone: string }>(`/decision-makers/${person.id}/lookup`, {}),
    onSuccess: (_d, person) => {
      void client.invalidateQueries({ queryKey: ["decision-makers", person.lead_id] });
      void client.invalidateQueries({ queryKey: ["lead", person.lead_id] });
    },
  });
}

export function useStartRocketReach() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (limit: number) => postJSON<{ job_id: string; limit: number }>("/discovery/rocketreach", { limit }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["jobs"] }),
  });
}

export function useRocketReachStatus() {
  return useQuery({
    queryKey: ["rocketreach"],
    queryFn: ({ signal }) =>
      getJSON<{ configured: boolean; ok?: boolean; message?: string; searches_left_hour?: number; searches_left_day?: number; lookups_remaining?: string | number }>(
        "/integrations/rocketreach/status",
        signal,
      ),
    staleTime: 60_000,
  });
}

export function useWebsiteEnquiries() {
  return useQuery({
    queryKey: ["website-enquiries"],
    queryFn: ({ signal }) =>
      getJSON<{ enabled: boolean; by_kind: Record<string, number>; total: number; buyers_last_30_days: number; latest: string | null }>(
        "/integrations/website-enquiries/status",
        signal,
      ),
  });
}

export function useImportWebsiteEnquiries() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (days: number) => postJSON<{ status: string; message: string }>("/integrations/website-enquiries/import", { days }),
    onSuccess: () => {
      for (const key of ["website-enquiries", "funnel", "leads", "facets"]) void client.invalidateQueries({ queryKey: [key] });
    },
  });
}

export interface QuickReplyStatus {
  provider: string;
  configured: boolean;
  ready: boolean;
  missing: string[];
  template_id: string;
  templates?: Record<string, string>;
  params: string[];
  message: string;
}

export function useQuickReplyStatus() {
  return useQuery({
    queryKey: ["quickreply"],
    queryFn: ({ signal }) => getJSON<QuickReplyStatus>("/integrations/quickreply/status", signal),
  });
}

export function useSaveQuickReply() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { templates?: Record<string, string> } & Partial<Record<"client_id" | "secret_key" | "template_id" | "template_params" | "media_url" | "button_param", string>>) =>
      postJSON<QuickReplyStatus>("/integrations/quickreply/settings", body),
    onSuccess: () => void client.invalidateQueries({ queryKey: ["quickreply"] }),
  });
}

export function useRecordPermission() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { filters: LeadFilters; evidence: string; confirmed: boolean; created_by?: string | null }) =>
      postJSON<{ recorded: number }>("/campaigns/whatsapp-permission", body),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["campaign-preview"] });
      void client.invalidateQueries({ queryKey: ["leads"] });
    },
  });
}

export function useVerifyQuickReply() {
  return useMutation({
    mutationFn: () => postJSON<{ login: boolean; template: boolean; message: string }>("/integrations/quickreply/verify", {}),
  });
}

export function useTestQuickReply() {
  return useMutation({
    mutationFn: (phone: string) => postJSON<{ status: string; to: string }>("/integrations/quickreply/test", { phone }),
  });
}

export function useSendWhatsApp() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ leadId, createdBy }: { leadId: number; createdBy?: string }) =>
      postJSON<{ status: string; id: string; to: string }>(`/leads/${leadId}/whatsapp/send`, { created_by: createdBy || null }),
    onSuccess: (_d, v) => {
      void client.invalidateQueries({ queryKey: ["lead", v.leadId] });
      void client.invalidateQueries({ queryKey: ["leads"] });
      void client.invalidateQueries({ queryKey: ["outreach", v.leadId] });
    },
  });
}

export interface DecisionMakerRow extends DecisionMaker {
  business_name: string;
  lead_city: string | null;
  size_score: number | null;
  branch_count: number | null;
}

export function useAllDecisionMakers(search: string, withEmail: boolean) {
  return useQuery({
    queryKey: ["decision-makers-all", search, withEmail],
    queryFn: ({ signal }) =>
      getJSON<{ total: number; companies: number; with_email: number; with_linkedin: number; items: DecisionMakerRow[] }>(
        `/decision-makers${toQuery({ search, with_email: withEmail ? "true" : "", limit: 500 })}`,
        signal,
      ),
    placeholderData: keepPreviousData,
  });
}

export interface LearningState {
  trained_at: string;
  approached: number;
  replies: number;
  positive: number;
  baseline_rate: number;
  confidence: "low" | "medium" | "high";
  table: Array<{
    audience: string;
    label: string;
    approached: number;
    replied: number;
    positive: number;
    bounced: number;
    raw_reply_rate: number;
    learned_rate: number;
    lift: number;
    bonus: number;
  }>;
}

export function useLearning() {
  return useQuery({ queryKey: ["learning"], queryFn: ({ signal }) => getJSON<LearningState>("/analytics/learning", signal) });
}

export function useTrainEngine() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => postJSON<LearningState>("/analytics/learning/train", {}),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["learning"] });
      void client.invalidateQueries({ queryKey: ["leads"] });
    },
  });
}
