import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { i18n } from "../i18n";

type Handler = (body: Record<string, unknown> | undefined, query: URLSearchParams) => [number, unknown?];
interface Call { method: string; path: string; query: string; body?: Record<string, unknown> }

const recruiter = { id: "u-1", email: "rec@example.com", role: "recruiter", locale: "fr", email_verified: true, created_at: "2026-11-27T10:00:00Z", organizations: [{ id: "o-1", name: "Hiring Org", org_role: "owner" }] };
const consents = { current_policy_version: "2026-11-27", consents: [], history: [] };
const SOURCE = "Backend Developer\nRequired qualifications:\n- Python\n- Docker\nPreferred qualifications:\n- Kubernetes\n";
const requirements = [{ id: "req-001", text: "Python", category: "technical_skill", classification: "required" }];
const job = {
  id: "j-1", title: "Backend Developer", created_at: "2026-11-27T10:00:00Z", requirement_count: 1, criteria_confirmed_at: "2026-11-27T10:05:00Z", status: "open", visibility: "private",
  source_text: SOURCE, requirements, requirements_reviewed: true,
  analysis: { job: { title: "Backend Developer", company: null, location: null, employment_type: null, work_mode: null, metadata_evidence: {}, text: SOURCE, responsibilities: [] }, requirements: [], warnings: [], method: "deterministic-v1" },
};
const counts = (required: number, preferred: number, review: number) => ({ required_documented: required, required_total: 2, preferred_documented: preferred, preferred_total: 1, needs_review: review });
const stage = (id: string, key: string | null, position: number, name: string | null = null, count = 0) => ({ id, key, name, position, match_count: count });
const STAGES = [stage("s-new", "new", 1), stage("s-short", "shortlisted", 2), stage("s-int", "interview", 3), stage("s-dec", "decision", 4)];
const card = (id: string, alias: number) => ({ match_id: id, alias, source: "import", status: "current", counts: counts(alias === 1 ? 2 : 1, 0, 1), identity_revealed: false, stage_changed_at: "2026-11-27T11:00:00Z" });
const pipeline = (columns: Record<string, ReturnType<typeof card>[]>) => ({
  job_id: "j-1", notice: "moves_are_explicit_no_automatic_action", card_order: "time_in_stage_not_meaningful",
  columns: STAGES.map((item) => ({ stage: { ...item, match_count: (columns[item.id] ?? []).length }, cards: columns[item.id] ?? [] })),
});
const event = (from: string, to: string) => ({ id: `e-${from}-${to}`, at: "2026-11-27T12:00:00Z", actor_email: "rec@example.com", from_stage: { key: from, name: null }, to_stage: { key: to, name: null } });

function server(handlers: Record<string, Handler>): Call[] {
  const calls: Call[] = [];
  const all: Record<string, Handler> = {
    "GET /api/v2/me/account": () => [200, recruiter],
    "GET /api/v2/me/consents": () => [200, consents],
    "GET /api/v2/orgs/o-1/jobs/j-1": () => [200, job],
    "GET /api/v2/orgs/o-1/pipeline-stages": () => [200, STAGES],
    ...handlers,
  };
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? "GET";
    const parsed = new URL(url, "http://localhost");
    const body = typeof init.body === "string" ? JSON.parse(init.body) : undefined;
    calls.push({ method, path: parsed.pathname, query: parsed.search, body });
    const handler = all[`${method} ${parsed.pathname}`];
    const [status, data] = handler ? handler(body, parsed.searchParams) : [404, { detail: { code: "not_found", message: "Not found" } }];
    return new Response(data === undefined ? null : JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
  }));
  return calls;
}

const renderAt = (path: string) => render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>);
const column = (name: string) => screen.findByRole("region", { name });
const noteWith = (text: string) => screen.getAllByRole("note").find((note) => note.textContent?.includes(text)) as HTMLElement;

