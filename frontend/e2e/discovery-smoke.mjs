import assert from "node:assert/strict";
import { chromium } from "playwright";
import { completeSecondFactor } from "./mfa.mjs";

// Phase 10 against the real stack (nginx -> FastAPI -> PostgreSQL, worker, Mailpit):
// recommendations ordered by what each offer leaves uncovered (never a proportion) with their evidence,
// anonymous discovery limited to candidates who opted in to recruiter visibility,
// immediate withdrawal, an explicit addition to the pipeline, in-app notifications only
// under an explicit and revocable opt-in, and no e-mail at all. Fictional data only.
const base = process.env.APP_URL ?? "http://host.docker.internal:5173";
const mailpit = process.env.MAILPIT_URL ?? "http://host.docker.internal:8025";
const run = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
const password = "a long fictional passphrase for e2e";
const organization = `Fictional Discovery Co ${run}`;
const BACKEND = "Backend Developer\nRequired qualifications:\n- Python\n- Docker\n- Fluent English\nPreferred qualifications:\n- Kubernetes\n- FastAPI\nTechnical environment: PostgreSQL, Redis\n";
const PLATFORM = "Platform Engineer\nRequired qualifications:\n- Docker\nPreferred qualifications:\n- Kubernetes\n";
const CLOUD = "Cloud Engineer\nRequired qualifications:\n- Docker\nPreferred qualifications:\n- Kubernetes\n";
const IDENTITY = /Discovery Person|@example\.com|\+212|Fictional College|\b2019\b|\b2022\b/;
const cv = (number, skills) => `<html><body style="font-family:Arial;font-size:13px"><div style="white-space:pre-line">Name: Discovery Person ${number}
Email: discovery${number}-${run}@example.com
Phone: +212 622 000 ${String(number).padStart(3, "0")}
Technical Skills
${skills.join(", ")}
Education
Degree: BSc
Institution: Fictional College ${number}
Field of study: Computer Science
Start date: 2019
End date: 2022
Languages
English: Fluent</div></body></html>`;

const browser = await chromium.launch({ headless: true });
const pageErrors = [];
const externalRequests = [];
const cspViolations = [];
async function newPage() {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const page = await context.newPage();
  page.setDefaultTimeout(30000);
  page.on("pageerror", (error) => pageErrors.push(error.message));
  page.on("console", (message) => {
    if (/Content Security Policy/i.test(message.text())) cspViolations.push(message.text());
  });
  page.on("request", (request) => {
    if (/^https?:/.test(request.url()) && new URL(request.url()).origin !== new URL(base).origin) externalRequests.push(request.url());
  });
  return page;
}

