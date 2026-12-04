import assert from "node:assert/strict";
import { inflateSync } from "node:zlib";
import { chromium } from "playwright";
import { completeSecondFactor } from "./mfa.mjs";

// Phase 9 against the real stack (nginx -> FastAPI -> PostgreSQL, worker, Mailpit):
// Kanban moves by drag and drop AND by keyboard only, recorded history, no e-mail
// from any column (« Décision » included), stage settings, comparison of two
// profiles without a winner, guided LangGraph review with an explicit
// acknowledgment, and the PDF evidence report downloaded and inspected (text read
// back through the fonts' ToUnicode maps). Fictional data only (example.com).
const base = process.env.APP_URL ?? "http://host.docker.internal:5173";
const mailpit = process.env.MAILPIT_URL ?? "http://host.docker.internal:8025";
const run = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
const password = "a long fictional passphrase for e2e";
const email = `pipeline-${run}@example.com`;
const JOB = "Backend Developer\nRequired qualifications:\n- Python\n- Docker\n- Fluent English\nPreferred qualifications:\n- Kubernetes\n- FastAPI\nTechnical environment: PostgreSQL, Redis\n";
const SKILLS = [["Python", "Docker", "FastAPI"], ["Python"], ["Docker", "Kubernetes"], ["Python", "FastAPI"]];
const IDENTITY = /Pipeline Person|@example\.com|\+212|Fictional College|\b2019\b|\b2022\b/;
const cv = (number) => `<html><body style="font-family:Arial;font-size:13px"><div style="white-space:pre-line">Name: Pipeline Person ${number}
Email: pipeline${number}-${run}@example.com
Phone: +212 600 000 ${String(number).padStart(3, "0")}
Technical Skills
${SKILLS[(number - 1) % SKILLS.length].join(", ")}
Education
Degree: BSc
Institution: Fictional College ${number}
Field of study: Computer Science
Start date: 2019
End date: 2022
Languages
English: Fluent</div></body></html>`;

