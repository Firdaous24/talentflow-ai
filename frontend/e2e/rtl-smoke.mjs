import assert from "node:assert/strict";
import { chromium } from "playwright";
import { completeSecondFactor } from "./mfa.mjs";
import { Api, base, mail, noHorizontalOverflow, PASSWORD, preferences, run, translatedWarnings, watchedPage } from "./platform.mjs";

// Phase 11: the platform in Modern Standard Arabic, right to left. A candidate signs up through
// the Arabic interface (Arabic e-mail), reads a coverage; a recruiter confirms the second factor
// in Arabic, reads the anonymous ranking and the pipeline. Checks: <html lang="ar" dir="rtl">,
// Arabic fonts, Western digits, user content kept in its own direction, directional icons
// mirrored (never the logo), no horizontal overflow on a phone, the demo still English and
// left to right, no CSP violation. Fictional accounts (example.com), deleted at the end.
const ARABIC_DIGITS = /[٠-٩۰-۹]/;
const problems = [];
const browser = await chromium.launch({ headless: true });
const removals = [];
let mirrored = 0;

async function newContext() {
  return browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: "reduce" });
}

async function documentDirection(page) {
  return page.evaluate(() => [document.documentElement.lang, document.documentElement.dir]);
}

/** Directional icons are mirrored in RTL; the logo and any other icon are not. Read again for up to
 * 2 s, so that a re-render in progress (language switch, fonts) is not taken for the final state. */
async function checkIcons(page) {
  let icons = [];
  let wrong = [];
  for (let attempt = 0; attempt < 10; attempt += 1) {
    icons = await page.evaluate(() => Array.from(document.querySelectorAll("svg")).map((svg) => ({
      name: svg.getAttribute("class") ?? "",
      directional: /lucide-(arrow|chevron)-(left|right)|lucide-arrow-up-right|lucide-log-(in|out)/.test(svg.getAttribute("class") ?? ""),
      brand: Boolean(svg.closest(".brand, .brand-mark, [class*='logo']")),
      transform: getComputedStyle(svg).transform,
    })));
    wrong = icons.filter((icon) => icon.transform.startsWith("matrix(-1") !== (icon.directional && !icon.brand));
    if (wrong.length === 0) break;
    await page.waitForTimeout(200);
  }
  assert.deepEqual(wrong.map((icon) => `${icon.name} (${icon.transform})`), [], "only directional icons are mirrored, never the logo");
  mirrored += icons.filter((icon) => icon.directional).length;
}

async function onPhone(page, label) {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(150);
  assert.ok(await noHorizontalOverflow(page), `no horizontal overflow on a phone: ${label}`);
  await page.setViewportSize({ width: 1280, height: 900 });
}