async function verificationToken(address) {
  for (let attempt = 0; attempt < 40; attempt += 1) {
    const { messages = [] } = await (await fetch(`${mailpit}/api/v1/search?query=${encodeURIComponent(`to:"${address}"`)}`)).json();
    for (const summary of messages) {
      const match = (await (await fetch(`${mailpit}/api/v1/message/${summary.ID}`)).json()).Text?.match(/\/verify-email\?token=([A-Za-z0-9_-]+)/);
      if (match) return match[1];
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error(`No verification e-mail for ${address}`);
}
const mailCount = async () => (await (await fetch(`${mailpit}/api/v1/messages?limit=1`)).json()).total;
const text = async (locator) => (await locator.textContent()).replace(/\s+/g, " ").trim();

async function signUp(page, role, email) {
  await page.goto(`${base}/register/${role}`);
  await page.getByLabel("Adresse e-mail", { exact: true }).fill(email);
  await page.getByLabel("Mot de passe", { exact: true }).fill(password);
  await page.getByRole("checkbox", { name: /^J'accepte/ }).check();
  await page.getByRole("button", { name: "Créer mon compte", exact: true }).click();
  await page.getByRole("heading", { name: "Vérifiez votre boîte de réception", exact: true }).waitFor();
  await page.goto(`${base}/verify-email?token=${await verificationToken(email)}`);
  await page.getByRole("button", { name: "Confirmer mon adresse", exact: true }).click();
  await page.getByText("Adresse confirmée. Vous pouvez vous connecter.", { exact: true }).waitFor();
  await page.goto(`${base}/login`);
  await page.getByLabel("Adresse e-mail", { exact: true }).fill(email);
  await page.getByLabel("Mot de passe", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Se connecter", exact: true }).click();
  await completeSecondFactor(page, email);
}

async function confirmedCv(page, number, skills) {
  const renderer = await page.context().newPage();
  await renderer.setContent(cv(number, skills));
  const pdf = await renderer.pdf({ format: "A4" });
  await renderer.close();
  await page.goto(`${base}/account/cv`);
  await page.getByLabel("Fichier PDF", { exact: true }).setInputFiles({ name: `discovery-${number}.pdf`, mimeType: "application/pdf", buffer: pdf });
  await page.getByRole("button", { name: "Déposer cette version", exact: true }).click();
  const review = page.getByRole("region", { name: "Revoir la version 1" });
  await review.getByRole("checkbox", { name: "J'ai relu les avertissements et vérifié mon profil." }).check();
  await review.getByRole("button", { name: "Confirmer ce profil", exact: true }).click();
  await review.getByText("Profil confirmé. Il sert désormais à la couverture de vos offres.").waitFor();
}

async function setVisible(page, visible) {
  await page.goto(`${base}/account`);
  await page.getByRole("switch", { name: visible ? "Non visible" : "Visible par les recruteurs" }).click();
  await page.getByRole("switch", { name: visible ? "Visible par les recruteurs" : "Non visible" }).waitFor();
}

async function setNotifications(page, on) {
  await page.goto(`${base}/account/notifications`);
  const toggle = page.getByRole("switch", { name: "Recevoir des notifications dans l'application", exact: true });
  await page.getByRole("status").filter({ hasText: /^(Activées depuis|Désactivées)/ }).waitFor();
  for (let attempt = 0; attempt < 100 && !(await toggle.isEnabled()); attempt += 1) await page.waitForTimeout(100);
  if ((await toggle.isChecked()) !== on) await toggle.click();
  await page.getByRole("status").filter({ hasText: on ? /^Activées depuis/ : /^Désactivées/ }).waitFor();
}

async function newOffer(page, source) {
  await page.goto(`${base}/account/jobs`);
  await page.getByLabel("Texte de l'offre (français ou anglais)").fill(source);
  await page.getByRole("button", { name: "Analyser l'offre", exact: true }).click();
  await page.getByRole("button", { name: "Confirmer les critères", exact: true }).click();
  await page.getByText("Confirmez les critères pour importer des CV et lire le classement.").waitFor({ state: "detached" });
  await page.getByRole("button", { name: "Ouvrir l'offre", exact: true }).click();
  await page.getByRole("button", { name: "Rendre publique", exact: true }).click();
  await page.getByRole("button", { name: "Rendre privée", exact: true }).waitFor();
  return page.url();
}

// The recommendations and the discovery poll by themselves while the worker computes; reload as a fallback.
async function waitFor(page, check, label) {
  for (let attempt = 1; attempt <= 120; attempt += 1) {
    if (await check()) return;
    await page.waitForTimeout(500);
    if (attempt % 20 === 0) await page.reload();
  }
  throw new Error(`timed out: ${label}`);
}

// Lists are read in one snapshot: they re-render while the worker computes or after an addition.
// Only this run's offers: other public offers may exist on the platform.
async function recommendationRows(page) {
  const rows = await page.getByRole("list", { name: "Offres recommandées" }).locator(".recommendation-row")
    .evaluateAll((items) => items.map((row) => ({ title: row.getAttribute("aria-label"), text: row.textContent ?? "", counts: (row.querySelector(".recommendation-counts")?.textContent ?? "").replace(/\s+/g, " ").trim() })));
  return rows.filter((row) => row.text.includes(organization)).map(({ title, counts }) => ({ title, counts }));
}

// Best-effort cleanup through the API when a run stops early, so no fictional account is left behind.
async function deleteThroughApi(page) {
  try {
    const { csrf_token: token } = await (await page.request.get(`${base}/api/v2/auth/csrf`)).json();
    await page.request.delete(`${base}/api/v2/me`, { data: { password }, headers: { "X-CSRF-Token": token } });
  } catch {
    /* The account is already gone, or the page was never signed in. */
  }
}

async function discoveredRows(page) {
  if ((await page.getByText(/en cours de calcul/).count()) > 0) return [];
  return page.getByRole("list", { name: "Profils découverts" }).locator(".ranking-row")
    .evaluateAll((rows) => rows.map((row) => ({
      alias: (row.querySelector(".ranking-alias")?.textContent ?? "").replace(/\s+/g, " ").trim(),
      counts: (row.querySelector(".ranking-counts")?.textContent ?? "").replace(/\s+/g, " ").trim(),
    })));
}

const pages = [];
try {
  // Recruiter: organization, then a first open and public offer.
  const recruiter = await newPage();
  pages.push(recruiter);
  await signUp(recruiter, "recruiter", `discovery-recruiter-${run}@example.com`);
  await recruiter.getByLabel("Nom de l'organisation", { exact: true }).fill(organization);
  await recruiter.getByRole("button", { name: "Créer l'organisation", exact: true }).click();
  await recruiter.getByRole("list", { name: "Organisation" }).getByText(organization, { exact: true }).waitFor();
  const backendUrl = await newOffer(recruiter, BACKEND);

  // Three registered candidates: A opts in to visibility and notifications, B to visibility only, C to nothing.
  const [a, b, c] = [await newPage(), await newPage(), await newPage()];
  pages.push(a, b, c);
  await signUp(a, "candidate", `discovery-a-${run}@example.com`);
  await confirmedCv(a, 1, ["Python", "Docker", "FastAPI"]);
  await setVisible(a, true);
  await setNotifications(a, true);
  await signUp(b, "candidate", `discovery-b-${run}@example.com`);
  await confirmedCv(b, 2, ["Python"]);
  await setVisible(b, true);
  await signUp(c, "candidate", `discovery-c-${run}@example.com`);
  await confirmedCv(c, 3, ["Docker", "Kubernetes"]);
  const mailsBefore = await mailCount();

  // A second offer, published after A's opt-in.
  const platformUrl = await newOffer(recruiter, PLATFORM);

  // Recommendations: what each offer leaves uncovered decides (1/1 comes before 2/3), never a proportion.
  await a.goto(`${base}/account/recommendations`);
  await waitFor(a, async () => (await recommendationRows(a)).length === 2, "two recommendations");
  const recommended = await recommendationRows(a);
  assert.deepEqual(recommended.map((row) => row.title), ["Platform Engineer", "Backend Developer"]);
  assert.equal(recommended[0].counts, "1/1 requis · 0/1 souhaités · 0 à interpréter");
  assert.equal(recommended[1].counts, "2/3 requis · 1/2 souhaités · 1 à interpréter");
  const section = a.getByRole("region", { name: "Offres publiques recommandées" });
  assert.match(await text(section.getByRole("note")), /Couverture documentaire, pas une évaluation : aucun score ni pourcentage\. Le tri compte les critères que chaque offre laisse non couverts, et non ceux qu'elle documente, pour ne pas favoriser les offres longues\./);
  assert.ok(!/\d+\s?%|score\s*:|match à/i.test(await section.textContent()), "no percentage or score");
  // Each count opens its evidence, criterion by criterion.
  await a.getByRole("link", { name: "Voir les preuves de « Backend Developer » : 2/3 requis", exact: true }).click();
  const coverage = a.getByRole("region", { name: "Couverture documentaire", exact: true });
  await coverage.getByRole("article").first().waitFor();
  assert.equal(await coverage.getByRole("button", { name: "Afficher : 2/3 requis", exact: true }).getAttribute("aria-pressed"), "true");
  assert.deepEqual(await coverage.getByRole("article").evaluateAll((items) => items.map((item) => item.getAttribute("aria-label"))), ["Python", "Docker", "Fluent English"]);
  await a.getByRole("region", { name: "Écarts", exact: true }).getByText("Kubernetes").waitFor();

  // Notifications: only the offer published after the opt-in, with its counts; in the application only.
  await a.goto(`${base}/account/notifications`);
  const list = a.getByRole("list", { name: "Notifications", exact: true });
  await list.waitFor();
  assert.equal(await list.getByRole("listitem").count(), 1, "the offer published before the opt-in is not announced");
  const announced = list.getByRole("listitem", { name: `Nouvelle offre publique : « Platform Engineer » (${organization})`, exact: true });
  assert.match(await text(announced), /Non lue/);
  assert.match(await text(announced), /Couverture de votre CV : 1\/1 requis · 0\/1 souhaités · 0 à interpréter/);
  await a.getByRole("link", { name: "Notifications · 1 non lue", exact: true }).waitFor();

  // Discovery: B and A only (C never opted in), anonymous, in the ranking's order.
  await recruiter.goto(backendUrl.replace(/\/?$/, "/discover"));
  await waitFor(recruiter, async () => (await discoveredRows(recruiter)).length === 2, "two discovered profiles");
  const discovered = await discoveredRows(recruiter);
  assert.deepEqual(discovered.map((row) => row.counts), ["2/3 requis · 1/2 souhaités · 1 à interpréter", "1/3 requis · 0/2 souhaités · 1 à interpréter"]);
  assert.ok(discovered.every((row) => /^Profil D-\d+$/.test(row.alias)));
  const discoveryRegion = recruiter.getByRole("region", { name: "Découvrir des profils", exact: true });
  assert.ok(!IDENTITY.test(await discoveryRegion.textContent()), "discovery is anonymous");
  assert.match(await text(discoveryRegion), /Seul·es les candidat·es qui ont activé « Visibilité auprès des recruteurs » apparaissent, sans identité\./);

  // Withdrawing the consent removes the profile at once; granting it again brings it back.
  await setVisible(b, false);
  await recruiter.reload();
  await waitFor(recruiter, async () => (await discoveredRows(recruiter)).length === 1, "B hidden at once");
  await setVisible(b, true);
  await recruiter.reload();
  await waitFor(recruiter, async () => (await discoveredRows(recruiter)).length === 2, "B back");

  // An explicit addition, one profile at a time.
  const top = discovered[0].alias;
  await discoveryRegion.getByRole("group", { name: top, exact: true }).getByRole("button", { name: "Ouvrir les preuves : 2/3 requis", exact: true }).click();
  const panel = recruiter.getByRole("region", { name: `Preuves · ${top}`, exact: true });
  await panel.getByRole("article").first().waitFor();
  assert.ok(!IDENTITY.test(await panel.textContent()));
  await panel.getByRole("button", { name: "Ajouter au pipeline de l'offre", exact: true }).click();
  await recruiter.getByRole("status").filter({ hasText: `${top} ajouté au pipeline sous l'alias Candidat·e A-1.` }).waitFor();
  await waitFor(recruiter, async () => (await discoveredRows(recruiter)).length === 1, "the added profile left discovery");
  await recruiter.getByRole("link", { name: "Voir le pipeline", exact: true }).click();
  const card = recruiter.getByRole("region", { name: "À examiner", exact: true }).getByRole("listitem", { name: "Candidat·e A-1", exact: true });
  await card.waitFor();
  assert.match(await text(card), /Découverte/);

  // A opted in: told in the application. B did not: nothing. Nobody received an e-mail.
  await a.goto(`${base}/account/notifications`);
  await list.getByRole("listitem", { name: `${organization} a ajouté votre profil, anonyme, au pipeline de l'offre « Backend Developer ».`, exact: true }).waitFor();
  await b.goto(`${base}/account/notifications`);
  await b.getByText("Désactivées : aucune notification n'est créée pour vous.", { exact: true }).waitFor();
  await b.getByText("Aucune notification.", { exact: true }).waitFor();
  await a.goto(`${base}/account/offers`);
  const mine = a.getByRole("list", { name: "Mes candidatures" });
  await mine.getByText("Ajouté·e par l'organisation", { exact: true }).waitFor();
  assert.equal(await mailCount(), mailsBefore, "no e-mail from recommendations, discovery or notifications");

  // Withdrawing the opt-in stops notifications at once.
  await setNotifications(a, false);
  await newOffer(recruiter, CLOUD);
  await a.goto(`${base}/account/recommendations`);
  await waitFor(a, async () => (await recommendationRows(a)).length === 3, "the third offer is recommended");
  await a.goto(`${base}/account/notifications`);
  await list.waitFor();
  assert.equal(await list.getByRole("listitem").count(), 2, "no notification after the withdrawal");
  assert.equal(await mailCount(), mailsBefore);
  assert.ok(platformUrl.includes("/account/jobs/"));

  // Clean up: deleting the accounts removes the organization, its offers, matches and notifications.
  for (const page of [a, b, c, recruiter]) {
    await page.goto(`${base}/account`);
    const zone = page.locator("section", { has: page.getByRole("heading", { name: "Supprimer mon compte" }) });
    await zone.getByLabel("Mot de passe actuel", { exact: true }).fill(password);
    await zone.getByRole("button", { name: "Supprimer définitivement mon compte", exact: true }).click();
    await page.getByText("Votre compte et ses données personnelles ont été supprimés.", { exact: true }).waitFor();
  }

  assert.deepEqual(pageErrors, []);
  assert.deepEqual(externalRequests, []);
  assert.deepEqual(cspViolations, []);
  console.log("discovery-smoke: recommendations by uncovered criteria with evidence, anonymous discovery of opted-in candidates only, immediate withdrawal, explicit addition, opt-in notifications without e-mail passed");
} finally {
  for (const page of pages) await deleteThroughApi(page);
  await browser.close();
}