// --- Minimal PDF text reader: inflate streams, map CIDs through each font's ToUnicode CMap.
function pdfText(buffer) {
  const raw = buffer.toString("latin1");
  const objects = new Map();
  for (const match of raw.matchAll(/(\d+) 0 obj([\s\S]*?)endobj/g)) {
    const body = match[2];
    const streamAt = body.search(/stream\r?\n/);
    if (streamAt < 0) {
      objects.set(Number(match[1]), { dict: body, data: null });
      continue;
    }
    const start = streamAt + body.slice(streamAt).match(/stream\r?\n/)[0].length;
    const end = body.lastIndexOf("endstream");
    let data = Buffer.from(body.slice(start, end).replace(/\r?\n$/, ""), "latin1");
    const dict = body.slice(0, streamAt);
    if (/\/FlateDecode/.test(dict)) data = inflateSync(data);
    objects.set(Number(match[1]), { dict, data });
  }
  const hex = (value) => Buffer.from(value, "hex");
  const fromUtf16 = (bytes) => {
    let out = "";
    for (let index = 0; index + 1 < bytes.length; index += 2) out += String.fromCharCode(bytes.readUInt16BE(index));
    return out;
  };
  function cmap(text) {
    const map = new Map();
    for (const block of text.matchAll(/beginbfchar([\s\S]*?)endbfchar/g)) {
      for (const [, source, target] of block[1].matchAll(/<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>/g)) map.set(parseInt(source, 16), fromUtf16(hex(target)));
    }
    for (const block of text.matchAll(/beginbfrange([\s\S]*?)endbfrange/g)) {
      for (const [, low, high, target] of block[1].matchAll(/<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(<[0-9A-Fa-f]+>|\[[^\]]*\])/g)) {
        const from = parseInt(low, 16);
        const to = parseInt(high, 16);
        if (target.startsWith("[")) {
          [...target.matchAll(/<([0-9A-Fa-f]+)>/g)].forEach(([, value], index) => map.set(from + index, fromUtf16(hex(value))));
        } else {
          const first = hex(target.slice(1, -1));
          for (let code = from; code <= to; code += 1) {
            const value = Buffer.from(first);
            value.writeUInt16BE(value.readUInt16BE(value.length - 2) + (code - from), value.length - 2);
            map.set(code, fromUtf16(value));
          }
        }
      }
    }
    return map;
  }
  const resolve = (dict, key) => {
    const reference = dict.match(new RegExp(`/${key}\\s+(\\d+) 0 R`));
    return reference ? objects.get(Number(reference[1]))?.dict ?? "" : (dict.match(new RegExp(`/${key}\\s*(<<[\\s\\S]*?>>)`)) ?? [])[1] ?? "";
  };
  let text = "";
  for (const { dict } of objects.values()) {
    if (!/\/Type\s*\/Page\b/.test(dict)) continue;
    const resources = /\/Resources\s+\d+ 0 R/.test(dict) ? resolve(dict, "Resources") : dict;
    const fontDict = resolve(resources, "Font");
    const fonts = new Map();
    for (const [, name, number] of fontDict.matchAll(/\/([A-Za-z0-9_.+-]+)\s+(\d+) 0 R/g)) {
      const font = objects.get(Number(number))?.dict ?? "";
      const toUnicode = font.match(/\/ToUnicode\s+(\d+) 0 R/);
      if (toUnicode) fonts.set(name, cmap(objects.get(Number(toUnicode[1])).data.toString("latin1")));
    }
    const contents = [...(dict.match(/\/Contents\s*(\[[^\]]*\]|\d+ 0 R)/)?.[1] ?? "").matchAll(/(\d+) 0 R/g)].map(([, number]) => objects.get(Number(number)).data.toString("latin1"));
    for (const content of contents) {
      let current = null;
      for (const token of content.matchAll(/\/([A-Za-z0-9_.+-]+)\s+[\d.]+\s+Tf|<([0-9A-Fa-f\s]*)>|(ET)/g)) {
        if (token[1]) current = fonts.get(token[1]) ?? null;
        else if (token[3]) text += "\n";
        else if (current) {
          const codes = token[2].replace(/\s+/g, "");
          for (let index = 0; index + 3 < codes.length + 0; index += 4) text += current.get(parseInt(codes.slice(index, index + 4), 16)) ?? "";
        }
      }
    }
  }
  return text.normalize("NFKC");
}
const squash = (value) => value.normalize("NFKC").replace(/\s+/g, "");

const browser = await chromium.launch({ headless: true });
const pageErrors = [];
const externalRequests = [];
const cspViolations = [];
const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, acceptDownloads: true });
const page = await context.newPage();
page.setDefaultTimeout(30000);
page.on("pageerror", (error) => pageErrors.push(error.message));
page.on("console", (message) => {
  if (/Content Security Policy/i.test(message.text())) cspViolations.push(message.text());
});
page.on("request", (request) => {
  if (/^https?:/.test(request.url()) && new URL(request.url()).origin !== new URL(base).origin) externalRequests.push(request.url());
});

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
const column = (name) => page.getByRole("region", { name, exact: true });
const cardIn = (name, alias) => column(name).getByRole("listitem", { name: `Candidat·e A-${alias}`, exact: true });

