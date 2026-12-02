import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { resetCsrf } from "../auth/api";
import type { NotificationItem, NotificationKind } from "../auth/api";
import { i18n } from "../i18n";

type Handler = (body: Record<string, unknown> | undefined) => [number, unknown?];
interface Call { method: string; path: string; query: string; body?: Record<string, unknown> }

const candidate = { id: "u-1", email: "juno@example.com", role: "candidate", locale: "fr", email_verified: true, created_at: "2026-11-27T10:00:00Z", organizations: [] };
const recruiter = { id: "u-2", email: "rec@example.com", role: "recruiter", locale: "fr", email_verified: true, created_at: "2026-11-27T10:00:00Z", organizations: [{ id: "o-1", name: "Hiring Org", org_role: "owner" }] };
const PURPOSES = ["processing", "recruiter_visibility", "model_assistance", "marketing", "notifications"];
const consents = (granted: string[] = ["processing"]) => ({
  current_policy_version: "2026-11-27",
  consents: PURPOSES.map((purpose) => ({ purpose, granted: granted.includes(purpose), policy_version: granted.includes(purpose) ? "2026-11-27" : null, granted_at: granted.includes(purpose) ? "2026-12-01T09:00:00Z" : null })),
  history: [],
});
const SOURCE = "Backend Developer\nRequired qualifications:\n- Python\n- Docker\n- Fluent English\nPreferred qualifications:\n- Kubernetes\n- FastAPI\n";
const span = (quote: string) => {
  const start = SOURCE.indexOf(quote);
  return { quote, start, end: start + quote.length };
};
const counts = (required: number, requiredTotal: number, preferred: number, preferredTotal: number, review: number) => ({ required_documented: required, required_total: requiredTotal, preferred_documented: preferred, preferred_total: preferredTotal, needs_review: review });
const entry = (id: string, title: string, value: ReturnType<typeof counts>, application: string | null = null) => ({ job_id: id, title, organization: "Hiring Org", published_at: "2026-12-01T10:00:00Z", counts: value, application });
// The API orders by what each offer leaves uncovered: 1/1 required (nothing uncovered) before 2/3.
const recommendations = {
  notice: "documentary_coverage_not_an_evaluation", sort_key: "required_missing_asc,preferred_missing_asc,needs_review_asc",
  cv_status: "confirmed", cv_version: { id: "v-1", number: 1 }, newer_version_to_confirm: false, public_offers: 3, pending: 0,
  groups: [
    { required_missing: 0, preferred_missing: 1, needs_review: 0, tie_order: "publication_not_meaningful", entries: [entry("j-3", "Platform Engineer", counts(1, 1, 0, 1, 0))] },
    { required_missing: 1, preferred_missing: 1, needs_review: 1, tie_order: "publication_not_meaningful", entries: [entry("j-1", "Backend Developer", counts(2, 3, 1, 2, 1)), entry("j-2", "Backend Engineer", counts(2, 3, 1, 2, 1), "discovery")] },
  ],
};
const statuses: Record<string, [string, string]> = { Python: ["required", "documented"], Docker: ["required", "documented"], "Fluent English": ["required", "needs_review"], Kubernetes: ["preferred", "not_documented"], FastAPI: ["preferred", "documented"] };
const comparisons = Object.entries(statuses).map(([text, [classification, status]], index) => ({
  requirement_id: `req-00${index + 1}`, requirement_text: text, original_requirement_text: text, category: text === "Fluent English" ? "language" : "technical_skill", classification, origin: "qualification",
  status, job_evidence: [span(text)], explanation: "fixed", review_notes: [],
  candidate_evidence: status === "documented" ? [{ field: "technical_skills[0].name", quote: text, unverified: true, excerpt: { quote: text, start: 0, end: text.length } }] : [],
}));
const recommendation = (application: { id: string; source: string; created_at: string } | null = null) => ({
  job_id: "j-1", title: "Backend Developer", organization: "Hiring Org", published_at: "2026-12-01T10:00:00Z", source_text: SOURCE, cv_version: { id: "v-1", number: 1 },
  counts: { ...counts(2, 3, 1, 2, 1), unspecified_documented: 0, unspecified_total: 0 }, comparisons, technical_evidence: [], warnings: [],
  gaps: [{ requirement_id: "req-004", requirement_text: "Kubernetes", category: "technical_skill", classification: "preferred", status: "not_documented", kind: "add_if_true", section: "technical_skills", reason: null }],
  application, method: "qualification-document-checklist-v1", notice: "documentary_coverage_not_an_evaluation",
});
const notification = (id: string, kind: NotificationKind, extra: Partial<NotificationItem> = {}): NotificationItem => ({
  id, kind, created_at: "2026-12-01T10:30:00Z", read_at: null, job_id: "j-1", job_title: "Backend Developer", organization: "Hiring Org", still_public: true, match_id: null, alias: null, counts: null, ...extra,
});
const job = {
  id: "j-1", title: "Backend Developer", created_at: "2026-11-27T10:00:00Z", requirement_count: 5, criteria_confirmed_at: "2026-11-27T10:05:00Z", status: "open", visibility: "public",
  source_text: SOURCE, requirements: [], requirements_reviewed: true,
  analysis: { job: { title: "Backend Developer", company: null, location: null, employment_type: null, work_mode: null, metadata_evidence: {}, text: SOURCE, responsibilities: [] }, requirements: [], warnings: [], method: "deterministic-v1" },
};
const discovery = (entries: { coverage_id: string; alias: number; counts: ReturnType<typeof counts> }[]) => ({
  job_id: "j-1", notice: "documentary_coverage_not_competence_decision_is_human", sort_key: "required_documented_desc,preferred_documented_desc,needs_review_asc", scope: "opt_in_candidates_anonymous", pending: 0,
  groups: entries.length ? [{ required_documented: entries[0].counts.required_documented, preferred_documented: entries[0].counts.preferred_documented, needs_review: entries[0].counts.needs_review, tie_order: "arrival_not_meaningful", entries }] : [],
});

