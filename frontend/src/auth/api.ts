import { API_BASE_URL } from "../api";

/**
 * Client for /api/v2 (accounts). The session lives in an httpOnly cookie that
 * JavaScript never reads; unsafe requests carry the CSRF token from
 * GET /api/v2/auth/csrf, refreshed once if the server rejects it.
 */
export type Role = "candidate" | "recruiter" | "admin";
export type Locale = "fr" | "en" | "ar";
export interface OrganizationSummary { id: string; name: string; org_role: "owner" | "member" }
/** Second factor (phase 11): mandatory for recruiters, confirmed once per session. */
export interface MfaState { required: boolean; enabled: boolean; verified: boolean }
export interface Account { id: string; email: string; role: Role; locale: Locale; email_verified: boolean; created_at: string; organizations: OrganizationSummary[]; mfa: MfaState }
export interface MfaSetup { secret: string; otpauth_uri: string }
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
export interface RegisterInput { email: string; password: string; role: "candidate" | "recruiter"; locale: Locale; accept_terms: true; marketing: boolean }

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

let csrfToken: string | null = null;

export function resetCsrf() {
  csrfToken = null;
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

async function send(method: string, path: string, body?: unknown): Promise<Response> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const form = body instanceof FormData;
  // Multipart bodies let the browser set the boundary.
  if (body !== undefined && !form) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers["X-CSRF-Token"] = csrfToken ?? (await fetchCsrf());
  try {
    return await fetch(`${API_BASE_URL}${path}`, { method, headers, credentials: "same-origin", body: body === undefined ? undefined : form ? body : JSON.stringify(body) });
  } catch {
    throw new AuthApiError(0, "network", "Network error");
  }
}

async function fetchCsrf(): Promise<string> {
  const response = await send("GET", "/api/v2/auth/csrf");
  const data = (await parse(response)) as { csrf_token?: string } | null;
  if (!response.ok || !data?.csrf_token) throw toError(response, data);
  csrfToken = data.csrf_token;
  return csrfToken;
}

function toError(response: Response, data: unknown): AuthApiError {
  const detail = data && typeof data === "object" && "detail" in data ? (data as { detail: unknown }).detail : null;
  const code = detail && typeof detail === "object" && "code" in detail ? String((detail as { code: unknown }).code) : `http_${response.status}`;
  const message = detail && typeof detail === "object" && "message" in detail ? String((detail as { message: unknown }).message) : response.statusText;
  const retry = Number(response.headers.get("Retry-After"));
  return new AuthApiError(response.status, code, message, Number.isFinite(retry) && retry > 0 ? retry : undefined);
}

export async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  let response = await send(method, path, body);
  let data = await parse(response);
  if (response.status === 403 && method !== "GET" && toError(response, data).code === "csrf_failed") {
    // The token is bound to the session: refresh it once (e.g. after another tab signed in).
    resetCsrf();
    response = await send(method, path, body);
    data = await parse(response);
  }
  if (!response.ok) throw toError(response, data);
  return data as T;
}

export const authApi = {
  me: () => call<Account>("GET", "/api/v2/auth/me"),
  register: (input: RegisterInput) => call<{ status: string; message: string }>("POST", "/api/v2/auth/register", input),
  verifyEmail: (token: string) => call<{ status: string }>("POST", "/api/v2/auth/verify-email", { token }),
  resendVerification: (email: string) => call("POST", "/api/v2/auth/verify-email/resend", { email }),
  async login(email: string, password: string): Promise<Account> {
    const data = await call<{ account: Account; csrf_token: string }>("POST", "/api/v2/auth/login", { email, password });
    csrfToken = data.csrf_token;
    return data.account;
  },
  async logout() {
    try {
      await call("POST", "/api/v2/auth/logout");
    } finally {
      resetCsrf();
    }
  },
  mfaSetup: () => call<MfaSetup>("POST", "/api/v2/auth/mfa/setup"),
  /** Turns the second factor on; the session is rotated, so the CSRF token changes too. */
  async mfaEnable(code: string): Promise<{ account: Account; recoveryCodes: string[] }> {
    const data = await call<{ account: Account; csrf_token: string; recovery_codes: string[] }>("POST", "/api/v2/auth/mfa/enable", { code });
    csrfToken = data.csrf_token;
    return { account: data.account, recoveryCodes: data.recovery_codes };
  },
  async mfaVerify(code: string): Promise<Account> {
    const data = await call<{ account: Account; csrf_token: string }>("POST", "/api/v2/auth/mfa/verify", { code });
    csrfToken = data.csrf_token;
    return data.account;
  },
  forgotPassword: (email: string) => call("POST", "/api/v2/auth/password/forgot", { email }),
  resetPassword: (token: string, password: string) => call("POST", "/api/v2/auth/password/reset", { token, password }),
  updateLocale: (locale: Locale) => call<Account>("PATCH", "/api/v2/me", { locale }),
  async deleteAccount(password: string) {
    await call("DELETE", "/api/v2/me", { password });
    resetCsrf();
  },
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
