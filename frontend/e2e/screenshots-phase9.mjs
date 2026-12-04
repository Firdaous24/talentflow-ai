import { mkdir, writeFile } from "node:fs/promises";
import { chromium } from "playwright";
import { completeSecondFactor } from "./mfa.mjs";

// Review captures of the phase 9 screens, light and dark, in French: Kanban pipeline,
// keyboard « Déplacer vers… » menu, move history, stage settings, comparison of two
// profiles, guided LangGraph review (waiting, then acknowledged) with the PDF report.
// Creates one fictional recruiter (example.com), imports 6 generated fictional PDFs,
// saves one downloaded report to OUT_DIR, then deletes the account (organization,
// offer, imports, matches, reports and reviews go with it).
const base = process.env.APP_URL ?? "http://host.docker.internal:5173";
const mailpit = process.env.MAILPIT_URL ?? "http://host.docker.internal:8025";
const out = process.env.OUT_DIR ?? "/out";
const run = Date.now().toString(36);
const email = `screens-pipeline-${run}@example.com`;
const password = "a long fictional passphrase for screenshots";
const JOB = "Backend Developer\nRequired qualifications:\n- Python\n- Docker\n- Fluent English\nPreferred qualifications:\n- Kubernetes\n- FastAPI\nTechnical environment: PostgreSQL, Redis\n";
const SKILLS = [["Python", "Docker", "FastAPI"], ["Python"], ["Docker", "Kubernetes"], ["Python", "Docker", "FastAPI"], ["Python", "FastAPI"], ["Docker"]];
const cv = (number) => `<html><body style="font-family:Arial;font-size:13px"><div style="white-space:pre-line">Name: Fictional Applicant ${number}
Email: applicant${number}-${run}@example.com
Technical Skills
${SKILLS[(number - 1) % SKILLS.length].join(", ")}
Education
Degree: BSc
Field of study: Computer Science
Languages
English: Fluent</div></body></html>`;

await mkdir(out, { recursive: true });
const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, reducedMotion: "reduce", acceptDownloads: true });
const page = await context.newPage();
page.setDefaultTimeout(30000);

