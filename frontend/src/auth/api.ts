import { API_BASE_URL } from "../api";

/**
 * Client for /api/v2 (accounts). Identity is Clerk's (ADR 0001): every request carries
 * `Authorization: Bearer <session token>`, taken from Clerk's `getToken()` (short-lived, refreshed
 * by Clerk). No cookie is a credential, so there is no CSRF token any more.
 */
export type Role = "candidate" | "recruiter" | "admin";
export type Locale = "fr" | "en" | "ar";
export interface OrganizationSummary { id: string; name: string; org_role: "owner" | "member" }
/** Second factor (phase 11, ADR 0001): enrolled and checked by Clerk, required for recruiters by our backend. */
export interface MfaState { required: boolean; verified: boolean }
export interface Account { id: string; email: string; role: Role; locale: Locale; email_verified: boolean; created_at: string; organizations: OrganizationSummary[]; mfa: MfaState }
export interface Organization extends OrganizationSummary { created_at: string; member_count: number }
export type ConsentPurpose = "processing" | "recruiter_visibility" | "model_assistance" | "marketing" | "notifications";
export interface ConsentState { purpose: ConsentPurpose; granted: boolean; policy_version: string | null; granted_at: string | null }
export interface Consents { current_policy_version: string; consents: ConsentState[]; history: { purpose: ConsentPurpose; policy_version: string; granted_at: string; withdrawn_at: string | null }[] }
export type CVStatus = "to_review" | "reviewed" | "confirmed";
export type NextStep = "upload_cv" | "review_cv" | "add_target" | "review_criteria" | "view_coverage";
export interface CVVersionSummary { id: string; number: number; created_at: string; page_count: number; status: CVStatus; reviewed_at: string | null; confirmed_at: string | null; has_original: boolean; current: boolean }
export interface CandidateOverview { cv_versions: number; current_version: CVVersionSummary | null; targets: number; confirmed_targets: number; recruiter_visibility: boolean; original_storage_available: boolean; next_step: NextStep }
/** In-app notifications (phase 10): created only under the `notifications` consent, never e-mailed. */
export type NotificationKind = "offer_published" | "profile_added" | "application_received";
export interface NotificationCounts { required_documented: number; required_total: number; preferred_documented: number; preferred_total: number; needs_review: number }
export interface NotificationItem {
  id: string;
  kind: NotificationKind;
  created_at: string;
  read_at: string | null;
  job_id: string | null;
  job_title: string | null;
  organization: string | null;
  still_public: boolean;
  match_id: string | null;
  alias: number | null;
  counts: NotificationCounts | null;
}
export interface Notifications { enabled: boolean; unread: number; items: NotificationItem[] }
export interface OnboardingInput { role: "candidate" | "recruiter"; locale: Locale; accept_terms: true; marketing: boolean }

export class AuthApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
    public readonly retryAfter?: number,
  ) {
    super(message);
    this.name = "AuthApiError";
  }
}

/** Returns the current Clerk session token (`fresh`: bypass Clerk's cache), or null when signed out. */
export type TokenProvider = (fresh: boolean) => Promise<string | null>;
let tokenProvider: TokenProvider | null = null;

/** Set by the Clerk root while it is mounted; null elsewhere (the demo never calls /api/v2). */
export function setTokenProvider(provider: TokenProvider | null) {
  tokenProvider = provider;
}

async function parse(response: Response): Promise<unknown> {
  if (response.status === 204) return null;
  const text = await response.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

async function send(method: string, path: string, body?: unknown, fresh = false): Promise<Response> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const form = body instanceof FormData;
  // Multipart bodies let the browser set the boundary.
  if (body !== undefined && !form) headers["Content-Type"] = "application/json";
  const token = tokenProvider ? await tokenProvider(fresh).catch(() => null) : null;
  if (token) headers.Authorization = `Bearer ${token}`;
  try {
    return await fetch(`${API_BASE_URL}${path}`, { method, headers, credentials: "omit", body: body === undefined ? undefined : form ? body : JSON.stringify(body) });
  } catch {
    throw new AuthApiError(0, "network", "Network error");
  }
}

function toError(response: Response, data: unknown): AuthApiError {
  const detail = data && typeof data === "object" && "detail" in data ? (data as { detail: unknown }).detail : null;
  const code = detail && typeof detail === "object" && "code" in detail ? String((detail as { code: unknown }).code) : `http_${response.status}`;
  const message = detail && typeof detail === "object" && "message" in detail ? String((detail as { message: unknown }).message) : response.statusText;
  const retry = Number(response.headers.get("Retry-After"));
  return new AuthApiError(response.status, code, message, Number.isFinite(retry) && retry > 0 ? retry : undefined);
}

export async function call<T>(method: string, path: string, body?: unknown, fresh = false): Promise<T> {
  let response = await send(method, path, body, fresh);
  let data = await parse(response);
  if (response.status === 401 && tokenProvider && !fresh) {
    // A session token lives one minute: ask Clerk for a new one once (e.g. after a long pause).
    response = await send(method, path, body, true);
    data = await parse(response);
  }
  if (!response.ok) throw toError(response, data);
  return data as T;
}

/** Downloads a file of the account API (an original CV, a PDF report) with the session token. */
export async function downloadFile(path: string, fallbackName: string): Promise<void> {
  let response = await send("GET", path);
  if (response.status === 401 && tokenProvider) response = await send("GET", path, undefined, true);
  if (!response.ok) throw toError(response, await parse(response));
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const name = /filename="?([^";]+)"?/i.exec(disposition)?.[1] ?? fallbackName;
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const authApi = {
  me: (fresh = false) => call<Account>("GET", "/api/v2/me/account", undefined, fresh),
  onboard: (input: OnboardingInput) => call<Account>("POST", "/api/v2/onboarding", input),
  updateLocale: (locale: Locale) => call<Account>("PATCH", "/api/v2/me", { locale }),
  /** Needs a first factor verified in the last 10 minutes: a fresh token carries the latest one. */
  deleteAccount: () => call<null>("DELETE", "/api/v2/me", undefined, true),
  consents: () => call<Consents>("GET", "/api/v2/me/consents"),
  setConsent: (purpose: ConsentPurpose, granted: boolean) => call<Consents>("PUT", `/api/v2/me/consents/${purpose}`, { granted }),
  organizations: () => call<Organization[]>("GET", "/api/v2/orgs"),
  createOrganization: (name: string) => call<Organization>("POST", "/api/v2/orgs", { name }),
  candidateOverview: () => call<CandidateOverview>("GET", "/api/v2/candidate/overview"),
  notifications: () => call<Notifications>("GET", "/api/v2/me/notifications"),
  readNotification: (id: string) => call<null>("POST", `/api/v2/me/notifications/${id}/read`),
  readAllNotifications: () => call<null>("POST", "/api/v2/me/notifications/read-all"),
  deleteNotification: (id: string) => call<null>("DELETE", `/api/v2/me/notifications/${id}`),
  deleteAllNotifications: () => call<null>("DELETE", "/api/v2/me/notifications"),
};