beforeEach(async () => {
  await i18n.changeLanguage("fr");
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Recruiter pipeline (phase 9)", () => {
  it("shows anonymous cards per stage, the explicit-move notice and a Decision column that does nothing", async () => {
    server({ "GET /api/v2/orgs/o-1/jobs/j-1/pipeline": () => [200, pipeline({ "s-new": [card("m-1", 1), card("m-2", 2)] })] });
    renderAt("/account/jobs/j-1/pipeline");
    const first = await column("À examiner");
    expect(within(first).getAllByRole("listitem").filter((item) => item.classList.contains("kanban-card")).map((item) => item.getAttribute("aria-label"))).toEqual(["Candidat·e A-1", "Candidat·e A-2"]);
    expect(within(first).getByLabelText("Candidat·e A-1")).toHaveTextContent("2/2 requis · 0/1 souhaités · 1 à interpréter");
    for (const name of ["Présélection", "Entretien", "Décision"]) expect(await column(name)).toBeInTheDocument();
    expect(await column("Décision")).toHaveTextContent("Aucun e-mail ni action vers le candidat");
    const notice = noteWith("Chaque déplacement");
    expect(notice).toHaveTextContent("Chaque déplacement est une action humaine explicite, journalisée avec son auteur et l'heure.");
    expect(notice).toHaveTextContent("pas même « Décision »");
    const board = screen.getByRole("region", { name: "Pipeline" });
    expect(board.textContent).not.toMatch(/\d+\s?%|score|n°\s*\d|#\d/i);
    expect(board.querySelectorAll("progress, meter").length).toBe(0);
    expect(screen.getByRole("navigation", { name: "Sections de l'offre" })).toBeInTheDocument();
  });

  it("moves a card with the keyboard menu, announces it and keeps the focus on that card", async () => {
    const user = userEvent.setup();
    const calls = server({
      "GET /api/v2/orgs/o-1/jobs/j-1/pipeline": () => [200, pipeline({ "s-new": [card("m-1", 1), card("m-2", 2)] })],
      "PATCH /api/v2/orgs/o-1/matches/m-2/stage": () => [200, { card: card("m-2", 2), event: event("new", "interview") }],
    });
    renderAt("/account/jobs/j-1/pipeline");
    const trigger = await screen.findByRole("button", { name: "Déplacer Candidat·e A-2 vers…" });
    trigger.focus();
    await user.keyboard("{ArrowDown}");
    const menu = await screen.findByRole("menu", { name: "Déplacer Candidat·e A-2 vers" });
    expect(within(menu).getAllByRole("menuitem").map((item) => item.textContent)).toEqual(["Présélection", "Entretien", "Décision"]);
    expect(within(menu).getByRole("menuitem", { name: "Présélection" })).toHaveFocus();
    await user.keyboard("{ArrowDown}{Enter}");
    await waitFor(() => expect(calls.find((call) => call.method === "PATCH")?.body).toEqual({ from_stage_id: "s-new", to_stage_id: "s-int" }));
    const interview = await column("Entretien");
    expect(await within(interview).findByLabelText("Candidat·e A-2")).toBeInTheDocument();
    expect(within(await column("À examiner")).queryByLabelText("Candidat·e A-2")).toBeNull();
    expect(screen.getByRole("status", { name: "" })).toHaveTextContent("Candidat·e A-2 déplacé·e de « À examiner » vers « Entretien ».");
    await waitFor(() => expect(within(interview).getByRole("button", { name: "Déplacer Candidat·e A-2 vers…" })).toHaveFocus());
    // Escape closes the menu without moving anyone.
    await user.keyboard("{ArrowDown}");
    await screen.findByRole("menu", { name: "Déplacer Candidat·e A-2 vers" });
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).toBeNull();
    // Clicking elsewhere closes it too, without moving anyone.
    await user.click(within(interview).getByRole("button", { name: "Déplacer Candidat·e A-2 vers…" }));
    await screen.findByRole("menu", { name: "Déplacer Candidat·e A-2 vers" });
    await user.click(screen.getByRole("heading", { name: "Entretien" }));
    expect(screen.queryByRole("menu")).toBeNull();
    expect(calls.filter((call) => call.method === "PATCH")).toHaveLength(1);
  });

  it("moves a card by drag and drop, and reloads on a concurrent move", async () => {
    let conflict = false;
    const calls = server({
      "GET /api/v2/orgs/o-1/jobs/j-1/pipeline": () => [200, pipeline(conflict ? { "s-short": [card("m-1", 1)] } : { "s-new": [card("m-1", 1)] })],
      "PATCH /api/v2/orgs/o-1/matches/m-1/stage": () => {
        conflict = true;
        return [409, { detail: { code: "stage_conflict", message: "moved" } }];
      },
    });
    renderAt("/account/jobs/j-1/pipeline");
    const cardItem = await within(await column("À examiner")).findByLabelText("Candidat·e A-1");
    const target = await column("Décision");
    const data = new Map<string, string>();
    const dataTransfer = { setData: (type: string, value: string) => data.set(type, value), getData: (type: string) => data.get(type) ?? "", effectAllowed: "", dropEffect: "" };
    fireEvent.dragStart(cardItem, { dataTransfer });
    fireEvent.dragOver(target, { dataTransfer });
    expect(target).toHaveClass("is-drop-target");
    fireEvent.drop(target, { dataTransfer });
    await waitFor(() => expect(calls.find((call) => call.method === "PATCH")?.body).toEqual({ from_stage_id: "s-new", to_stage_id: "s-dec" }));
    expect(await screen.findByText("Cette carte a été déplacée entre-temps : le pipeline a été rechargé.")).toBeInTheDocument();
    expect(await within(await column("Présélection")).findByLabelText("Candidat·e A-1")).toBeInTheDocument();
  });

  it("shows each card's history with its author and time", async () => {
    const user = userEvent.setup();
    server({
      "GET /api/v2/orgs/o-1/jobs/j-1/pipeline": () => [200, pipeline({ "s-int": [card("m-1", 1)] })],
      "GET /api/v2/orgs/o-1/matches/m-1/history": () => [200, { match_id: "m-1", entered_at: "2026-11-27T10:00:00Z", events: [event("new", "interview")] }],
    });
    renderAt("/account/jobs/j-1/pipeline");
    await user.click(await screen.findByRole("button", { name: "Historique de Candidat·e A-1" }));
    const history = await screen.findByRole("list", { name: "Historique des déplacements" });
    expect(history).toHaveTextContent("rec@example.com : « À examiner » → « Entretien »");
    expect(history).toHaveTextContent("entrée dans le pipeline, première étape (pas un déplacement)");
  });
});

