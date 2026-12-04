import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { resetCsrf } from "../auth/api";
import { i18n } from "../i18n";

type Handler = (body: Record<string, unknown> | undefined, headers: Headers) => [number, unknown?];

const base = { id: "u-1", email: "rec@example.com", role: "recruiter", locale: "fr", email_verified: true, created_at: "2026-11-27T10:00:00Z", organizations: [] };
const pending = (enabled: boolean) => ({ ...base, mfa: { required: true, enabled, verified: false } });
const verified = { ...base, mfa: { required: true, enabled: true, verified: true } };
const CODES = ["abcde-fghjk", "mnpqr-stuvw"];

function server(account: unknown, handlers: Record<string, Handler>) {
  const calls: { method: string; path: string; body?: Record<string, unknown>; csrf: string | null }[] = [];
  const all: Record<string, Handler> = {
    "GET /api/v2/auth/csrf": () => [200, { csrf_token: "csrf-before" }],
    "GET /api/v2/auth/me": () => [200, account],
    "GET /api/v2/me/consents": () => [200, { current_policy_version: "2026-11-27", consents: [], history: [] }],
    "GET /api/v2/orgs": () => [200, []],
    "GET /api/v2/me/notifications": () => [200, { enabled: false, unread: 0, items: [] }],
    ...handlers,
  };
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? "GET";
    const path = new URL(url, "http://localhost").pathname;
    const headers = new Headers(init.headers);
    const body = typeof init.body === "string" ? JSON.parse(init.body) : undefined;
    calls.push({ method, path, body, csrf: headers.get("X-CSRF-Token") });
    const handler = all[`${method} ${path}`];
    const [status, data] = handler ? handler(body, headers) : [404, { detail: { code: "not_found", message: "Not found" } }];
    return new Response(data === undefined ? null : JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
  }));
  return calls;
}

const renderAt = (path: string) => render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>);

beforeEach(async () => {
  resetCsrf();
  await i18n.changeLanguage("fr");
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Second factor for recruiters (phase 11)", () => {
  it("enrols an authenticator, shows the recovery codes once, then opens the space", async () => {
    const user = userEvent.setup();
    const calls = server(pending(false), {
      "POST /api/v2/auth/mfa/setup": () => [200, { secret: "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP", otpauth_uri: "otpauth://totp/TalentFlow%20AI:rec%40example.com?secret=JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP" }],
      "POST /api/v2/auth/mfa/enable": (body) => body?.code === "123456"
        ? [200, { account: verified, csrf_token: "csrf-after", recovery_codes: CODES }]
        : [400, { detail: { code: "invalid_mfa_code", message: "This code is not valid." } }],
      "PATCH /api/v2/me": () => [200, { ...verified, locale: "en" }],
    });
    renderAt("/account");
    expect(await screen.findByRole("heading", { name: "Double authentification" })).toBeInTheDocument();
    // Nothing of the space is requested before the second factor.
    expect(calls.some((call) => call.path === "/api/v2/me/consents")).toBe(false);
    await user.click(screen.getByRole("button", { name: "Générer ma clé" }));
    expect(await screen.findByText("JBSW Y3DP EHPK 3PXP JBSW Y3DP EHPK 3PXP")).toHaveAttribute("dir", "ltr");
    expect(screen.getByRole("link", { name: "Ouvrir dans l'application d'authentification" })).toHaveAttribute("href", expect.stringMatching(/^otpauth:\/\/totp\//));
    await user.type(screen.getByLabelText("Code"), "000000");
    await user.click(screen.getByRole("button", { name: "Activer la double authentification" }));
    expect(await screen.findByText("Ce code n'est pas valide. Vérifiez l'heure de votre appareil, puis réessayez.")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Code"), "123456");
    await user.click(screen.getByRole("button", { name: "Activer la double authentification" }));
    const list = await screen.findByRole("list", { name: "Codes de récupération" });
    expect(within(list).getAllByRole("listitem").map((item) => item.textContent)).toEqual(CODES);
    await user.click(screen.getByRole("button", { name: "J'ai conservé mes codes" }));
    expect(await screen.findByRole("heading", { name: "Bonjour" })).toBeInTheDocument();
    // The session was rotated: the next unsafe request carries the new CSRF token.
    await user.selectOptions(await screen.findByLabelText("Langue des e-mails"), "en");
    expect(calls.filter((call) => call.method !== "GET").map((call) => [call.path, call.csrf])).toEqual([
      ["/api/v2/auth/mfa/setup", "csrf-before"], ["/api/v2/auth/mfa/enable", "csrf-before"], ["/api/v2/auth/mfa/enable", "csrf-before"], ["/api/v2/me", "csrf-after"],
    ]);
  });

  it("asks an enrolled recruiter for a code at each sign-in", async () => {
    const user = userEvent.setup();
    const calls = server(pending(true), {
      "POST /api/v2/auth/mfa/verify": () => [200, { account: verified, csrf_token: "csrf-after" }],
    });
    renderAt("/account");
    expect(await screen.findByRole("heading", { name: "Confirmez votre connexion" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Générer ma clé" })).not.toBeInTheDocument();
    await user.type(screen.getByLabelText("Code"), "abcde-fghjk");
    await user.click(screen.getByRole("button", { name: "Vérifier" }));
    expect(await screen.findByRole("heading", { name: "Bonjour" })).toBeInTheDocument();
    expect(calls.find((call) => call.path === "/api/v2/auth/mfa/verify")?.body).toEqual({ code: "abcde-fghjk" });
  });

  it("never gates a candidate", async () => {
    server({ ...base, role: "candidate", mfa: { required: false, enabled: false, verified: false } }, {
      "GET /api/v2/candidate/overview": () => [200, { cv_versions: 0, current_version: null, targets: 0, confirmed_targets: 0, recruiter_visibility: false, original_storage_available: false, next_step: "upload_cv" }],
    });
    renderAt("/account");
    expect(await screen.findByRole("heading", { name: "Bonjour" })).toBeInTheDocument();
    expect(screen.queryByText("Double authentification")).not.toBeInTheDocument();
  });

  it("speaks Arabic, right to left, with the key and codes kept left to right", async () => {
    const user = userEvent.setup();
    server(pending(false), {
      "POST /api/v2/auth/mfa/setup": () => [200, { secret: "JBSWY3DPEHPK3PXP", otpauth_uri: "otpauth://totp/x" }],
    });
    await i18n.changeLanguage("ar");
    renderAt("/account");
    expect(await screen.findByRole("heading", { name: "المصادقة الثنائية" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "إنشاء مفتاحي" }));
    expect(await screen.findByText("JBSW Y3DP EHPK 3PXP")).toHaveAttribute("dir", "ltr");
    expect(screen.getByLabelText("الرمز")).toHaveAttribute("dir", "ltr");
  });
});
