import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { chromium } from "playwright";
import { Api, base, mail, PASSWORD, run, until, watchedPage } from "./platform.mjs";

// Phase 11: automated accessibility checks (axe-core, WCAG 2.2 A and AA rules) on every screen:
// public pages, the candidate space, the recruiter space (second factor included) and the demo
// workbench, in French and in Arabic (right to left), light and dark. The axe script is
// evaluated through the DevTools protocol, so the page's strict CSP stays untouched.
// Fictional accounts (example.com), deleted at the end. Fails on any violation.
const require = createRequire(import.meta.url);
const AXE = readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
const problems = [];
const violations = [];
const removals = [];
let audited = 0;
const browser = await chromium.launch({ headless: true });

async function newContext() {
  return browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: "reduce" });
}

async function settle(page) {
  await page.waitForLoadState("networkidle");
  await page.waitForFunction(() => !document.querySelector("[aria-busy='true']"), null, { timeout: 15000 }).catch(() => undefined);
  await page.evaluate(() => document.fonts.ready);
}

async function audit(page, screen, variant) {
  await settle(page);
  if (!(await page.evaluate(() => typeof window.axe !== "undefined"))) await page.evaluate(AXE);
  const result = await page.evaluate((tags) => window.axe.run(document, { runOnly: { type: "tag", values: tags }, resultTypes: ["violations"] }), TAGS);
  audited += 1;
  for (const item of result.violations) {
    violations.push({ screen, variant, rule: item.id, impact: item.impact, help: item.help, nodes: item.nodes.length, targets: item.nodes.slice(0, 3).map((node) => node.target.join(" ")) });
  }
}

/** Visit every screen of one context in one language and theme (stored as a person would choose them). */
async function sweep(page, screens, { language, theme }) {
  await page.goto(`${base}/welcome`);
  await page.evaluate(({ lang, mode }) => {
    if (lang) localStorage.setItem("talentflow-language", lang);
    localStorage.setItem("talentflow-theme", mode);
  }, { lang: language, mode: theme });
  for (const [screen, path] of screens) {
    await page.goto(`${base}${path}`);
    await audit(page, screen, `${language ?? "en"}-${theme}`);
  }
}

try {
  // Candidate: a confirmed CV, a job post with its coverage, visible to recruiters, notifications on.
  const candidateContext = await newContext();
  const candidate = new Api(candidateContext);
  await candidate.signUp(`a11y-candidate-${run}@example.com`, "candidate");
  removals.push(() => candidate.remove());
  const { target } = await candidate.candidate({ number: 1, skills: ["Python", "Docker", "FastAPI"] });
  await candidate.consent("recruiter_visibility");
  await candidate.consent("notifications");

  // Recruiter: second factor enrolled, a public offer, three imported CVs ranked.
  const recruiterContext = await newContext();
  const recruiter = new Api(recruiterContext);
  await recruiter.signUp(`a11y-recruiter-${run}@example.com`, "recruiter");
  removals.push(() => recruiter.remove());
  await recruiter.consent("notifications");
  const { job, matches } = await recruiter.recruiter({ organization: `Fictional A11y Co ${run}`, cvs: [["Python", "Docker", "FastAPI"], ["Python"], ["Docker", "Kubernetes"]], publish: true });
  await until(async () => (await candidate.call("GET", "/api/v2/me/recommendations")).groups?.length > 0, "the candidate's recommendation computed");
  await candidate.call("POST", "/api/v2/me/applications", { job_id: job });

  // The two second-factor screens: a recruiter who never enrolled, and an enrolled one signing in again.
  const enrolContext = await newContext();
  const enrolling = new Api(enrolContext);
  enrolling.email = `a11y-enrol-${run}@example.com`;
  await enrolling.call("POST", "/api/v2/auth/register", { email: enrolling.email, password: PASSWORD, role: "recruiter", locale: "fr", accept_terms: true, marketing: false });
  await enrolling.call("POST", "/api/v2/auth/verify-email", { token: (await mail(enrolling.email)).token });
  await enrolling.signIn({ secondFactor: false });
  removals.push(() => enrolling.remove());
  const verifyContext = await newContext();
  const verifying = new Api(verifyContext);
  verifying.email = recruiter.email;
  await verifying.signIn({ secondFactor: false });

  const anonymousContext = await newContext();
  const contexts = [
    [anonymousContext, [
      ["home", "/welcome"], ["role choice", "/register"], ["candidate sign-up", "/register/candidate"], ["recruiter sign-up", "/register/recruiter"],
      ["sign-in", "/login"], ["forgotten password", "/forgot-password"], ["new password", "/reset-password"], ["e-mail confirmation", "/verify-email"],
      ["terms", "/legal/terms"], ["privacy", "/legal/privacy"], ["claim link", "/claim"],
    ]],
    [candidateContext, [
      ["candidate overview", "/account"], ["CV", "/account/cv"], ["job posts", "/account/offers"], ["coverage", `/account/offers/${target}`],
      ["recommendations", "/account/recommendations"], ["recommendation", `/account/recommendations/${job}`], ["candidate notifications", "/account/notifications"],
    ]],
    [enrolContext, [["second factor: enrolment", "/account"]]],
    [verifyContext, [["second factor: verification", "/account"]]],
    [recruiterContext, [
      ["recruiter overview", "/account"], ["offers", "/account/jobs"], ["offer and ranking", `/account/jobs/${job}`], ["pipeline", `/account/jobs/${job}/pipeline`],
      ["comparison", `/account/jobs/${job}/compare?a=${matches[0]}&b=${matches[1]}`], ["discovery", `/account/jobs/${job}/discover`], ["recruiter notifications", "/account/notifications"],
    ]],
  ];
  for (const [context, screens] of contexts) {
    const page = await watchedPage(context, problems);
    for (const language of ["fr", "ar"]) {
      for (const theme of ["light", "dark"]) await sweep(page, screens, { language, theme });
    }
    await page.close();
  }
  // The demo workbench: English only, both themes.
  const demo = await watchedPage(anonymousContext, problems);
  for (const theme of ["light", "dark"]) {
    await sweep(demo, [["demo dashboard", "/"], ["demo parser", "/parser"], ["demo candidates", "/candidates"], ["demo matching", "/matching"], ["demo agents", "/agents"], ["demo settings", "/settings"]], { language: null, theme });
  }

  if (violations.length) {
    for (const item of violations) console.error(`${item.variant} · ${item.screen}: ${item.rule} [${item.impact}] ${item.help} (${item.nodes}) → ${item.targets.join(" | ")}`);
    throw new Error(`${violations.length} accessibility violations on ${audited} audited screens`);
  }
  if (problems.length) throw new Error(problems.join("\n"));
  console.log(`Accessibility smoke passed: ${audited} screens audited (WCAG 2.2 A/AA rules), no violation, no CSP report.`);
} finally {
  for (const remove of removals.reverse()) await remove().catch((error) => console.error(`cleanup: ${error.message}`));
  await browser.close();
}