describe("Comparison of two profiles (phase 9)", () => {
  const row = (text: string, a: string, b: string) => ({
    requirement_id: `req-${text}`, requirement_text: text, category: "technical_skill", classification: "required", origin: "qualification",
    job_evidence: [{ quote: text, start: SOURCE.indexOf(text), end: SOURCE.indexOf(text) + text.length }],
    a: { status: a, candidate_evidence: a === "documented" ? [{ field: "technical_skills[0].name", quote: text, unverified: true }] : [] },
    b: { status: b, candidate_evidence: b === "documented" ? [{ field: "technical_skills[0].name", quote: text, unverified: true }] : [] },
  });
  const ranking = {
    job_id: "j-1", notice: "documentary_coverage_not_competence_decision_is_human", sort_key: "", pending: 0, to_review: 0,
    groups: [
      { required_documented: 2, preferred_documented: 0, needs_review: 1, tie_order: "arrival_not_meaningful", entries: [{ match_id: "m-3", alias: 3, source: "import", counts: counts(2, 0, 1), identity_revealed: false }] },
      { required_documented: 1, preferred_documented: 0, needs_review: 1, tie_order: "arrival_not_meaningful", entries: [{ match_id: "m-1", alias: 1, source: "import", counts: counts(1, 0, 1), identity_revealed: false }] },
    ],
  };

  it("lists profiles by alias, puts both side by side and names no winner", async () => {
    const user = userEvent.setup();
    const calls = server({
      "GET /api/v2/orgs/o-1/jobs/j-1/ranking": () => [200, ranking],
      "GET /api/v2/orgs/o-1/jobs/j-1/compare": (_, query) => [200, {
        job_id: "j-1", notice: "side_by_side_no_winner", job_source_text: SOURCE, rows: [row("Python", "documented", "documented"), row("Docker", "documented", "not_documented")],
        a: { match_id: query.get("a"), alias: query.get("a") === "m-1" ? 1 : 3, source: "import", counts: counts(1, 0, 1), identity_revealed: false },
        b: { match_id: query.get("b"), alias: query.get("b") === "m-1" ? 1 : 3, source: "import", counts: counts(2, 0, 1), identity_revealed: false },
      }],
    });
    renderAt("/account/jobs/j-1/compare");
    const first = await screen.findByLabelText("Premier profil");
    // By alias, not in ranking order (A-3 is ranked first).
    expect(within(first).getAllByRole("option").map((option) => option.textContent)).toEqual(["Choisir…", "Candidat·e A-1", "Candidat·e A-3"]);
    await user.selectOptions(first, "m-1");
    await user.selectOptions(screen.getByLabelText("Second profil"), "m-3");
    const table = await screen.findByRole("table");
    expect(calls.find((call) => call.path.endsWith("/compare"))?.query).toBe("?a=m-1&b=m-3");
    expect(within(table).getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual(["Critère de l'offre", "Candidat·e A-1", "Candidat·e A-3"]);
    expect(within(table).getByRole("group", { name: "Candidat·e A-3 · Docker" })).toHaveTextContent("Non documenté");
    expect(noteWith("Comparaison côte à côte")).toHaveTextContent("Comparaison côte à côte, sans gagnant : aucun profil n'est mis en avant.");
    const page = document.body.textContent ?? "";
    expect(page).not.toMatch(/gagnant(?! :)|meilleur|score|\d+\s?%|recommand/i);
  });
});

describe("Evidence report and guided review (phase 9)", () => {
  const match = {
    match_id: "m-1", job_id: "j-1", alias: 1, source: "import", counts: counts(1, 0, 1), job_source_text: SOURCE, imported_profile_id: null, identity_revealed_at: null, reveal_reason: null, identity: null, technical_evidence: [],
    comparisons: [{ requirement_id: "req-001", requirement_text: "Python", original_requirement_text: "Python", category: "technical_skill", classification: "required", origin: "qualification", status: "documented", job_evidence: [{ quote: "Python", start: SOURCE.indexOf("Python"), end: SOURCE.indexOf("Python") + 6 }], candidate_evidence: [], explanation: "", review_notes: [] }],
  };
  const report = (status: string) => ({ id: "r-1", match_id: "m-1", status, locale: "fr", include_identity: false, page_count: status === "ready" ? 2 : null, error_code: null, created_at: "2026-11-30T10:00:00Z", completed_at: null, expires_at: "2026-12-30T10:00:00Z" });
  const steps = (status: string) => ["intake_validation", "candidate_preparation", "job_preparation", "evidence_comparison", "evidence_verification", "human_review", "final_report"].map((node, index) => ({
    node, status: status === "completed" || index < 5 ? "completed" : index === 5 ? "waiting_for_review" : "pending",
  }));
  const run = (status: string) => ({ id: "w-1", match_id: "m-1", status, current_node: status === "completed" ? "final_report" : "human_review", human_review_status: status === "completed" ? "acknowledged" : "required", steps: steps(status), errors: [], started_at: "2026-11-30T10:00:00Z", updated_at: "2026-11-30T10:00:00Z", acknowledged_at: status === "completed" ? "2026-11-30T10:05:00Z" : null, acknowledged_by_email: status === "completed" ? "rec@example.com" : null });

  it("requests an anonymous PDF, waits for the worker and offers the download", async () => {
    const user = userEvent.setup();
    let reports: ReturnType<typeof report>[] = [];
    const calls = server({
      "GET /api/v2/orgs/o-1/jobs/j-1/imports": () => [200, []],
      "GET /api/v2/orgs/o-1/jobs/j-1/review-queue": () => [200, []],
      "GET /api/v2/orgs/o-1/jobs/j-1/ranking": () => [200, { job_id: "j-1", notice: "", sort_key: "", pending: 0, to_review: 0, groups: [] }],
      "GET /api/v2/orgs/o-1/matches/m-1": () => [200, match],
      "GET /api/v2/orgs/o-1/matches/m-1/workflow": () => [200, { run: null }],
      "GET /api/v2/orgs/o-1/matches/m-1/reports": () => [200, reports],
      "POST /api/v2/orgs/o-1/matches/m-1/reports": () => {
        reports = [report("ready")];
        return [202, report("queued")];
      },
      "GET /api/v2/orgs/o-1/reports/r-1/pdf": () => [200, "%PDF-fictional"],
    });
    renderAt("/account/jobs/j-1?match=m-1");
    const tool = await screen.findByRole("group", { name: "Rapport de preuves (PDF)" });
    expect(tool).toHaveTextContent("Anonyme, sauf si l'identité a été révélée avant la demande. Conservé 30 jours.");
    await user.click(within(tool).getByRole("button", { name: "Générer le rapport PDF" }));
    expect(calls.find((call) => call.method === "POST" && call.path.endsWith("/reports"))?.body).toEqual({ locale: "fr" });
    // The PDF is fetched with the session token (ADR 0001: no cookie), then saved by the browser.
    const createObjectURL = vi.fn(() => "blob:report");
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL, revokeObjectURL: vi.fn() }));
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);  // jsdom cannot navigate.
    await user.click(await within(tool).findByRole("button", { name: "Télécharger le PDF (2 p.)" }));
    await waitFor(() => expect(createObjectURL).toHaveBeenCalledTimes(1));
    const [, init] = vi.mocked(fetch).mock.calls.find(([url]) => String(url).endsWith("/api/v2/orgs/o-1/reports/r-1/pdf")) ?? [];
    expect(new Headers(init?.headers).get("Authorization")).toBe("Bearer test-session-token");
    expect(tool).toHaveTextContent("anonyme");
  });

  it("starts the guided review, which waits for an explicit acknowledgment", async () => {
    const user = userEvent.setup();
    const calls = server({
      "GET /api/v2/orgs/o-1/jobs/j-1/imports": () => [200, []],
      "GET /api/v2/orgs/o-1/jobs/j-1/review-queue": () => [200, []],
      "GET /api/v2/orgs/o-1/jobs/j-1/ranking": () => [200, { job_id: "j-1", notice: "", sort_key: "", pending: 0, to_review: 0, groups: [] }],
      "GET /api/v2/orgs/o-1/matches/m-1": () => [200, match],
      "GET /api/v2/orgs/o-1/matches/m-1/reports": () => [200, []],
      "GET /api/v2/orgs/o-1/matches/m-1/workflow": () => [200, { run: null }],
      "POST /api/v2/orgs/o-1/matches/m-1/workflow": () => [201, run("waiting_for_review")],
      "POST /api/v2/orgs/o-1/matches/m-1/workflow/resume": () => [200, run("completed")],
    });
    renderAt("/account/jobs/j-1?match=m-1");
    const tool = await screen.findByRole("group", { name: "Revue guidée des preuves (LangGraph)" });
    await user.click(await within(tool).findByRole("button", { name: "Lancer la revue guidée" }));
    const graph = await within(tool).findByRole("list", { name: "Étapes du graphe" });
    expect(within(graph).getAllByRole("listitem").map((item) => item.textContent)).toEqual([
      "Contrôle de l'entrée · terminée", "Profil confirmé · terminée", "Critères confirmés · terminée", "Comparaison des preuves · terminée",
      "Vérification des preuves · terminée", "Revue humaine · en attente", "Rapport final · à venir",
    ]);
    const acknowledge = within(tool).getByRole("button", { name: "Accuser réception et terminer" });
    expect(acknowledge).toBeDisabled();
    await user.click(within(tool).getByRole("checkbox", { name: "J'ai examiné les preuves de chaque critère." }));
    await user.click(acknowledge);
    expect(calls.find((call) => call.path.endsWith("/workflow/resume"))?.body).toEqual({ acknowledged: true });
    expect(await within(tool).findByText(/Revue accusée le .* par rec@example\.com\./)).toBeInTheDocument();
    expect(within(tool).getByText("Terminée")).toBeInTheDocument();
  });
});
