// Shared setup for the account scripts: fictional accounts (+clerk_test@example.com, Clerk's test
// mode) signed in with Clerk, onboarded through the real API, second factor included for
// recruiters, then deleted here and in Clerk. Every page of a browser context shares its Clerk
// session, so pages open signed in; API calls carry the session token (ADR 0001).
import { allowTesting, base, createUser, deleteUser, enrolTotp, run, sessionToken, signIn } from "./clerk.mjs";

export { base, run };
export const mailpit = process.env.MAILPIT_URL ?? "http://host.docker.internal:8025";
export const JOB = "Backend Developer\nRequired qualifications:\n- Python\n- Docker\n- Fluent English\nPreferred qualifications:\n- Kubernetes\n- FastAPI\nTechnical environment: PostgreSQL, Redis\n";

export const cvHtml = (name, email, skills) => `<html><body style="font-family:Arial;font-size:13px"><div style="white-space:pre-line">Name: ${name}
Email: ${email}
Technical Skills
${skills.join(", ")}
Education
Degree: BSc
Field of study: Computer Science
Languages
English: Fluent</div></body></html>`;

export async function pdf(context, html) {
  const renderer = await context.newPage();
  await renderer.setContent(html);
  const buffer = await renderer.pdf({ format: "A4" });
  await renderer.close();
  return buffer;
}

export async function until(check, what, attempts = 120) {
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    const value = await check();
    if (value) return value;
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw new Error(`timed out: ${what}`);
}

/** The /api/v2 client of one browser context: a Clerk session, its token on every call. */
export class Api {
  constructor(context) {
    this.context = context;
    this.request = context.request;
    this.page = null;
  }

  async open() {
    if (!this.page) {
      await allowTesting(this.context);
      this.page = await this.context.newPage();
      this.page.setDefaultTimeout(30000);
    }
    return this.page;
  }

  async call(method, path, data, multipart) {
    const send = async () => this.request.fetch(`${base}${path}`, { method, headers: { Authorization: `Bearer ${await sessionToken(this.page)}` }, data, multipart });
    const response = await send();
    const body = response.status() === 204 ? null : await response.json().catch(() => null);
    if (!response.ok()) throw new Error(`${method} ${path}: ${response.status()} ${JSON.stringify(body)}`);
    return body;
  }

  /** A Clerk user, signed in, then onboarded with this role. Recruiters enrol a second factor and
   * sign in again with it, unless `secondFactor` is false. */
  async signUp(email, role, locale = "fr", { secondFactor = true } = {}) {
    this.email = email;
    await createUser(email);
    await this.open();
    await signIn(this.page, email);
    await this.call("POST", "/api/v2/onboarding", { role, locale, accept_terms: true, marketing: false });
    if (role === "recruiter" && secondFactor) {
      await enrolTotp(this.page, email);
      await signIn(this.page, email);
    }
    return this.call("GET", "/api/v2/me/account");
  }

  /** Sign in again (a fresh first factor, and the second one when enrolled). */
  async signIn() {
    await signIn(this.page, this.email);
    return this.call("GET", "/api/v2/me/account");
  }

  async consent(purpose, granted = true) {
    return this.call("PUT", `/api/v2/me/consents/${purpose}`, { granted });
  }

  /** Deletes the account here and in Clerk; signs in again first when the last sign-in is too old. */
  async remove() {
    try {
      await this.call("DELETE", "/api/v2/me");
    } catch (error) {
      if (!String(error.message).includes("reverification_required")) throw error;
      await signIn(this.page, this.email);
      await this.call("DELETE", "/api/v2/me");
    } finally {
      await deleteUser(this.email).catch(() => undefined);
    }
  }

  /** A confirmed fictional CV, and optionally a confirmed job post to read the coverage of. */
  async candidate({ number, skills, target = true }) {
    const file = await pdf(this.context, cvHtml(`Fictional Talent ${number}`, `talent${number}-${run}@example.com`, skills));
    const version = await this.call("POST", "/api/v2/me/cv", undefined, { file: { name: `fictional-${number}.pdf`, mimeType: "application/pdf", buffer: file }, keep_original: "false" });
    await this.call("POST", `/api/v2/me/cv/versions/${version.id}/confirm`, { warnings_acknowledged: true });
    if (!target) return { version: version.id };
    const created = await this.call("POST", "/api/v2/me/targets", { text: JOB });
    await this.call("POST", `/api/v2/me/targets/${created.id}/confirm`);
    return { version: version.id, target: created.id };
  }

