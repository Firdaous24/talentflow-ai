import { mkdir } from "node:fs/promises";
import { chromium } from "playwright";
import { completeSecondFactor } from "./mfa.mjs";

// Review captures of the phase 10 screens, light and dark, in French: a candidate's
// recommendations (ordered by documented counts, ties grouped) and the evidence of one,
// their in-app notifications (opt-in, no e-mail), and a recruiter's anonymous discovery,
// the evidence of one discovered profile with the explicit "add" action, and the
// recruiter's notifications. Creates one fictional recruiter and four fictional
// candidates (example.com), then deletes every account (and the organization with it).
const base = process.env.APP_URL ?? "http://host.docker.internal:5173";
const mailpit = process.env.MAILPIT_URL ?? "http://host.docker.internal:8025";
const out = process.env.OUT_DIR ?? "/out";
const run = Date.now().toString(36);
const password = "a long fictional passphrase for screenshots";
const OFFERS = {
  backend: "Backend Developer\nRequired qualifications:\n- Python\n- Docker\n- Fluent English\nPreferred qualifications:\n- Kubernetes\n- FastAPI\nTechnical environment: PostgreSQL, Redis\n",
  platform: "Platform Engineer\nRequired qualifications:\n- Docker\nPreferred qualifications:\n- Kubernetes\n",
  twin: "Backend Engineer\nRequired qualifications:\n- Python\n- Docker\n- Fluent English\nPreferred qualifications:\n- Kubernetes\n- FastAPI\n",
};
const CANDIDATES = [
  { key: "a", skills: ["Python", "Docker", "FastAPI"], notify: true },
  { key: "b", skills: ["Python", "FastAPI"] },
  { key: "c", skills: ["Docker", "Kubernetes"] },
  { key: "d", skills: ["Python"] },
];
const cv = (number, skills) => `<html><body style="font-family:Arial;font-size:13px"><div style="white-space:pre-line">Name: Fictional Talent ${number}
Email: talent${number}-${run}@example.com
Technical Skills
${skills.join(", ")}
Education
Degree: BSc
Field of study: Computer Science
Languages
English: Fluent</div></body></html>`;

await mkdir(out, { recursive: true });
const browser = await chromium.launch({ headless: true });

async function newPage() {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, reducedMotion: "reduce" });
  const page = await context.newPage();
  page.setDefaultTimeout(30000);
  return page;
}

