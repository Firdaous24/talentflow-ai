import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { i18n } from "../i18n";
import { localizationFor } from "../i18n/clerk";
import { fakeClerk } from "./clerkMock";

/** Accounts with Clerk (ADR 0001): Clerk is the stand-in of clerkMock.tsx, the API is stubbed. */
type Handler = (body: Record<string, unknown> | undefined) => [number, unknown?, Record<string, string>?];
interface Call { method: string; path: string; body?: Record<string, unknown>; authorization: string | null; csrf: string | null; credentials?: RequestCredentials }

const mfa = { required: false, verified: false };
const candidate = { id: "u-1", email: "ada@example.com", role: "candidate", locale: "fr", email_verified: true, created_at: "2026-11-27T10:00:00Z", organizations: [], mfa };
const recruiter = { ...candidate, id: "u-2", email: "rec@example.com", role: "recruiter", mfa: { required: true, verified: true } };
const consents = {
  current_policy_version: "2026-12-06",
  consents: [
    { purpose: "processing", granted: true, policy_version: "2026-12-06", granted_at: "2026-11-27T10:00:00Z" },
    { purpose: "recruiter_visibility", granted: false, policy_version: null, granted_at: null },
    { purpose: "model_assistance", granted: false, policy_version: null, granted_at: null },
    { purpose: "marketing", granted: false, policy_version: null, granted_at: null },
  ],
  history: [],
};
const onboardingRequired: Handler = () => [403, { detail: { code: "onboarding_required", message: "Choose your role." } }];

function server(handlers: Record<string, Handler>): Call[] {
  const calls: Call[] = [];
  const all: Record<string, Handler> = {
    "GET /api/v1/health": () => [200, { status: "ok" }],
    "GET /api/v2/me/notifications": () => [200, { enabled: false, unread: 0, items: [] }],
    "GET /api/v2/candidate/overview": () => [200, { cv_versions: 0, current_version: null, targets: 0, confirmed_targets: 0, recruiter_visibility: false, original_storage_available: false, next_step: "upload_cv" }],
    ...handlers,
  };
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? "GET";
    const path = new URL(url, "http://localhost").pathname;
    const headers = new Headers(init.headers);
    const body = typeof init.body === "string" ? JSON.parse(init.body) : undefined;
    calls.push({ method, path, body, authorization: headers.get("Authorization"), csrf: headers.get("X-CSRF-Token"), credentials: init.credentials });
    const handler = all[`${method} ${path}`];
    const [status, data, extra] = handler ? handler(body) : [404, { detail: { code: "not_found", message: "Not found" } }];
    return new Response(status === 204 || data === undefined ? null : JSON.stringify(data), { status, headers: { "Content-Type": "application/json", ...extra } });
  }));
  return calls;
}

function renderAt(path: string) {
  return render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>);
}

beforeEach(async () => {
  await i18n.changeLanguage("fr");
});
afterEach(async () => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  await i18n.changeLanguage("fr");
});

