import { mkdir } from "node:fs/promises";
import { chromium } from "playwright";
import { Api, base, run, until } from "./platform.mjs";
import { allowTesting, testEmail } from "./clerk.mjs";

// Review captures of phase 11, in Arabic (right to left): home, candidate sign-up, a candidate's
// coverage, a recruiter's anonymous ranking and pipeline; light and dark, desktop and phone
// (20 images). Creates one fictional candidate and one fictional recruiter (example.com), with
// imported fictional CVs, then deletes both accounts (and the organization with them).
const out = process.env.OUT_DIR ?? "/out";
const DEVICES = {
  desktop: { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 },
  mobile: { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true },
};
await mkdir(out, { recursive: true });
const browser = await chromium.launch({ headless: true });
const removals = [];
let count = 0;

async function shoot(context, name, path, anchor) {
  const page = await context.newPage();
  page.setDefaultTimeout(30000);
  for (const theme of ["light", "dark"]) {
    await page.goto(`${base}/welcome`);
    await page.evaluate((mode) => {
      localStorage.setItem("talentflow-language", "ar");
      localStorage.setItem("talentflow-theme", mode);
    }, theme);
    await page.goto(`${base}${path}`);
    await page.waitForLoadState("networkidle");
    if (anchor) {
      const target = anchor(page);
      await target.waitFor();
      await target.evaluate((node) => window.scrollTo(0, node.getBoundingClientRect().top + window.scrollY - 16));
    }
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(200);
    const device = context.device;
    await page.screenshot({ path: `${out}/ar-${name}-${theme}-${device}.png` });
    count += 1;
  }
  await page.close();
}

try {
  // Data, created once through the API: a candidate's coverage and a recruiter's ranked offer.
  const setup = await browser.newContext();
  await allowTesting(setup);
  const candidate = new Api(setup);
  await candidate.signUp(testEmail("screens-ar-candidate"), "candidate", "ar");
  removals.push(() => candidate.remove());
  const { target } = await candidate.candidate({ number: 1, skills: ["Python", "Docker", "FastAPI"] });
  const recruiterSetup = await browser.newContext();
  await allowTesting(recruiterSetup);
  const recruiter = new Api(recruiterSetup);
  await recruiter.signUp(testEmail("screens-ar-recruiter"), "recruiter", "ar");
  removals.push(() => recruiter.remove());
  const { org, job } = await recruiter.recruiter({
    organization: `أطلس للتوظيف (وهمي) ${run}`,
    cvs: [["Python", "Docker", "FastAPI"], ["Python", "FastAPI"], ["Docker", "Kubernetes"], ["Python"]],
  });
  // Two cards moved by hand, so the pipeline shows more than its first column.
  const stages = await recruiter.call("GET", `/api/v2/orgs/${org}/pipeline-stages`);
  const board = await recruiter.call("GET", `/api/v2/orgs/${org}/jobs/${job}/pipeline`);
  const cards = board.columns?.flatMap((column) => column.cards ?? []) ?? [];
  for (const [index, card] of cards.slice(0, 2).entries()) {
    await recruiter.call("PATCH", `/api/v2/orgs/${org}/matches/${card.match_id}/stage`, { from_stage_id: stages[0].id, to_stage_id: stages[index + 1].id });
  }
  await until(async () => (await recruiter.call("GET", `/api/v2/orgs/${org}/jobs/${job}/ranking`)).pending === 0, "ranking computed");

  for (const [device, options] of Object.entries(DEVICES)) {
    const anonymous = await browser.newContext({ ...options, reducedMotion: "reduce" });
    await allowTesting(anonymous);
    anonymous.device = device;
    await shoot(anonymous, "home", "/welcome");
    await shoot(anonymous, "register", "/register");
    await anonymous.close();
    const candidateView = await browser.newContext({ ...options, reducedMotion: "reduce", storageState: await setup.storageState() });
    await allowTesting(candidateView);
    candidateView.device = device;
    await shoot(candidateView, "candidate-coverage", `/account/offers/${target}`, (page) => page.getByRole("region", { name: "التغطية التوثيقية" }));
    await candidateView.close();
    const recruiterView = await browser.newContext({ ...options, reducedMotion: "reduce", storageState: await recruiterSetup.storageState() });
    await allowTesting(recruiterView);
    recruiterView.device = device;
    await shoot(recruiterView, "recruiter-ranking", `/account/jobs/${job}`, (page) => page.getByRole("region", { name: "ترتيب مجهول الهوية" }));
    await shoot(recruiterView, "recruiter-pipeline", `/account/jobs/${job}/pipeline`, (page) => page.getByRole("region", { name: "قيد الفحص", exact: true }));
    await recruiterView.close();
  }
  if (count !== 20) throw new Error(`expected 20 captures, made ${count}`);
  console.log(`Phase 11 captures written to ${out}: ${count} Arabic screens (light and dark, desktop and phone).`);
} finally {
  for (const remove of removals.reverse()) await remove().catch((error) => console.error(`cleanup: ${error.message}`));
  await browser.close();
}