  /** An organization, a confirmed offer (open and public if asked), fictional CVs imported,
   * reviewed and ranked by the worker. */
  async recruiter({ organization, cvs, publish = false }) {
    const org = (await this.call("POST", "/api/v2/orgs", { name: organization })).id;
    const job = (await this.call("POST", `/api/v2/orgs/${org}/jobs`, { text: JOB })).id;
    await this.call("POST", `/api/v2/orgs/${org}/jobs/${job}/confirm`);
    if (publish) await this.call("PATCH", `/api/v2/orgs/${org}/jobs/${job}`, { status: "open", visibility: "public" });
    const batch = (await this.call("POST", `/api/v2/orgs/${org}/jobs/${job}/imports`, { attestation: true, file_count: cvs.length })).id;
    for (const [index, item] of cvs.entries()) {
      const file = await pdf(this.context, cvHtml(`Imported Person ${index + 1}`, `imported${index + 1}-${run}@example.com`, item));
      await this.call("POST", `/api/v2/orgs/${org}/imports/${batch}/files`, undefined, { file: { name: `cv-${index + 1}.pdf`, mimeType: "application/pdf", buffer: file } });
    }
    const queue = await until(async () => {
      const items = await this.call("GET", `/api/v2/orgs/${org}/jobs/${job}/review-queue`);
      return items.length === cvs.length && items;
    }, "imported CVs parsed by the worker");
    const matches = [];
    for (const item of queue) matches.push((await this.call("POST", `/api/v2/orgs/${org}/profiles/${item.profile_id}/confirm`, { warnings_acknowledged: true })).match_id);
    await until(async () => {
      const ranking = await this.call("GET", `/api/v2/orgs/${org}/jobs/${job}/ranking`);
      return ranking.pending === 0 && ranking.groups.flatMap((group) => group.entries).length === cvs.length;
    }, "matches computed by the worker");
    return { org, job, matches };
  }
}

/** Clerk's hosts (ADR 0001 §6): its Frontend API, images, bot protection. Nothing else may be contacted. */
export function clerkHost(hostname) {
  return /\.clerk\.accounts\.dev$/.test(hostname) || hostname === "img.clerk.com" || /\.protect\.clerk\.com$/.test(hostname) || hostname === "challenges.cloudflare.com";
}

/** A page that records page errors, CSP violations and requests leaving the origin (Clerk's excepted). */
export async function watchedPage(context, problems) {
  const page = await context.newPage();
  page.setDefaultTimeout(30000);
  page.on("pageerror", (error) => problems.push(`page error: ${error.message}`));
  page.on("console", (message) => {
    if (/Content Security Policy|Refused to (apply|load|execute)/i.test(message.text())) problems.push(`CSP: ${message.text()}`);
  });
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (/^https?:$/.test(url.protocol) && url.origin !== new URL(base).origin && !clerkHost(url.hostname)) problems.push(`external request: ${url.origin}`);
  });
  return page;
}

/** Interface language and theme are stored only on an explicit choice; the scripts set them as a person would. */
export async function preferences(page, { language, theme }) {
  await page.goto(`${base}/welcome`);
  await page.evaluate(({ language: lang, theme: mode }) => {
    if (lang) localStorage.setItem("talentflow-language", lang);
    if (mode) localStorage.setItem("talentflow-theme", mode);
  }, { language, theme });
}

export async function noHorizontalOverflow(page) {
  return page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
}

/** English sentences of the CV extraction that must never reach a French or Arabic interface. */
export const ENGLISH_WARNING = /could not be reliably identified|Deterministic extraction|interpreted from source order|review field associations|dictionary-matched|was omitted|review required|review the source|Ambiguous |Multiple contact values/;

/**
 * An extraction-warning box in a translated interface: one summary sentence (`summary`), and only
 * translated lines in the folded list (no English fallback, no English sentence of the backend).
 */
export async function translatedWarnings(box, summary) {
  const lead = box.locator(".warning-summary-lead");
  await lead.waitFor();
  const sentence = (await lead.innerText()).trim();
  if (!summary.test(sentence)) throw new Error(`unexpected warning summary: ${sentence}`);
  const text = await box.textContent();
  if (ENGLISH_WARNING.test(text)) throw new Error(`English extraction warning shown: ${text.match(ENGLISH_WARNING)[0]}`);
  if (await box.locator("li[lang=en]").count()) throw new Error("a warning fell back to its English sentence");
  if (!(await box.locator(".warning-summary-details li").count())) throw new Error("the folded list of warnings is empty");
  return sentence;
}