describe("Public pages and Clerk's sign-in and sign-up", () => {
  it("shows the public home in French with the permanent demo warning and no score", async () => {
    fakeClerk.signOut();
    server({});
    renderAt("/welcome");
    expect(await screen.findByRole("heading", { level: 1, name: "Des décisions de recrutement qui s'appuient sur des preuves." })).toBeInTheDocument();
    const banner = screen.getByRole("note");
    expect(banner).toHaveTextContent("Version de démonstration");
    expect(banner).toHaveTextContent("Service destiné aux utilisateurs situés au Maroc.");
    expect(screen.getByRole("link", { name: "Essayer la démo sans compte" })).toHaveAttribute("href", "/");
    expect(screen.getAllByRole("link", { name: "Créer un compte" })[0]).toHaveAttribute("href", "/register");
    expect(document.body.textContent).not.toMatch(/\d+\s?%|score\s*:/i);
  });

  it("embeds Clerk's sign-up and sign-in forms under our own headings", async () => {
    fakeClerk.signOut();
    const calls = server({});
    const { unmount } = renderAt("/register");
    expect(await screen.findByRole("heading", { level: 1, name: "Créer un compte" })).toBeInTheDocument();
    expect(screen.getByText("Avec une adresse e-mail ou un compte Google. Votre rôle se choisit juste après.")).toBeInTheDocument();
    expect(await screen.findByTestId("clerk-sign-up")).toBeInTheDocument();
    unmount();
    renderAt("/login/factor-one");
    expect(await screen.findByRole("heading", { level: 1, name: "Se connecter" })).toBeInTheDocument();
    expect(await screen.findByTestId("clerk-sign-in")).toBeInTheDocument();
    expect(calls.filter((call) => call.path.startsWith("/api/v2/"))).toEqual([]);
  });

  it("leaves Clerk's forms for onboarding or the space once Clerk has a session", async () => {
    server({ "GET /api/v2/me/account": onboardingRequired, "GET /api/v2/me/consents": () => [200, consents] });
    const { unmount } = renderAt("/register");
    expect(await screen.findByRole("heading", { level: 1, name: "Quel espace voulez-vous ouvrir ?" })).toBeInTheDocument();
    unmount();
    server({ "GET /api/v2/me/account": () => [200, candidate], "GET /api/v2/me/consents": () => [200, consents] });
    renderAt("/login");
    expect(await screen.findByText("Espace candidat")).toBeInTheDocument();
  });

  it("sends visitors from the account space to sign-in", async () => {
    fakeClerk.signOut();
    server({});
    renderAt("/account");
    expect(await screen.findByRole("heading", { name: "Se connecter" })).toBeInTheDocument();
  });

  it("switches to English and stores the language only on an explicit click", async () => {
    const user = userEvent.setup();
    const storage = vi.spyOn(Storage.prototype, "setItem");
    fakeClerk.signOut();
    server({});
    renderAt("/login");
    expect(await screen.findByRole("heading", { name: "Se connecter" })).toBeInTheDocument();
    expect(storage).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "English" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "English" })).toHaveAttribute("aria-pressed", "true");
    expect(storage).toHaveBeenCalledWith("talentflow-language", "en");
    expect(document.querySelector(".public")).toHaveAttribute("lang", "en");
    localStorage.removeItem("talentflow-language");
  });

  it("keeps the demo workbench free of any account call", async () => {
    const calls = server({});
    renderAt("/");
    expect(await screen.findByRole("heading", { name: "A clearer view of talent." })).toBeInTheDocument();
    await waitFor(() => expect(calls.some((call) => call.path === "/api/v1/health")).toBe(true));
    expect(calls.filter((call) => call.path.startsWith("/api/v2/"))).toEqual([]);
    expect(screen.getByRole("link", { name: "My account" })).toHaveAttribute("href", "/account");
  });
});

describe("Clerk's own text", () => {
  it("completes Clerk's French and Arabic packs for the flows we use, and corrects the Arabic title", () => {
    const fr = localizationFor("fr") as unknown as Record<string, Record<string, Record<string, string>>>;
    const ar = localizationFor("ar") as unknown as Record<string, Record<string, Record<string, string>>>;
    expect(fr.formFieldInputPlaceholder__signUpPassword).toBe("Créez un mot de passe");
    expect(ar.formFieldInputPlaceholder__emailAddress).toBe("أدخل بريدك الإلكتروني");
    expect(ar.reverification.totpMfa.title).toBe("التحقق مطلوب");
    expect(ar.signUp.start.title).toBe("إنشاء حساب");
    expect(JSON.stringify(ar)).not.toContain("أنشاء حساب");
  });
});