try {
  // Home: Arabic is an explicit choice, stored on click, and turns the whole document RTL.
  const candidateContext = await newContext();
  const page = await watchedPage(candidateContext, problems);
  await page.goto(`${base}/welcome`);
  assert.deepEqual(await documentDirection(page), ["fr", "ltr"]);
  await page.getByRole("button", { name: "العربية", exact: true }).click();
  await page.getByRole("heading", { level: 1, name: "قرارات توظيف تستند إلى الأدلة." }).waitFor();
  assert.deepEqual(await documentDirection(page), ["ar", "rtl"]);
  assert.equal(await page.evaluate(() => localStorage.getItem("talentflow-language")), "ar");
  assert.match(await page.evaluate(() => getComputedStyle(document.body).fontFamily), /IBM Plex Sans Arabic/);
  await checkIcons(page);
  await onPhone(page, "home");
  await page.reload();
  assert.deepEqual(await documentDirection(page), ["ar", "rtl"], "the direction is set before the first paint");

  // Candidate sign-up through the Arabic interface; the e-mail comes in Arabic.
  const candidate = `rtl-candidate-${run}@example.com`;
  await page.goto(`${base}/register/candidate`);
  await page.getByRole("heading", { name: "تسجيل مرشّح(ة)" }).waitFor();
  await onPhone(page, "registration");
  await page.getByLabel("البريد الإلكتروني", { exact: true }).fill(candidate);
  await page.getByLabel("كلمة المرور", { exact: true }).fill(PASSWORD);
  assert.equal(await page.getByLabel("البريد الإلكتروني", { exact: true }).getAttribute("dir"), "ltr", "addresses are typed left to right");
  await page.getByRole("checkbox", { name: /^أوافق/ }).check();
  await page.getByRole("button", { name: "إنشاء حسابي", exact: true }).click();
  await page.getByRole("heading", { name: "تحقّق من صندوق الوارد" }).waitFor();
  const welcomeMail = await mail(candidate);
  assert.equal(welcomeMail.subject, "أكِّد عنوان بريدك الإلكتروني");
  removals.push(async () => {
    const api = new Api(candidateContext);
    api.email = candidate;
    await api.remove();
  });
  await page.goto(`${base}/verify-email?token=${welcomeMail.token}`);
  await page.getByRole("button", { name: "تأكيد عنواني", exact: true }).click();
  await page.getByText("تم تأكيد العنوان. يمكنك الآن تسجيل الدخول.").waitFor();
  await page.goto(`${base}/login`);
  await page.getByLabel("البريد الإلكتروني", { exact: true }).fill(candidate);
  await page.getByLabel("كلمة المرور", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "تسجيل الدخول", exact: true }).click();
  await completeSecondFactor(page, candidate, "ar"); // A candidate goes straight to the space.
  await checkIcons(page);
  await onPhone(page, "candidate space");

  // Coverage of a confirmed CV against a confirmed job post, read in Arabic.
  const candidateApi = new Api(candidateContext);
  const { target } = await candidateApi.candidate({ number: 1, skills: ["Python", "Docker", "FastAPI"] });
  await page.goto(`${base}/account/offers/${target}`);
  const coverage = page.getByRole("region", { name: "التغطية التوثيقية" });
  await coverage.waitFor();
  const coverageText = await coverage.innerText();
  assert.match(coverageText, /[0-9]/, "counts use Western digits");
  assert.doesNotMatch(coverageText, ARABIC_DIGITS, "no Arabic-Indic digits");
  assert.doesNotMatch(coverageText, /%/, "no percentage");
  const source = page.locator("details.offer-source pre");
  assert.equal(await source.getAttribute("dir"), "auto");
  assert.equal(await source.evaluate((node) => getComputedStyle(node).direction), "ltr", "an English job post keeps its direction");
  const title = page.getByRole("heading", { level: 2, name: "Backend Developer" });
  assert.equal(await title.locator("bdi").count(), 1, "the job title is isolated from the Arabic text");
  await checkIcons(page);
  await onPhone(page, "coverage");

  // The CV review in Arabic: extraction warnings translated, never the English sentences of the backend.
  await page.goto(`${base}/account/cv`);
  const cvReview = page.getByRole("region", { name: "مراجعة الإصدار 1" });
  await translatedWarnings(cvReview.locator(".cv-warnings"), /^تحقّق من /);
  await checkIcons(page);

  // Recruiter: Arabic e-mails and interface, second factor confirmed in Arabic.
  const recruiterContext = await newContext();
  const recruiterApi = new Api(recruiterContext);
  const recruiter = `rtl-recruiter-${run}@example.com`;
  await recruiterApi.call("POST", "/api/v2/auth/register", { email: recruiter, password: PASSWORD, role: "recruiter", locale: "ar", accept_terms: true, marketing: false });
  const recruiterMail = await mail(recruiter);
  assert.equal(recruiterMail.subject, "أكِّد عنوان بريدك الإلكتروني");
  await recruiterApi.call("POST", "/api/v2/auth/verify-email", { token: recruiterMail.token });
  recruiterApi.email = recruiter;
  removals.push(() => recruiterApi.remove());
  const desk = await watchedPage(recruiterContext, problems);
  await preferences(desk, { language: "ar" });
  await desk.goto(`${base}/login`);
  await desk.getByLabel("البريد الإلكتروني", { exact: true }).fill(recruiter);
  await desk.getByLabel("كلمة المرور", { exact: true }).fill(PASSWORD);
  await desk.getByRole("button", { name: "تسجيل الدخول", exact: true }).click();
  await desk.getByRole("heading", { level: 1, name: "المصادقة الثنائية", exact: true }).waitFor();
  assert.equal((await desk.request.get(`${base}/api/v2/orgs`)).status(), 403, "no recruiter data before the second factor");
  await onPhone(desk, "second factor");
  await completeSecondFactor(desk, recruiter, "ar");
  const { job } = await recruiterApi.recruiter({ organization: `أطلس للتوظيف (وهمي) ${run}`, cvs: [["Python", "Docker", "FastAPI"], ["Python"], ["Docker", "Kubernetes"]] });

  await desk.goto(`${base}/account/jobs/${job}`);
  const ranking = desk.getByRole("region", { name: "ترتيب مجهول الهوية" });
  await ranking.waitFor();
  await ranking.locator(".ranking-row").first().waitFor();
  const rankingText = await ranking.innerText();
  assert.match(rankingText, /A-1/);
  assert.doesNotMatch(rankingText, ARABIC_DIGITS);
  assert.doesNotMatch(rankingText, /%/);
  await checkIcons(desk);
  await onPhone(desk, "ranking");

  await desk.goto(`${base}/account/jobs/${job}/pipeline`);
  const firstColumn = desk.getByRole("region", { name: "قيد الفحص", exact: true });
  await firstColumn.waitFor();
  await firstColumn.getByRole("listitem").first().waitFor();
  assert.equal(await firstColumn.getByRole("listitem").count(), 3);
  assert.equal(await firstColumn.getByRole("button", { name: /^نقل .+ إلى…$/ }).count(), 3, "every card keeps its keyboard alternative");
  await checkIcons(desk);
  await onPhone(desk, "pipeline");

  // The demo workbench stays English and left to right whatever the chosen language.
  await desk.goto(`${base}/`);
  await desk.getByRole("heading", { name: "A clearer view of talent.", exact: true }).waitFor();
  assert.deepEqual(await documentDirection(desk), ["en", "ltr"]);

  assert.ok(mirrored > 0, "at least one directional icon was checked");
  assert.deepEqual(problems, []);
  console.log(`RTL smoke passed: Arabic home, sign-up, e-mails, coverage, second factor, ranking and pipeline (${mirrored} directional icons mirrored).`);
} finally {
  for (const remove of removals.reverse()) await remove().catch((error) => console.error(`cleanup: ${error.message}`));
  await browser.close();
}