function server(account: typeof candidate | typeof recruiter, handlers: Record<string, Handler>): Call[] {
  const calls: Call[] = [];
  const all: Record<string, Handler> = {
    "GET /api/v2/auth/csrf": () => [200, { csrf_token: "csrf-token" }],
    "GET /api/v2/auth/me": () => [200, account],
    "GET /api/v2/me/consents": () => [200, consents()],
    "GET /api/v2/me/notifications": () => [200, { enabled: false, unread: 0, items: [] }],
    "GET /api/v2/candidate/overview": () => [200, { cv_versions: 1, current_version: null, targets: 0, confirmed_targets: 0, recruiter_visibility: false, original_storage_available: false, next_step: "add_target" }],
    ...handlers,
  };
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? "GET";
    const parsed = new URL(url, "http://localhost");
    const body = typeof init.body === "string" ? JSON.parse(init.body) : undefined;
    calls.push({ method, path: parsed.pathname, query: parsed.search, body });
    const handler = all[`${method} ${parsed.pathname}`];
    const [status, data] = handler ? handler(body) : [404, { detail: { code: "not_found", message: "Not found" } }];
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

describe("Candidate recommendations (phase 10)", () => {
  it("lists public offers in the API's order with counts linked to their evidence, never a percentage", async () => {
    server(candidate, { "GET /api/v2/me/recommendations": () => [200, recommendations] });
    renderAt("/account/recommendations");
    const list = await screen.findByRole("list", { name: "Offres recommandées" });
    const rows = within(list).getAllByRole("listitem").filter((item) => item.classList.contains("recommendation-row"));
    expect(rows.map((row) => row.getAttribute("aria-label"))).toEqual(["Platform Engineer", "Backend Developer", "Backend Engineer"]);
    expect(within(list).getByText("Mêmes critères non couverts · ordre de publication, non significatif")).toBeInTheDocument();
    expect(within(rows[0]).getByRole("group", { name: "Décompte · Platform Engineer" })).toHaveTextContent("1/1 requis · 0/1 souhaités · 0 à interpréter");
    expect(within(rows[1]).getByRole("group", { name: "Décompte · Backend Developer" })).toHaveTextContent("2/3 requis · 1/2 souhaités · 1 à interpréter");
    expect(within(rows[1]).getByRole("link", { name: "Voir les preuves de « Backend Developer » : 2/3 requis" })).toHaveAttribute("href", "/account/recommendations/j-1?filter=required");
    expect(within(rows[2]).getByText("Ajouté·e par l'organisation")).toBeInTheDocument();
    const notice = screen.getAllByRole("note").find((note) => note.textContent?.includes("pas une évaluation")) as HTMLElement;
    expect(notice).toHaveTextContent("aucun score ni pourcentage");
    expect(notice).toHaveTextContent("pour ne pas favoriser les offres longues");
    const section = screen.getByRole("region", { name: "Offres publiques recommandées" });
    expect(section.textContent).not.toMatch(/\d+\s?%|score :|match à/i);
    expect(section.querySelectorAll("progress, meter").length).toBe(0);
    expect(screen.getByRole("navigation", { name: "Espace candidat" })).toHaveTextContent("Recommandations");
  });

  it("asks for a confirmed CV first", async () => {
    server(candidate, { "GET /api/v2/me/recommendations": () => [200, { ...recommendations, cv_status: "missing", cv_version: null, groups: [] }] });
    renderAt("/account/recommendations");
    expect(await screen.findByText(/Déposez puis confirmez votre CV pour voir la couverture de chaque offre publique\./)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Aller à mon CV" })).toHaveAttribute("href", "/account/cv");
  });

  it("opens the evidence filtered by the clicked count, shows the gaps and applies on request", async () => {
    const user = userEvent.setup();
    let applied = false;
    const calls = server(candidate, {
      "GET /api/v2/me/recommendations/j-1": () => [200, recommendation(applied ? { id: "m-1", source: "application", created_at: "2026-12-01T11:00:00Z" } : null)],
      "POST /api/v2/me/applications": () => {
        applied = true;
        return [201, { id: "m-1", job_id: "j-1", job_title: "Backend Developer", organization: "Hiring Org", created_at: "2026-12-01T11:00:00Z", visible_to_recruiters: true, source: "application" }];
      },
    });
    renderAt("/account/recommendations/j-1?filter=required");
    const coverage = await screen.findByRole("region", { name: "Couverture documentaire" });
    expect(within(coverage).getByRole("button", { name: "Afficher : 2/3 requis" })).toHaveAttribute("aria-pressed", "true");
    expect(within(coverage).getAllByRole("article").map((item) => item.getAttribute("aria-label"))).toEqual(["Python", "Docker", "Fluent English"]);
    expect(screen.getByRole("region", { name: "Écarts" })).toHaveTextContent("Kubernetes");
    await user.click(screen.getByRole("button", { name: "Postuler à cette offre" }));
    await waitFor(() => expect(calls.find((call) => call.method === "POST" && call.path === "/api/v2/me/applications")?.body).toEqual({ job_id: "j-1" }));
    expect(await screen.findByRole("button", { name: "Me retirer de cette offre" })).toBeInTheDocument();
    expect(screen.getByText(/Candidature envoyée le/)).toBeInTheDocument();
  });

  it("explains that applying needs the visibility consent", async () => {
    const user = userEvent.setup();
    server(candidate, {
      "GET /api/v2/me/recommendations/j-1": () => [200, recommendation()],
      "POST /api/v2/me/applications": () => [409, { detail: { code: "consent_required", message: "Turn on visibility first." } }],
    });
    renderAt("/account/recommendations/j-1");
    await user.click(await screen.findByRole("button", { name: "Postuler à cette offre" }));
    expect(await screen.findByText(/Activez d'abord « Visibilité auprès des recruteurs » dans l'aperçu\./)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Activer la visibilité dans l'aperçu" })).toHaveAttribute("href", "/account");
  });
});

describe("In-app notifications (phase 10)", () => {
  it("creates nothing until the person opts in, and the switch grants or withdraws the consent", async () => {
    const user = userEvent.setup();
    let enabled = false;
    const calls = server(candidate, {
      "GET /api/v2/me/notifications": () => [200, { enabled, unread: 0, items: [] }],
      "GET /api/v2/me/consents": () => [200, consents(enabled ? ["processing", "notifications"] : ["processing"])],
      "PUT /api/v2/me/consents/notifications": (body) => {
        enabled = Boolean(body?.granted);
        return [200, consents(enabled ? ["processing", "notifications"] : ["processing"])];
      },
    });
    renderAt("/account/notifications");
    const toggle = await screen.findByRole("switch", { name: "Recevoir des notifications dans l'application" });
    await waitFor(() => expect(toggle).not.toBeDisabled());
    expect(toggle).not.toBeChecked();
    expect(screen.getByText("Désactivées : aucune notification n'est créée pour vous.")).toBeInTheDocument();
    expect(screen.getByText(/aucun e-mail n'est envoyé/)).toBeInTheDocument();
    await user.click(toggle);
    await waitFor(() => expect(calls.find((call) => call.method === "PUT")?.body).toEqual({ granted: true }));
    await waitFor(() => expect(screen.getByRole("switch", { name: "Recevoir des notifications dans l'application" })).toBeChecked());
    expect(screen.getByText(/Activées depuis le/)).toBeInTheDocument();
  });

  it("lists notifications with their counts, marks them read and deletes them; the bell shows the unread count", async () => {
    const user = userEvent.setup();
    let items = [
      notification("n-1", "offer_published", { counts: counts(2, 3, 1, 2, 1) }),
      notification("n-2", "profile_added", { read_at: "2026-12-01T11:00:00Z", match_id: "m-1" }),
    ];
    const calls = server(candidate, {
      "GET /api/v2/me/notifications": () => [200, { enabled: true, unread: items.filter((item) => !item.read_at).length, items }],
      "GET /api/v2/me/consents": () => [200, consents(["processing", "notifications"])],
      "POST /api/v2/me/notifications/n-1/read": () => {
        items = items.map((item) => (item.id === "n-1" ? { ...item, read_at: "2026-12-01T12:00:00Z" } : item));
        return [204];
      },
      "DELETE /api/v2/me/notifications/n-2": () => {
        items = items.filter((item) => item.id !== "n-2");
        return [204];
      },
    });
    renderAt("/account/notifications");
    expect(await screen.findByRole("link", { name: "Notifications · 1 non lue" })).toHaveAttribute("href", "/account/notifications");
    const list = await screen.findByRole("list", { name: "Notifications" });
    const published = within(list).getByRole("listitem", { name: "Nouvelle offre publique : « Backend Developer » (Hiring Org)" });
    expect(published).toHaveTextContent("Non lue");
    expect(published).toHaveTextContent("Couverture de votre CV : 2/3 requis · 1/2 souhaités · 1 à interpréter");
    expect(within(published).getByRole("link", { name: "Voir l'offre et ses preuves" })).toHaveAttribute("href", "/account/recommendations/j-1");
    expect(within(list).getByRole("listitem", { name: "Hiring Org a ajouté votre profil, anonyme, au pipeline de l'offre « Backend Developer »." })).not.toHaveTextContent("Non lue");
    expect(list.textContent).not.toMatch(/\d+\s?%/);

    await user.click(within(published).getByRole("button", { name: /^Marquer comme lue · / }));
    await waitFor(() => expect(calls.some((call) => call.method === "POST" && call.path === "/api/v2/me/notifications/n-1/read")).toBe(true));
    await waitFor(() => expect(screen.getByRole("link", { name: "Notifications" })).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /^Supprimer · Hiring Org a ajouté/ }));
    await waitFor(() => expect(within(screen.getByRole("list", { name: "Notifications" })).getAllByRole("listitem")).toHaveLength(1));
  });

  it("adds the notifications purpose to the consents panel, separate from the others", async () => {
    const user = userEvent.setup();
    const calls = server(recruiter, {
      "GET /api/v2/orgs": () => [200, [{ id: "o-1", name: "Hiring Org", org_role: "owner", created_at: "2026-11-27T10:00:00Z", member_count: 1 }]],
      "PUT /api/v2/me/consents/notifications": () => [200, consents(["processing", "notifications"])],
    });
    renderAt("/account");
    const toggle = await screen.findByRole("switch", { name: "Notifications dans l'application" });
    expect(toggle).not.toBeChecked();
    expect(screen.getByRole("switch", { name: "Nouvelles du produit" })).not.toBeChecked();
    await user.click(toggle);
    await waitFor(() => expect(calls.find((call) => call.method === "PUT" && call.path === "/api/v2/me/consents/notifications")?.body).toEqual({ granted: true }));
    expect(await screen.findByRole("switch", { name: "Notifications dans l'application" })).toBeChecked();
  });
});

describe("Recruiter discovery (phase 10)", () => {
  it("shows opted-in profiles anonymously, opens their evidence and adds one on explicit request", async () => {
    const user = userEvent.setup();
    let entries = [
      { coverage_id: "c-1", alias: 1, counts: counts(2, 3, 1, 2, 1) },
      { coverage_id: "c-2", alias: 2, counts: counts(2, 3, 1, 2, 1) },
    ];
    const calls = server(recruiter, {
      "GET /api/v2/orgs/o-1/jobs/j-1": () => [200, job],
      "GET /api/v2/orgs/o-1/jobs/j-1/discovery": () => [200, discovery(entries)],
      "GET /api/v2/orgs/o-1/discovery/c-2": () => [200, { coverage_id: "c-2", job_id: "j-1", alias: 2, counts: counts(2, 3, 1, 2, 1), comparisons, technical_evidence: [], job_source_text: SOURCE }],
      "POST /api/v2/orgs/o-1/discovery/c-2/add": () => {
        entries = entries.filter((item) => item.coverage_id !== "c-2");
        return [201, { match_id: "m-9", alias: 3, source: "discovery" }];
      },
    });
    renderAt("/account/jobs/j-1/discover");
    const list = await screen.findByRole("list", { name: "Profils découverts" });
    expect(within(list).getByText("Même couverture · ordre d'arrivée, non significatif")).toBeInTheDocument();
    expect(within(list).getAllByText(/^Profil D-\d$/).map((item) => item.textContent)).toEqual(["Profil D-1", "Profil D-2"]);
    const region = screen.getByRole("region", { name: "Découvrir des profils" });
    expect(region).toHaveTextContent("Seul·es les candidat·es qui ont activé « Visibilité auprès des recruteurs » apparaissent, sans identité.");
    expect(region).toHaveTextContent("Aucune action automatique : chaque ajout au pipeline est votre choix, profil par profil.");
    expect(region.textContent).not.toMatch(/@|\d+\s?%|score\s*:/i); // « Aucun score. » is the notice itself.
    expect(screen.getByRole("navigation", { name: "Sections de l'offre" })).toHaveTextContent("Découvrir des profils");

    await user.click(within(list).getAllByRole("group", { name: "Profil D-2" })[0].querySelector("button") as HTMLButtonElement);
    const panel = await screen.findByRole("region", { name: "Preuves · Profil D-2" });
    expect(within(panel).getAllByRole("article").map((item) => item.getAttribute("aria-label"))).toEqual(["Python", "Docker", "Fluent English"]);
    expect(within(panel).getByText(/aucun e-mail n'est envoyé/)).toBeInTheDocument();
    await user.click(within(panel).getByRole("button", { name: "Ajouter au pipeline de l'offre" }));
    expect(await screen.findByText(/Profil D-2 ajouté au pipeline sous l'alias Candidat·e A-3\./)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Voir le pipeline" })).toHaveAttribute("href", "/account/jobs/j-1/pipeline");
    expect(calls.filter((call) => call.method === "POST" && call.path.endsWith("/add"))).toHaveLength(1);
    await waitFor(() => expect(within(screen.getByRole("list", { name: "Profils découverts" })).queryByText("Profil D-2")).not.toBeInTheDocument());
  });

  it("explains that discovery needs an open, public offer", async () => {
    server(recruiter, {
      "GET /api/v2/orgs/o-1/jobs/j-1": () => [200, { ...job, visibility: "private" }],
      "GET /api/v2/orgs/o-1/jobs/j-1/discovery": () => [409, { detail: { code: "offer_not_public", message: "Discovery only covers open, public offers." } }],
    });
    renderAt("/account/jobs/j-1/discover");
    expect(await screen.findByText(/La découverte ne porte que sur des offres ouvertes et publiques, celles que les candidat·es voient aussi/)).toBeInTheDocument();
  });
});