describe("Onboarding and the signed-in account", () => {
  it("asks a new Clerk user for a role and the terms, then opens the space", async () => {
    const user = userEvent.setup();
    let onboarded = false;
    const calls = server({
      "GET /api/v2/me/account": () => (onboarded ? [200, candidate] : onboardingRequired(undefined)),
      "POST /api/v2/onboarding": () => {
        onboarded = true;
        return [201, candidate];
      },
      "GET /api/v2/me/consents": () => [200, consents],
    });
    renderAt("/account");
    expect(await screen.findByRole("heading", { level: 1, name: "Quel espace voulez-vous ouvrir ?" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Ouvrir mon espace" }));
    expect(await screen.findByText("Cette case est nécessaire pour créer un compte.")).toBeInTheDocument();
    expect(calls.some((call) => call.path === "/api/v2/onboarding")).toBe(false);
    await user.click(screen.getByRole("radio", { name: /Je suis candidat·e/ }));
    await user.click(screen.getByRole("checkbox", { name: /J'accepte les conditions d'utilisation/ }));
    await user.click(screen.getByRole("checkbox", { name: "Recevoir des nouvelles du produit (facultatif)" }));
    await user.click(screen.getByRole("button", { name: "Ouvrir mon espace" }));
    expect(await screen.findByText("Espace candidat")).toBeInTheDocument();
    const sent = calls.find((call) => call.method === "POST" && call.path === "/api/v2/onboarding");
    expect(sent?.body).toEqual({ role: "candidate", locale: "fr", accept_terms: true, marketing: true });
    // Identity travels as Clerk's session token, never as a cookie, and no CSRF token exists.
    expect(calls.filter((call) => call.path.startsWith("/api/v2/")).every((call) => call.authorization === "Bearer test-session-token" && call.csrf === null && call.credentials === "omit")).toBe(true);
  });

  it("explains why onboarding was refused", async () => {
    const user = userEvent.setup();
    server({
      "GET /api/v2/me/account": onboardingRequired,
      "POST /api/v2/onboarding": () => [409, { detail: { code: "email_in_use", message: "x" } }],
    });
    renderAt("/onboarding");
    await user.click(await screen.findByRole("radio", { name: /Je recrute/ }));
    await user.click(screen.getByRole("checkbox", { name: /J'accepte les conditions d'utilisation/ }));
    await user.click(screen.getByRole("button", { name: "Ouvrir mon espace" }));
    expect(await screen.findByText("Cette adresse est déjà utilisée par un autre compte.")).toBeInTheDocument();
  });

  it("asks Clerk for a fresh token once when the API says the session expired", async () => {
    let answers = 0;
    const calls = server({
      "GET /api/v2/me/account": () => (++answers === 1 ? [401, { detail: { code: "not_authenticated", message: "x" } }] : [200, candidate]),
      "GET /api/v2/me/consents": () => [200, consents],
    });
    renderAt("/account");
    expect(await screen.findByText("Espace candidat")).toBeInTheDocument();
    expect(calls.filter((call) => call.path === "/api/v2/me/account").length).toBeGreaterThanOrEqual(2);
    expect(fakeClerk.tokens.fresh).toBeGreaterThanOrEqual(1);
  });

  it("lets a recruiter create an organization", async () => {
    const user = userEvent.setup();
    const calls = server({
      "GET /api/v2/me/account": () => [200, recruiter],
      "GET /api/v2/me/consents": () => [200, consents],
      "GET /api/v2/orgs": () => [200, []],
      "POST /api/v2/orgs": (body) => [201, { id: "o-1", name: body?.name, org_role: "owner", created_at: "2026-11-27T10:00:00Z", member_count: 1 }],
    });
    renderAt("/account");
    expect(await screen.findByText("Espace recruteur")).toBeInTheDocument();
    await user.type(await screen.findByLabelText("Nom de l'organisation"), "Fictional Hiring Co");
    await user.click(screen.getByRole("button", { name: "Créer l'organisation" }));
    const list = await screen.findByRole("list", { name: "Organisation" });
    expect(within(list).getByText("Fictional Hiring Co")).toBeInTheDocument();
    expect(within(list).getByText("1 membre")).toBeInTheDocument();
    expect(calls.find((call) => call.method === "POST" && call.path === "/api/v2/orgs")?.body).toEqual({ name: "Fictional Hiring Co" });
  });

  it("embeds Clerk's security settings, without Clerk's own deletion", async () => {
    server({ "GET /api/v2/me/account": () => [200, candidate], "GET /api/v2/me/consents": () => [200, consents] });
    renderAt("/account/security");
    expect(await screen.findByRole("heading", { name: "Connexion et sécurité" })).toBeInTheDocument();
    expect(await screen.findByTestId("clerk-user-profile")).toHaveAttribute("data-routing", "path");
  });

  it("signs out through Clerk and says so on the home page", async () => {
    const user = userEvent.setup();
    server({ "GET /api/v2/me/account": () => [200, candidate], "GET /api/v2/me/consents": () => [200, consents] });
    renderAt("/account");
    await user.click(await screen.findByRole("button", { name: "Se déconnecter" }));
    expect(fakeClerk.signOuts).toEqual([{ redirectUrl: "/welcome" }]);
    expect(await screen.findByText("Vous êtes déconnecté·e.")).toBeInTheDocument();
  });
});

describe("Account deletion", () => {
  it("asks Clerk to confirm the person's identity when the backend needs it, then lands on the home page", async () => {
    const user = userEvent.setup();
    let verified = false;
    fakeClerk.reverification.onVerified = () => {
      verified = true;
    };
    const calls = server({
      "GET /api/v2/me/account": () => [200, candidate],
      "GET /api/v2/me/consents": () => [200, consents],
      "DELETE /api/v2/me": () => (verified ? [204] : [403, { detail: { code: "reverification_required", message: "x" } }]),
    });
    renderAt("/account");
    const zone = (await screen.findByRole("heading", { name: "Supprimer mon compte" })).closest("section")!;
    expect(within(zone).getByText("Par sécurité, il peut vous être demandé de confirmer votre identité juste avant.")).toBeInTheDocument();
    await user.click(within(zone).getByRole("button", { name: "Supprimer définitivement mon compte" }));
    await waitFor(() => expect(fakeClerk.signOuts).toEqual([{ redirectUrl: "/welcome" }]));
    expect(fakeClerk.reverification.levels).toEqual(["first_factor"]);
    expect(calls.filter((call) => call.method === "DELETE").map((call) => call.body)).toEqual([undefined, undefined]);
  });

  it("keeps the account when the person cancels the confirmation", async () => {
    const user = userEvent.setup();
    fakeClerk.reverification.outcome = "cancelled";
    const calls = server({
      "GET /api/v2/me/account": () => [200, candidate],
      "GET /api/v2/me/consents": () => [200, consents],
      "DELETE /api/v2/me": () => [403, { detail: { code: "reverification_required", message: "x" } }],
    });
    renderAt("/account");
    const zone = (await screen.findByRole("heading", { name: "Supprimer mon compte" })).closest("section")!;
    await user.click(within(zone).getByRole("button", { name: "Supprimer définitivement mon compte" }));
    expect(await within(zone).findByText("Confirmation d'identité annulée. Le compte n'a pas été supprimé.")).toBeInTheDocument();
    expect(fakeClerk.signOuts).toEqual([]);
    expect(calls.filter((call) => call.method === "DELETE")).toHaveLength(1);
  });
});

describe("Claim links", () => {
  it("comes back to the claim link after onboarding, without storing or sending the token", async () => {
    const user = userEvent.setup();
    const storage = vi.spyOn(Storage.prototype, "setItem");
    fakeClerk.signOut();
    let onboarded = false;
    const calls = server({
      "POST /api/v2/claims/inspect": () => [200, { organization: "Fictional Hiring Co", job_title: "Backend Developer", expires_at: "2027-02-01T10:00:00Z" }],
      "GET /api/v2/me/account": () => (onboarded ? [200, candidate] : onboardingRequired(undefined)),
      "POST /api/v2/onboarding": () => {
        onboarded = true;
        return [201, candidate];
      },
      "GET /api/v2/me/consents": () => [200, consents],
    });
    renderAt("/claim?token=fictional-claim-token");
    await user.click(await screen.findByRole("link", { name: "Créer un compte candidat" }));
    expect(await screen.findByTestId("clerk-sign-up")).toBeInTheDocument();
    act(() => fakeClerk.signIn());  // Clerk finished the sign-up: our state leads to onboarding.
    await user.click(await screen.findByRole("radio", { name: /Je suis candidat·e/ }));
    await user.click(screen.getByRole("checkbox", { name: /J'accepte les conditions d'utilisation/ }));
    await user.click(screen.getByRole("button", { name: "Ouvrir mon espace" }));
    expect(await screen.findByRole("button", { name: "Revendiquer ce profil" })).toBeInTheDocument();
    expect(storage).not.toHaveBeenCalled();
    expect(calls.filter((call) => call.path === "/api/v2/claims/inspect").every((call) => call.body?.token === "fictional-claim-token")).toBe(true);
  });
});