async function token(email) {
  for (let attempt = 0; attempt < 40; attempt += 1) {
    const { messages = [] } = await (await fetch(`${mailpit}/api/v1/search?query=${encodeURIComponent(`to:"${email}"`)}`)).json();
    for (const summary of messages) {
      const match = (await (await fetch(`${mailpit}/api/v1/message/${summary.ID}`)).json()).Text?.match(/\/verify-email\?token=([A-Za-z0-9_-]+)/);
      if (match) return match[1];
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error("no verification e-mail");
}

async function signUp(page, role, email) {
  await page.goto(`${base}/register/${role}`);
  await page.getByLabel("Adresse e-mail", { exact: true }).fill(email);
  await page.getByLabel("Mot de passe", { exact: true }).fill(password);
  await page.getByRole("checkbox", { name: /^J'accepte/ }).check();
  await page.getByRole("button", { name: "Créer mon compte", exact: true }).click();
  await page.getByRole("heading", { name: "Vérifiez votre boîte de réception" }).waitFor();
  await page.goto(`${base}/verify-email?token=${await token(email)}`);
  await page.getByRole("button", { name: "Confirmer mon adresse" }).click();
  await page.getByText("Adresse confirmée. Vous pouvez vous connecter.").waitFor();
  await page.goto(`${base}/login`);
  await page.getByLabel("Adresse e-mail", { exact: true }).fill(email);
  await page.getByLabel("Mot de passe", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Se connecter", exact: true }).click();
  await completeSecondFactor(page, email);
}

async function notificationsOn(page) {
  await page.goto(`${base}/account/notifications`);
  const toggle = page.getByRole("switch", { name: "Recevoir des notifications dans l'application" });
  for (let attempt = 0; attempt < 100 && !(await toggle.isEnabled()); attempt += 1) await page.waitForTimeout(100);
  await toggle.click();
  await page.getByRole("status").filter({ hasText: /^Activées depuis/ }).waitFor();
}

async function publish(page, source) {
  await page.goto(`${base}/account/jobs`);
  await page.getByLabel("Texte de l'offre (français ou anglais)").fill(source);
  await page.getByRole("button", { name: "Analyser l'offre" }).click();
  await page.getByRole("button", { name: "Confirmer les critères" }).click();
  await page.getByRole("button", { name: "Ouvrir l'offre" }).click();
  await page.getByRole("button", { name: "Rendre publique" }).click();
  await page.getByRole("button", { name: "Rendre privée" }).waitFor();
  return page.url();
}

async function shot(page, name, theme) {
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(150);
  await page.screenshot({ path: `${out}/${name}-${theme}.png` });
}
async function scrollTo(page, locator, offset = 24) {
  await locator.evaluate((node, gap) => window.scrollTo(0, node.getBoundingClientRect().top + window.scrollY - gap), offset);
}
async function theme(page, value) {
  await page.evaluate((next) => localStorage.setItem("talentflow-theme", next), value);
}
async function until(page, check) {
  for (let attempt = 1; attempt <= 120; attempt += 1) {
    if (await check()) return;
    await page.waitForTimeout(500);
    if (attempt % 20 === 0) await page.reload();
  }
  throw new Error("the screen did not reach the expected state");
}

const pages = [];
try {
  const recruiter = await newPage();
  pages.push(recruiter);
  await signUp(recruiter, "recruiter", `screens-discovery-${run}@example.com`);
  await recruiter.getByLabel("Nom de l'organisation", { exact: true }).fill("Atlas Recrutement (fictif)");
  await recruiter.getByRole("button", { name: "Créer l'organisation" }).click();
  await recruiter.getByRole("list", { name: "Organisation" }).getByText("Atlas Recrutement (fictif)").waitFor();
  await notificationsOn(recruiter);
  const backendUrl = await publish(recruiter, OFFERS.backend);

  const talents = {};
  for (const [index, item] of CANDIDATES.entries()) {
    const page = await newPage();
    pages.push(page);
    talents[item.key] = page;
    await signUp(page, "candidate", `screens-talent-${item.key}-${run}@example.com`);
    const renderer = await page.context().newPage();
    await renderer.setContent(cv(index + 1, item.skills));
    const pdf = await renderer.pdf({ format: "A4" });
    await renderer.close();
    await page.goto(`${base}/account/cv`);
    await page.getByLabel("Fichier PDF", { exact: true }).setInputFiles({ name: "fictional.pdf", mimeType: "application/pdf", buffer: pdf });
    await page.getByRole("button", { name: "Déposer cette version" }).click();
    const review = page.getByRole("region", { name: "Revoir la version 1" });
    await review.getByRole("checkbox", { name: "J'ai relu les avertissements et vérifié mon profil." }).check();
    await review.getByRole("button", { name: "Confirmer ce profil" }).click();
    await review.getByText("Profil confirmé. Il sert désormais à la couverture de vos offres.").waitFor();
    await page.goto(`${base}/account`);
    await page.getByRole("switch", { name: "Non visible" }).click();
    await page.getByRole("switch", { name: "Visible par les recruteurs" }).waitFor();
    if (item.notify) await notificationsOn(page);
  }
  // Published after the opt-in: announced to the candidate who opted in, with its counts.
  await publish(recruiter, OFFERS.platform);
  await publish(recruiter, OFFERS.twin);
  // One candidate applies: the recruiter, who opted in, is told in the application.
  const d = talents.d;
  await d.goto(`${base}/account/offers`);
  await d.getByRole("region", { name: "Offres publiques" }).getByRole("button", { name: "Postuler · Backend Developer · Atlas Recrutement (fictif)" }).click();
  await d.getByRole("region", { name: "Offres publiques" }).getByText("Candidature envoyée", { exact: true }).waitFor();

  // Recruiter: anonymous discovery, then the evidence of one profile with the explicit action.
  const discoverUrl = `${backendUrl.replace(/\/$/, "")}/discover`;
  const list = recruiter.getByRole("list", { name: "Profils découverts" });
  for (const value of ["light", "dark"]) {
    await theme(recruiter, value);
    await recruiter.goto(discoverUrl);
    await until(recruiter, async () => (await list.count()) > 0 && (await list.locator(".ranking-row").count()) === 3 && (await recruiter.getByText(/en cours de calcul/).count()) === 0);
    await scrollTo(recruiter, recruiter.getByRole("region", { name: "Découvrir des profils", exact: true }), 24);
    await shot(recruiter, "recruiter-discovery", value);
    const top = await list.locator(".ranking-alias").first().textContent();
    await list.getByRole("group", { name: top, exact: true }).getByRole("button", { name: /^Ouvrir les preuves : \d+\/\d+ requis$/ }).click();
    const panel = recruiter.getByRole("region", { name: `Preuves · ${top}`, exact: true });
    await panel.getByRole("article").first().waitFor();
    await scrollTo(recruiter, panel.getByRole("group", { name: "Ajouter au pipeline" }), 560);
    await shot(recruiter, "recruiter-discovery-evidence", value);
    if (value === "dark") {
      await panel.getByRole("button", { name: "Ajouter au pipeline de l'offre" }).click();
      await recruiter.getByRole("status").filter({ hasText: /ajouté au pipeline sous l'alias/ }).waitFor();
    }
  }

  // Candidate: recommendations, the evidence of one, and the notifications.
  const a = talents.a;
  const backendId = new URL(backendUrl).pathname.split("/").filter(Boolean).pop();
  for (const value of ["light", "dark"]) {
    await theme(a, value);
    await a.goto(`${base}/account/recommendations`);
    const recommended = a.getByRole("list", { name: "Offres recommandées" });
    await until(a, async () => (await recommended.count()) > 0 && (await recommended.locator(".recommendation-row").count()) === 3 && (await a.getByText(/en cours de calcul/).count()) === 0);
    await scrollTo(a, a.getByRole("region", { name: "Offres publiques recommandées" }), 24);
    await shot(a, "candidate-recommendations", value);
    await a.goto(`${base}/account/recommendations/${backendId}?filter=required`);
    const coverage = a.getByRole("region", { name: "Couverture documentaire", exact: true });
    await coverage.getByRole("article").first().waitFor();
    await scrollTo(a, coverage, 24);
    await shot(a, "candidate-recommendation-evidence", value);
    await a.goto(`${base}/account/notifications`);
    await a.getByRole("list", { name: "Notifications", exact: true }).getByRole("listitem").nth(2).waitFor();
    await scrollTo(a, a.getByRole("region", { name: "Votre accord" }), 16);
    await shot(a, "candidate-notifications", value);
    await theme(recruiter, value);
    await recruiter.goto(`${base}/account/notifications`);
    await recruiter.getByRole("list", { name: "Notifications", exact: true }).getByRole("listitem").first().waitFor();
    await scrollTo(recruiter, recruiter.getByRole("region", { name: "Votre accord" }), 16);
    await shot(recruiter, "recruiter-notifications", value);
  }

  for (const page of [...Object.values(talents), recruiter]) {
    await page.evaluate(() => localStorage.clear());
    await page.goto(`${base}/account`);
    const zone = page.locator("section", { has: page.getByRole("heading", { name: "Supprimer mon compte" }) });
    await zone.getByLabel("Mot de passe actuel", { exact: true }).fill(password);
    await zone.getByRole("button", { name: "Supprimer définitivement mon compte" }).click();
    await page.getByText("Votre compte et ses données personnelles ont été supprimés.").waitFor();
  }
  console.log(`screenshots written to ${out}; the fictional accounts and their organization were deleted`);
} finally {
  await browser.close();
}
