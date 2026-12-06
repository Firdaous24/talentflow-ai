import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { i18n } from "../i18n";
import { fakeClerk } from "./clerkMock";

/**
 * Second factor for recruiters (phase 11, ADR 0001): Clerk enrols and checks it; the backend
 * refuses a recruiter's data until the session token shows it verified (`mfa.verified`).
 */
type Handler = () => [number, unknown?];

const base = { id: "u-1", email: "rec@example.com", role: "recruiter", locale: "fr", email_verified: true, created_at: "2026-11-27T10:00:00Z", organizations: [] };
const pending = { ...base, mfa: { required: true, verified: false } };
const verified = { ...base, mfa: { required: true, verified: true } };

function server(account: () => unknown, handlers: Record<string, Handler> = {}) {
  const calls: { method: string; path: string }[] = [];
  const all: Record<string, Handler> = {
    "GET /api/v2/me/account": () => [200, account()],
    "GET /api/v2/me/consents": () => [200, { current_policy_version: "2026-12-06", consents: [], history: [] }],
    "GET /api/v2/orgs": () => [200, []],
    "GET /api/v2/me/notifications": () => [200, { enabled: false, unread: 0, items: [] }],
    ...handlers,
  };
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? "GET";
    const path = new URL(url, "http://localhost").pathname;
    calls.push({ method, path });
    const handler = all[`${method} ${path}`];
    const [status, data] = handler ? handler() : [404, { detail: { code: "not_found", message: "Not found" } }];
    return new Response(data === undefined ? null : JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
  }));
  return calls;
}

const renderAt = (path: string) => render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>);

beforeEach(async () => {
  await i18n.changeLanguage("fr");
});
afterEach(async () => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  await i18n.changeLanguage("fr");
});

describe("Second factor for recruiters", () => {
  it("shows Clerk's security settings to enrol an authenticator, and no data before it", async () => {
    const calls = server(() => pending);
    renderAt("/account");
    expect(await screen.findByRole("heading", { level: 1, name: "Double authentification" })).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Configurer votre application d'authentification" })).toBeInTheDocument();
    expect(await screen.findByTestId("clerk-user-profile")).toHaveAttribute("data-routing", "hash");
    expect(screen.queryByRole("button", { name: "Confirmer avec un code" })).not.toBeInTheDocument();
    expect(calls.filter((call) => call.path.startsWith("/api/v2/") && call.path !== "/api/v2/me/account")).toEqual([]);
  });

  it("asks Clerk for a code once enrolled, then opens the space", async () => {
    const user = userEvent.setup();
    let secondFactor = false;
    fakeClerk.enrolSecondFactor();
    fakeClerk.reverification.onVerified = (level) => {
      secondFactor = level === "second_factor";
    };
    server(() => (secondFactor ? verified : pending));
    renderAt("/account");
    await user.click(await screen.findByRole("button", { name: "Confirmer avec un code" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Bonjour" })).toBeInTheDocument();
    expect(fakeClerk.reverification.levels).toEqual(["second_factor"]);
    expect(screen.queryByTestId("clerk-user-profile")).not.toBeInTheDocument();
  });

  it("says so when the person closes Clerk's confirmation", async () => {
    const user = userEvent.setup();
    fakeClerk.enrolSecondFactor();
    fakeClerk.reverification.outcome = "cancelled";
    server(() => pending);
    renderAt("/account");
    await user.click(await screen.findByRole("button", { name: "Confirmer avec un code" }));
    expect(await screen.findByText("Confirmation annulée. Réessayez quand vous êtes prêt·e.")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { level: 1, name: "Bonjour" })).not.toBeInTheDocument();
  });

  it("never gates a candidate", async () => {
    server(() => ({ ...base, role: "candidate", mfa: { required: false, verified: false } }), {
      "GET /api/v2/candidate/overview": () => [200, { cv_versions: 0, current_version: null, targets: 0, confirmed_targets: 0, recruiter_visibility: false, original_storage_available: false, next_step: "upload_cv" }],
    });
    renderAt("/account");
    expect(await screen.findByText("Espace candidat")).toBeInTheDocument();
    expect(screen.queryByText("Double authentification")).not.toBeInTheDocument();
  });

  it("speaks Arabic, right to left", async () => {
    await i18n.changeLanguage("ar");
    server(() => pending);
    renderAt("/account");
    expect(await screen.findByRole("heading", { level: 1, name: "المصادقة الثنائية" })).toBeInTheDocument();
    await waitFor(() => expect(document.querySelector(".public")).toHaveAttribute("dir", "rtl"));
  });
});