async function token() {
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

async function shot(name, theme) {
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(150);
  await page.screenshot({ path: `${out}/${name}-${theme}.png` });
}
async function scrollTo(locator, offset = 24) {
  await locator.evaluate((node, gap) => window.scrollTo(0, node.getBoundingClientRect().top + window.scrollY - gap), offset);
}
const column = (name) => page.getByRole("region", { name, exact: true });
const card = (name, alias) => column(name).getByRole("listitem", { name: `Candidat·e A-${alias}`, exact: true });
async function moveWithMenu(from, alias, to) {
  await card(from, alias).getByRole("button", { name: `Déplacer Candidat·e A-${alias} vers…`, exact: true }).click();
  await page.getByRole("menu").getByRole("menuitem", { name: to, exact: true }).click();
  await card(to, alias).waitFor();
}

try {
  await page.goto(`${base}/register/recruiter`);
  await page.getByLabel("Adresse e-mail", { exact: true }).fill(email);
  await page.getByLabel("Mot de passe", { exact: true }).fill(password);
  await page.getByRole("checkbox", { name: /^J'accepte/ }).check();
  await page.getByRole("button", { name: "Créer mon compte", exact: true }).click();
  await page.getByRole("heading", { name: "Vérifiez votre boîte de réception" }).waitFor();
  await page.goto(`${base}/verify-email?token=${await token()}`);
  await page.getByRole("button", { name: "Confirmer mon adresse" }).click();
  await page.getByText("Adresse confirmée. Vous pouvez vous connecter.").waitFor();
  await page.goto(`${base}/login`);
  await page.getByLabel("Adresse e-mail", { exact: true }).fill(email);
  await page.getByLabel("Mot de passe", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Se connecter", exact: true }).click();
  await completeSecondFactor(page, email);
  await page.getByLabel("Nom de l'organisation", { exact: true }).fill("Atlas Recrutement (fictif)");
  await page.getByRole("button", { name: "Créer l'organisation" }).click();
  await page.getByRole("list", { name: "Organisation" }).getByText("Atlas Recrutement (fictif)").waitFor();
  await page.goto(`${base}/account/jobs`);
  await page.getByLabel("Texte de l'offre (français ou anglais)").fill(JOB);
  await page.getByRole("button", { name: "Analyser l'offre" }).click();
  await page.getByRole("button", { name: "Confirmer les critères" }).click();
  await page.getByRole("button", { name: "Ouvrir l'offre" }).click();
  const jobUrl = page.url();

  const renderer = await context.newPage();
  const files = [];
  for (let number = 1; number <= 6; number += 1) {
    await renderer.setContent(cv(number));
    files.push({ name: `fictional-${number}.pdf`, mimeType: "application/pdf", buffer: await renderer.pdf({ format: "A4" }) });
  }
  await renderer.close();
  const importCard = page.getByRole("region", { name: "Importer des CV" });
  await importCard.getByLabel("Fichiers PDF").setInputFiles(files);
  await importCard.getByRole("checkbox", { name: "Les candidats ont été informés du traitement de leur CV." }).check();
  await importCard.getByRole("button", { name: "Importer 6 fichiers" }).click();
  await importCard.getByText(/^6 analysés$/).waitFor();
  const review = page.getByRole("region", { name: "À revoir" });
  for (let remaining = 6; remaining > 0; remaining -= 1) {
    const item = review.getByRole("listitem", { name: /^Profil importé n°\d+$/ }).first();
    await item.getByRole("checkbox", { name: "J'ai relu ce profil et ses avertissements." }).check();
    await item.getByRole("button", { name: "Confirmer pour le classement" }).click();
    for (let attempt = 0; attempt < 100 && (await review.getByRole("listitem", { name: /^Profil importé n°\d+$/ }).count()) !== remaining - 1; attempt += 1) await page.waitForTimeout(100);
  }
  const ranking = page.getByRole("region", { name: "Classement anonyme" });
  for (let attempt = 0; attempt < 120 && ((await ranking.locator(".ranking-row").count()) !== 6 || (await ranking.getByText(/en cours de calcul/).count()) > 0); attempt += 1) await page.waitForTimeout(500);

  // A realistic board: a few explicit moves.
  await page.goto(`${jobUrl}/pipeline`);
  await card("À examiner", 1).waitFor();
  await moveWithMenu("À examiner", 1, "Entretien");
  await moveWithMenu("À examiner", 2, "Présélection");
  await moveWithMenu("À examiner", 4, "Présélection");
  await moveWithMenu("Présélection", 4, "Entretien");
  await moveWithMenu("Entretien", 4, "Décision");
  const matchOf = {};
  for (const [stage, alias] of [["Entretien", 1], ["Présélection", 2]]) {
    const href = await card(stage, alias).getByRole("link", { name: "Voir les preuves" }).getAttribute("href");
    matchOf[alias] = new URL(href, base).searchParams.get("match");
  }

  for (const theme of ["light", "dark"]) {
    await page.evaluate((value) => localStorage.setItem("talentflow-theme", value), theme);
    await page.goto(`${jobUrl}/pipeline`);
    await card("Décision", 4).waitFor();
    await scrollTo(page.getByRole("navigation", { name: "Sections de l'offre" }), 16);
    await shot("recruiter-pipeline", theme);

    // Keyboard alternative: the menu opened with the arrow key.
    await card("À examiner", 3).getByRole("button", { name: "Déplacer Candidat·e A-3 vers…", exact: true }).focus();
    await page.keyboard.press("ArrowDown");
    await page.getByRole("menu").waitFor();
    await page.keyboard.press("ArrowDown");
    await scrollTo(page.getByRole("region", { name: "Pipeline", exact: true }), 120);
    await shot("recruiter-pipeline-keyboard", theme);
    await page.keyboard.press("Escape");

    await card("Décision", 4).getByRole("button", { name: "Historique de Candidat·e A-4", exact: true }).click();
    await card("Décision", 4).getByRole("list", { name: "Historique des déplacements" }).waitFor();
    await scrollTo(page.getByRole("region", { name: "Pipeline", exact: true }), 120);
    await shot("recruiter-pipeline-history", theme);

    await page.getByText("Étapes du pipeline", { exact: true }).click();
    await page.getByRole("list", { name: "Étapes du pipeline" }).waitFor();
    await scrollTo(page.locator(".stage-settings"), 24);
    await shot("recruiter-pipeline-stages", theme);

    await page.goto(`${jobUrl}/compare`);
    await page.getByLabel("Premier profil").selectOption({ label: "Candidat·e A-1" });
    await page.getByLabel("Second profil").selectOption({ label: "Candidat·e A-2" });
    await page.getByRole("table").waitFor();
    await scrollTo(page.getByRole("navigation", { name: "Sections de l'offre" }), 16);
    await shot("recruiter-compare", theme);

    // Guided review and report in the evidence drawer. Light: waiting, then completed with
    // the report. Dark: the completed review of A-1, then a review of A-2 waiting.
    const alias = theme === "light" ? 1 : 2;
    await page.goto(`${jobUrl}?match=${matchOf[alias]}`);
    const panel = page.getByRole("region", { name: `Preuves · Candidat·e A-${alias}`, exact: true });
    await panel.getByRole("article").first().waitFor();
    const guided = panel.getByRole("group", { name: "Revue guidée des preuves (LangGraph)", exact: true });
    await guided.getByRole("button", { name: "Lancer la revue guidée" }).click();
    await guided.getByText("Revue humaine · en attente").waitFor();
    await scrollTo(panel.locator(".evidence-tools"), 160);
    await shot("recruiter-review-waiting", theme);
    if (theme === "light") {
      await guided.getByRole("checkbox", { name: "J'ai examiné les preuves de chaque critère." }).check();
      await guided.getByRole("button", { name: "Accuser réception et terminer" }).click();
      await guided.getByText(/^Revue accusée le/).waitFor();
      const reportTool = panel.getByRole("group", { name: "Rapport de preuves (PDF)", exact: true });
      await reportTool.getByRole("button", { name: "Générer le rapport PDF" }).click();
      const link = reportTool.getByRole("link", { name: /^Télécharger le PDF/ });
      await link.waitFor();
      const [download] = await Promise.all([page.waitForEvent("download"), link.click()]);
      const chunks = [];
      for await (const chunk of await download.createReadStream()) chunks.push(chunk);
      await writeFile(`${out}/${download.suggestedFilename()}`, Buffer.concat(chunks));
      await scrollTo(panel.locator(".evidence-tools"), 160);
      await shot("recruiter-review-done", theme);
    } else {
      await guided.getByRole("button", { name: "Annuler la revue" }).click();
      await page.goto(`${jobUrl}?match=${matchOf[1]}`);
      const first = page.getByRole("region", { name: "Preuves · Candidat·e A-1", exact: true });
      await first.getByRole("group", { name: "Revue guidée des preuves (LangGraph)" }).getByText(/^Revue accusée le/).waitFor();
      await first.getByRole("group", { name: "Rapport de preuves (PDF)" }).getByRole("link", { name: /^Télécharger le PDF/ }).waitFor();
      await scrollTo(first.locator(".evidence-tools"), 160);
      await shot("recruiter-review-done", theme);
    }
  }

  await page.evaluate(() => localStorage.clear());
  await page.goto(`${base}/account`);
  const zone = page.locator("section", { has: page.getByRole("heading", { name: "Supprimer mon compte" }) });
  await zone.getByLabel("Mot de passe actuel", { exact: true }).fill(password);
  await zone.getByRole("button", { name: "Supprimer définitivement mon compte" }).click();
  await page.getByText("Votre compte et ses données personnelles ont été supprimés.").waitFor();
  console.log(`screenshots written to ${out}; the fictional account and its organization were deleted`);
} finally {
  await browser.close();
}
