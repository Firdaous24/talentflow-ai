// Shared setup for the phase 11 scripts (rtl-smoke, a11y-smoke, screenshots-phase11): fictional
// accounts (example.com) created through the real API and Mailpit, second factor included, then
// deleted. A browser context's `request` shares its cookies, so pages open signed in.
import { totp } from "./mfa.mjs";

export const base = process.env.APP_URL ?? "http://host.docker.internal:5173";
export const mailpit = process.env.MAILPIT_URL ?? "http://host.docker.internal:8025";
export const PASSWORD = "a long fictional passphrase for phase eleven";
export const run = Date.now().toString(36);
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

export async function mail(address, pattern = /\/verify-email\?token=([A-Za-z0-9_-]+)/) {
  for (let attempt = 0; attempt < 60; attempt += 1) {
    const { messages = [] } = await (await fetch(`${mailpit}/api/v1/search?query=${encodeURIComponent(`to:"${address}"`)}`)).json();
    for (const summary of messages) {
      const message = await (await fetch(`${mailpit}/api/v1/message/${summary.ID}`)).json();
      const match = message.Text?.match(pattern);
      if (match) return { token: match[1], subject: message.Subject };
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  throw new Error(`No e-mail for ${address}`);
}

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

/** The /api/v2 client of one browser context (CSRF, second factor, multipart uploads). */
export class Api {
  constructor(context) {
    this.context = context;
    this.request = context.request;
    this.csrf = null;
    this.secret = null;
    this.lastStep = -1;
  }

  async token() {
    if (!this.csrf) this.csrf = (await (await this.request.get(`${base}/api/v2/auth/csrf`)).json()).csrf_token;
    return this.csrf;
  }

  async call(method, path, data, multipart) {
    const send = async () => this.request.fetch(`${base}${path}`, { method, headers: method === "GET" ? {} : { "X-CSRF-Token": await this.token() }, data, multipart });
    let response = await send();
    if (response.status() === 403 && method !== "GET" && (await response.text()).includes("csrf_failed")) {
      this.csrf = null;
      response = await send();
    }
    const body = response.status() === 204 ? null : await response.json().catch(() => null);
    if (!response.ok()) throw new Error(`${method} ${path}: ${response.status()} ${JSON.stringify(body)}`);
    return body;
  }

  code() {
    const now = Math.floor(Date.now() / 30_000);
    this.lastStep = Math.max(now, this.lastStep + 1);
    if (this.lastStep > now + 1) throw new Error("second factor used too often within one minute");
    return totp(this.secret, this.lastStep);
  }

  async signUp(email, role, locale = "fr") {
    await this.call("POST", "/api/v2/auth/register", { email, password: PASSWORD, role, locale, accept_terms: true, marketing: false });
    await this.call("POST", "/api/v2/auth/verify-email", { token: (await mail(email)).token });
    this.email = email;
    return this.signIn();
  }

  /** Sign in, enrolling or confirming the second factor of a recruiter unless `secondFactor` is false. */
  async signIn({ secondFactor = true } = {}) {
    const body = await this.call("POST", "/api/v2/auth/login", { email: this.email, password: PASSWORD });
    this.csrf = body.csrf_token;
    const { mfa } = body.account;
    if (!secondFactor || !mfa.required || mfa.verified) return body.account;
    if (!mfa.enabled) {
      this.secret = (await this.call("POST", "/api/v2/auth/mfa/setup")).secret;
      const enabled = await this.call("POST", "/api/v2/auth/mfa/enable", { code: this.code() });
      this.csrf = enabled.csrf_token;
      return enabled.account;
    }
    const verified = await this.call("POST", "/api/v2/auth/mfa/verify", { code: this.code() });
    this.csrf = verified.csrf_token;
    return verified.account;
  }

  async consent(purpose, granted = true) {
    return this.call("PUT", `/api/v2/me/consents/${purpose}`, { granted });
  }

  async remove() {
    await this.call("DELETE", "/api/v2/me", { password: PASSWORD });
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

/** A page that records page errors, CSP violations and requests leaving the origin. */
export async function watchedPage(context, problems) {
  const page = await context.newPage();
  page.setDefaultTimeout(30000);
  page.on("pageerror", (error) => problems.push(`page error: ${error.message}`));
  page.on("console", (message) => {
    if (/Content Security Policy|Refused to (apply|load|execute)/i.test(message.text())) problems.push(`CSP: ${message.text()}`);
  });
  page.on("request", (request) => {
    if (/^https?:/.test(request.url()) && new URL(request.url()).origin !== new URL(base).origin) problems.push(`external request: ${request.url()}`);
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