try {
  // Recruiter, organization, offer with confirmed criteria.
  await page.goto(`${base}/register/recruiter`);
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
  await page.getByLabel("Nom de l'organisation", { exact: true }).fill(`Fictional Pipeline Co ${run}`);
  await page.getByRole("button", { name: "Créer l'organisation", exact: true }).click();
  await page.getByRole("list", { name: "Organisation" }).getByText(`Fictional Pipeline Co ${run}`, { exact: true }).waitFor();
  await page.goto(`${base}/account/jobs`);
  await page.getByLabel("Texte de l'offre (français ou anglais)").fill(JOB);
  await page.getByRole("button", { name: "Analyser l'offre", exact: true }).click();
  await page.getByRole("button", { name: "Confirmer les critères", exact: true }).click();
  await page.getByText("Confirmez les critères pour importer des CV et lire le classement.").waitFor({ state: "detached" });
  const jobUrl = page.url();

  // Four generated fictional PDFs, attested import, review, ranking computed.
  const renderer = await context.newPage();
  const files = [];
  for (let number = 1; number <= 4; number += 1) {
    await renderer.setContent(cv(number));
    files.push({ name: `fictional-${number}.pdf`, mimeType: "application/pdf", buffer: await renderer.pdf({ format: "A4" }) });
  }
  await renderer.close();
  const importCard = page.getByRole("region", { name: "Importer des CV" });
  await importCard.getByLabel("Fichiers PDF").setInputFiles(files);
  await importCard.getByRole("checkbox", { name: "Les candidats ont été informés du traitement de leur CV." }).check();
  await importCard.getByRole("button", { name: "Importer 4 fichiers", exact: true }).click();
  await importCard.getByText(/^4 analysés$/).waitFor();
  const review = page.getByRole("region", { name: "À revoir" });
  for (let remaining = 4; remaining > 0; remaining -= 1) {
    const item = review.getByRole("listitem", { name: /^Profil importé n°\d+$/ }).first();
    await item.getByRole("checkbox", { name: "J'ai relu ce profil et ses avertissements." }).check();
    await item.getByRole("button", { name: "Confirmer pour le classement", exact: true }).click();
    for (let attempt = 0; attempt < 100 && (await review.getByRole("listitem", { name: /^Profil importé n°\d+$/ }).count()) !== remaining - 1; attempt += 1) await page.waitForTimeout(100);
  }
  const ranking = page.getByRole("region", { name: "Classement anonyme" });
  // The ranking polls by itself while the worker computes; reload only as a fallback.
  for (let attempt = 1; attempt <= 120 && ((await ranking.locator(".ranking-row").count()) !== 4 || (await ranking.getByText(/en cours de calcul/).count()) > 0); attempt += 1) {
    await page.waitForTimeout(500);
    if (attempt % 20 === 0) {
      await page.reload();
      await ranking.getByRole("note").waitFor();
      await page.waitForTimeout(1000);
    }
  }
  assert.equal(await ranking.locator(".ranking-row").count(), 4);
  const countsOf = {};
  for (const row of await ranking.locator(".ranking-row").all()) countsOf[await text(row.locator(".ranking-alias"))] = await text(row.locator(".ranking-counts"));

  // Pipeline: every card starts in the first stage, anonymous; the notice and the Decision note are there.
  await page.getByRole("navigation", { name: "Sections de l'offre" }).getByRole("link", { name: "Pipeline", exact: true }).click();
  await cardIn("À examiner", 1).waitFor();
  assert.equal(await column("À examiner").locator(".kanban-card").count(), 4);
  for (const name of ["Présélection", "Entretien", "Décision"]) assert.equal(await column(name).locator(".kanban-card").count(), 0);
  assert.match(await text(page.getByRole("note").filter({ hasText: "Chaque déplacement" })), /Aucune colonne, pas même « Décision », n'envoie d'e-mail ni n'agit envers le candidat\./);
  assert.match(await text(column("Décision")), /Aucun e-mail ni action vers le candidat/);
  const board = page.getByRole("region", { name: "Pipeline", exact: true });
  assert.ok(!IDENTITY.test(await board.textContent()), "cards are anonymous");
  assert.ok(!/\d+\s?%|score/i.test(await board.textContent()));
  const mailsBefore = await mailCount();

  // 1. Drag and drop (mouse): A-1 to « Présélection ».
  // Aim at the top of the column: no scrolling between mousedown and dragstart.
  await cardIn("À examiner", 1).locator(".kanban-card-head").dragTo(column("Présélection"), { targetPosition: { x: 60, y: 24 } });
  await cardIn("Présélection", 1).waitFor();
  await page.getByRole("status").filter({ hasText: "Candidat·e A-1 déplacé·e de « À examiner » vers « Présélection »." }).waitFor();

  // 2. Keyboard only: A-2 to « Décision » through the menu (focus, arrows, Enter).
  await cardIn("À examiner", 2).getByRole("button", { name: "Déplacer Candidat·e A-2 vers…", exact: true }).focus();
  await page.keyboard.press("ArrowDown");
  const menu = page.getByRole("menu", { name: "Déplacer Candidat·e A-2 vers", exact: true });
  await menu.waitFor();
  assert.deepEqual(await menu.getByRole("menuitem").allTextContents(), ["Présélection", "Entretien", "Décision"]);
  await page.keyboard.press("End");
  await page.keyboard.press("Enter");
  await cardIn("Décision", 2).waitFor();
  assert.equal(await page.evaluate(() => document.activeElement?.getAttribute("aria-label")), "Déplacer Candidat·e A-2 vers…", "focus follows the moved card");
  // Escape closes without moving.
  await page.keyboard.press("ArrowDown");
  await page.getByRole("menu").waitFor();
  await page.keyboard.press("Escape");
  assert.equal(await page.getByRole("menu").count(), 0);
  await cardIn("Décision", 2).waitFor();

  // Nothing was sent to anyone: not by the moves, not by the Decision column.
  await page.waitForTimeout(1500);
  assert.equal(await mailCount(), mailsBefore, "no e-mail after the moves");

  // History: author and time of each move; the positions persist after a reload.
  await page.reload();
  await cardIn("Décision", 2).waitFor();
  await cardIn("Présélection", 1).waitFor();
  await cardIn("Décision", 2).getByRole("button", { name: "Historique de Candidat·e A-2", exact: true }).click();
  const history = cardIn("Décision", 2).getByRole("list", { name: "Historique des déplacements" });
  await history.waitFor();
  assert.match(await text(history), new RegExp(`${email.replace(/[.]/g, "\\.")} : « À examiner » → « Décision »`));
  assert.match(await text(history), /entrée dans le pipeline, première étape \(pas un déplacement\)/);

  // Stage settings: a new stage appears as a column; an empty stage can be deleted.
  await page.getByText("Étapes du pipeline", { exact: true }).click();
  await page.getByLabel("Nouvelle étape", { exact: true }).fill("Test technique");
  await page.getByRole("button", { name: "Ajouter l'étape", exact: true }).click();
  await column("Test technique").waitFor();
  assert.equal(await page.getByRole("button", { name: "Supprimer « Décision »", exact: true }).isDisabled(), true, "a stage holding a candidate cannot be deleted");
  await page.getByRole("button", { name: "Supprimer « Test technique »", exact: true }).click();
  await column("Test technique").waitFor({ state: "detached" });

  // Comparison of two profiles: side by side, no winner.
  await page.getByRole("navigation", { name: "Sections de l'offre" }).getByRole("link", { name: "Comparer deux profils", exact: true }).click();
  await page.getByLabel("Premier profil").selectOption({ label: "Candidat·e A-1" });
  await page.getByLabel("Second profil").selectOption({ label: "Candidat·e A-2" });
  const table = page.getByRole("table");
  await table.waitFor();
  assert.deepEqual(await table.getByRole("columnheader").allTextContents(), ["Critère de l'offre", "Candidat·e A-1", "Candidat·e A-2"]);
  assert.equal(await table.locator("tbody tr").count(), 6);
  await table.getByRole("group", { name: "Candidat·e A-2 · Docker", exact: true }).getByText("Non documenté").waitFor();
  const compareText = await page.getByRole("region", { name: "Candidat·e A-1 et Candidat·e A-2", exact: true }).textContent();
  assert.ok(!/meilleur|vainqueur|score|\d+\s?%|recommand/i.test(compareText), "no winner, score or recommendation");
  assert.ok(!IDENTITY.test(compareText));

  // Evidence drawer from the pipeline card: guided review, then the PDF report.
  await page.goto(jobUrl.replace(/\/?$/, "/pipeline"));
  await cardIn("Présélection", 1).getByRole("link", { name: "Voir les preuves", exact: true }).click();
  const panel = page.getByRole("region", { name: "Preuves · Candidat·e A-1", exact: true });
  await panel.getByRole("article").first().waitFor();
  const guided = panel.getByRole("group", { name: "Revue guidée des preuves (LangGraph)", exact: true });
  await guided.getByRole("button", { name: "Lancer la revue guidée", exact: true }).click();
  await guided.getByText("Revue humaine · en attente").waitFor();
  const acknowledge = guided.getByRole("button", { name: "Accuser réception et terminer", exact: true });
  assert.equal(await acknowledge.isDisabled(), true, "an explicit acknowledgment is required");
  await guided.getByRole("checkbox", { name: "J'ai examiné les preuves de chaque critère." }).check();
  await acknowledge.click();
  await guided.getByText(new RegExp(`Revue accusée le .* par ${email.replace(/[.]/g, "\\.")}\\.`)).waitFor();

  const reportTool = panel.getByRole("group", { name: "Rapport de preuves (PDF)", exact: true });
  await reportTool.getByRole("button", { name: "Générer le rapport PDF", exact: true }).click();
  const link = reportTool.getByRole("link", { name: /^Télécharger le PDF \(\d+ p\.\)$/ });
  await link.waitFor();
  const [download] = await Promise.all([page.waitForEvent("download"), link.click()]);
  assert.equal(download.suggestedFilename(), "rapport-preuves-A-1.pdf");
  const chunks = [];
  for await (const chunk of await download.createReadStream()) chunks.push(chunk);
  const pdf = Buffer.concat(chunks);
  assert.equal(pdf.subarray(0, 5).toString("latin1"), "%PDF-");
  assert.ok(pdf.subarray(-64).toString("latin1").includes("%%EOF"));
  assert.ok(/\/Title\s*\(Rapport de preuves \\267 Candidat\\267e A-1\)/.test(pdf.toString("latin1")), "the metadata title is the alias only");
  const content = pdfText(pdf);
  const flat = squash(content);
  for (const expected of [
    "Rapport de preuves · Candidat·e A-1",
    "Rapport anonyme : nom, contact, ville, photo et dates ne figurent pas dans ce document.",
    "Classement par couverture documentaire. Il n'évalue pas la compétence réelle. La décision appartient au recruteur.",
    "Aucune action automatique : ni rejet, ni acceptation, ni e-mail au candidat.",
    countsOf["Candidat·e A-1"],
    "Revue guidée des preuves (LangGraph) : accusée le",
    "Méthode : qualification-document-checklist-v1",
  ]) assert.ok(flat.includes(squash(expected)), `the PDF contains « ${expected} »`);
  // Each job quote with its exact code-point offsets.
  for (const quote of ["Python", "Docker", "Fluent English", "Kubernetes", "FastAPI", "PostgreSQL, Redis"]) {
    const start = [...JOB.slice(0, JOB.indexOf(quote))].length;
    assert.ok(flat.includes(squash(`car. ${start}–${start + [...quote].length}`) + squash(quote)), `offsets of « ${quote} »`);
  }
  assert.ok(!IDENTITY.test(content), "the report is anonymous");
  assert.ok(!/score|\d+\s?%/i.test(content));

  // Clean up: deleting the account removes the organization and everything in it.
  await page.goto(`${base}/account`);
  const zone = page.locator("section", { has: page.getByRole("heading", { name: "Supprimer mon compte" }) });
  await zone.getByLabel("Mot de passe actuel", { exact: true }).fill(password);
  await zone.getByRole("button", { name: "Supprimer définitivement mon compte", exact: true }).click();
  await page.getByText("Votre compte et ses données personnelles ont été supprimés.", { exact: true }).waitFor();

  assert.deepEqual(pageErrors, []);
  assert.deepEqual(externalRequests, []);
  assert.deepEqual(cspViolations, []);
  console.log("pipeline-smoke: drag-and-drop and keyboard moves with history and no e-mail, stage settings, comparison without a winner, guided review acknowledged, PDF report downloaded and inspected passed");
} finally {
  await browser.close();
}
