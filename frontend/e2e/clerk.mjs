// Identity with Clerk in the E2E scripts (ADR 0001), on a development instance in test mode:
// - every address is fictional and ends with "+clerk_test@example.com": Clerk sends no e-mail
//   and accepts the code 424242;
// - a testing token (Clerk's Backend API) lets the browser past bot protection, as Clerk's own
//   testing package does: each Frontend API request carries it and the captcha is bypassed;
// - recruiters enrol a TOTP second factor; codes come from mfa.mjs.
// Needs CLERK_SECRET_KEY in the environment (docker run --env-file .env); prints no key.
import { randomBytes } from "node:crypto";
import { totp } from "./mfa.mjs";

export const base = process.env.APP_URL ?? "http://host.docker.internal:5173";
export const CODE = "424242";
export const run = Date.now().toString(36);
const API = (process.env.CLERK_API_URL ?? "https://api.clerk.com/v1").replace(/\/$/, "");
const secrets = new Map(); // TOTP keys of this run's fictional recruiters (memory only).
const passwords = new Map();
let setup = null;

/** A fictional test-mode address: "+clerk_test" makes Clerk skip e-mail and accept 424242. */
export function testEmail(label) {
  return `${label}-${run}+clerk_test@example.com`;
}

export function passwordFor(email) {
  if (!passwords.has(email)) passwords.set(email, `Fictional-${randomBytes(12).toString("base64url")}-e2e`);
  return passwords.get(email);
}

export async function backendApi(method, path, body) {
  const secret = process.env.CLERK_SECRET_KEY;
  if (!secret) throw new Error("CLERK_SECRET_KEY is required (docker run --env-file .env).");
  const response = await fetch(`${API}${path}`, { method, headers: { Authorization: `Bearer ${secret}`, "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
  const data = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok && response.status !== 404) throw new Error(`Clerk ${method} ${path.split("?")[0]}: ${response.status} ${JSON.stringify(data?.errors?.map((error) => error.code) ?? [])}`);
  return response.status === 404 ? null : data;
}

/** The instance (from the app's public runtime config) and a testing token, once per script. */
export async function clerkSetup() {
  if (setup) return setup;
  const { clerkPublishableKey: key } = await (await fetch(`${base}/runtime-config.json`)).json();
  if (!key) throw new Error("The frontend has no Clerk publishable key (runtime-config.json).");
  const encoded = key.replace(/^pk_(test|live)_/, "");
  const fapi = Buffer.from(encoded, "base64").toString("ascii").replace(/\$$/, "");
  const { token } = await backendApi("POST", "/testing_tokens");
  setup = { fapi, token };
  return setup;
}

/** Route Clerk's Frontend API through the testing token, for every page of the context. */
export async function allowTesting(context) {
  const { fapi, token } = await clerkSetup();
  const pattern = new RegExp(`^https://${fapi.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}/v1/`);
  await context.route(pattern, async (route) => {
    const url = new URL(route.request().url());
    url.searchParams.set("__clerk_testing_token", token);
    if (route.request().isNavigationRequest()) return route.continue({ url: url.toString() });
    const response = await route.fetch({ url: url.toString() });
    const json = await response.json().catch(() => null);
    if (!json) return route.fulfill({ response });
    if (json.response?.captcha_bypass === false) json.response.captcha_bypass = true;
    if (json.client?.captcha_bypass === false) json.client.captcha_bypass = true;
    return route.fulfill({ response, json });
  });
}

/** A Clerk user made through the Backend API (sign-up itself is tested once, in auth-smoke). */
export async function createUser(email) {
  const user = await backendApi("POST", "/users", { email_address: [email], password: passwordFor(email), skip_password_checks: true });
  return user.id;
}

/** Deletes this run's Clerk user if it still exists (the backend normally deletes it). */
export async function deleteUser(email) {
  const users = await backendApi("GET", `/users?email_address=${encodeURIComponent(email)}`);
  for (const user of users ?? []) await backendApi("DELETE", `/users/${user.id}`);
}

export async function clerkReady(page) {
  await page.waitForFunction(() => window.Clerk?.loaded === true, undefined, { timeout: 30000 });
}

/** A code from the authenticator, never a step Clerk has already seen for this address. */
const lastStep = new Map();
export async function code(email) {
  for (;;) {
    const now = Math.floor(Date.now() / 30_000);
    const step = Math.max(now, (lastStep.get(email) ?? -1) + 1);
    if (step <= now + 1) {
      lastStep.set(email, step);
      return totp(secrets.get(email), step);
    }
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
}

/**
 * Signs this page's context in: the password; on a browser Clerk does not know yet ("client
 * trust"), the e-mail code (424242 in test mode); then the TOTP code when one is enrolled.
 */
export async function signIn(page, email, path = "/welcome") {
  await page.goto(`${base}${path}`);
  await clerkReady(page);
  const second = secrets.has(email) ? await code(email) : null;
  const outcome = await page.evaluate(async ({ identifier, password, totpCode, emailCode }) => {
    const clerk = window.Clerk;
    if (clerk.session) await clerk.signOut();
    let attempt = await clerk.client.signIn.create({ identifier, password });
    if (attempt.status === "needs_client_trust") {
      const factor = attempt.supportedSecondFactors?.find((item) => item.strategy === "email_code");
      if (!factor) return "needs_client_trust without an e-mail code";
      await attempt.prepareSecondFactor({ strategy: "email_code", emailAddressId: factor.emailAddressId });
      attempt = await attempt.attemptSecondFactor({ strategy: "email_code", code: emailCode });
    }
    if (attempt.status === "needs_second_factor" && totpCode) attempt = await attempt.attemptSecondFactor({ strategy: "totp", code: totpCode });
    if (attempt.status !== "complete") return attempt.status;
    await clerk.setActive({ session: attempt.createdSessionId });
    return "complete";
  }, { identifier: email, password: passwordFor(email), totpCode: second, emailCode: CODE });
  if (outcome !== "complete") throw new Error(`Clerk sign-in for a test user stopped at: ${outcome}`);
}

/** Enrols a TOTP second factor for the signed-in user (as the security page would) and keeps its key. */
export async function enrolTotp(page, email) {
  const secret = await page.evaluate(async () => (await window.Clerk.user.createTOTP()).secret);
  secrets.set(email, secret);
  await page.evaluate(async (value) => {
    await window.Clerk.user.verifyTOTP({ code: value });
  }, await code(email));
  return secret;
}

export function rememberSecret(email, secret) {
  secrets.set(email, secret);
}

export function hasSecondFactor(email) {
  return secrets.has(email);
}

/** The current session token (one minute long; Clerk refreshes it). */
export async function sessionToken(page) {
  return page.evaluate(() => window.Clerk.session?.getToken());
}

/** Types a one-time code into Clerk's code field (six boxes, one input). */
export async function typeCode(page, value) {
  const field = page.locator("input[autocomplete='one-time-code'], input[name='code']").first();
  await field.waitFor();
  await field.click();
  await page.keyboard.type(value, { delay: 30 });
}

const visible = async (locator) => locator.isVisible().catch(() => false);

/** Clerk's own sign-up form, as a person fills it: address, password, then the e-mail code. */
export async function signUpThroughForm(page, email, submit = /^(Continuer|Continue|متابعة)$/) {
  await page.locator("input[name=emailAddress]").fill(email);
  await page.locator("input[name=password]").fill(passwordFor(email));
  await page.getByRole("button", { name: submit }).last().click();
  await typeCode(page, CODE);
}

/**
 * Clerk's own sign-in form: address and password, then whichever code Clerk asks: the e-mail
 * code on a browser it does not know yet (424242 in test mode), or the authenticator code.
 */
export async function signInThroughForm(page, email, submit = /^(Continuer|Continue|متابعة)$/) {
  await page.locator("input[name=identifier]").fill(email);
  const password = page.locator("input[name=password]");
  if (!(await visible(password))) await page.getByRole("button", { name: submit }).last().click();
  await password.fill(passwordFor(email));
  await page.getByRole("button", { name: submit }).last().click();
  const field = page.locator("input[autocomplete='one-time-code']").first();
  for (let step = 0; step < 3; step += 1) {
    const left = page.waitForURL((url) => !url.pathname.startsWith("/login"), { timeout: 20000 }).then(() => "left");
    const asked = field.waitFor({ state: "visible", timeout: 20000 }).then(() => "code");
    if ((await Promise.race([left, asked])) === "left") return;
    const card = await page.locator(".cl-cardBox").first().innerText().catch(() => "");
    const authenticator = hasSecondFactor(email) && /authenticat|authentification|المصادقة/i.test(card);
    await typeCode(page, authenticator ? await code(email) : CODE);
    await field.waitFor({ state: "detached", timeout: 20000 }).catch(() => undefined);
  }
}

/** Enrols an authenticator app through Clerk's security settings (English interface). */
export async function enrolTotpThroughProfile(page, email) {
  await page.getByRole("button", { name: /add two-step verification/i }).first().click();
  await page.getByText(/authenticator app/i).first().click();
  await page.getByRole("button", { name: /can.t scan/i }).first().click();
  const secret = (await page.locator(".cl-userProfile-root, .cl-rootBox").getByText(/^[A-Z2-7]{16,}$/).first().innerText()).replace(/\s+/g, "");
  rememberSecret(email, secret);
  await page.getByRole("button", { name: /^continue$/i }).last().click();
  await typeCode(page, await code(email));
  await page.getByRole("button", { name: /^(continue|finish)$/i }).last().click().catch(() => undefined);
  await page.getByRole("button", { name: /^finish$/i }).last().click().catch(() => undefined);
  return secret;
}

/** Answers Clerk's reverification modal with an authenticator code. */
export async function reverifyWithTotp(page, email) {
  await typeCode(page, await code(email));
}

const SPACE = {
  fr: { candidate: /Je suis candidat·e/, recruiter: /Je recrute/, terms: /J'accepte les conditions d'utilisation/, open: "Ouvrir mon espace", home: "Bonjour", delete: "Supprimer définitivement mon compte", deleted: "Votre compte et ses données personnelles ont été supprimés." },
  en: { candidate: /I am a candidate/, recruiter: /I am recruiting/, terms: /I accept the terms of use/, open: "Open my space", home: "Hello", delete: "Permanently delete my account", deleted: "Your account and its personal data have been deleted." },
  ar: { candidate: /أنا مرشّح/, recruiter: /أنا أوظّف/, terms: /أوافق على شروط الاستخدام/, open: "فتح فضائي", home: "مرحبًا", delete: "حذف حسابي نهائيًّا", deleted: "حُذف حسابك وبياناته الشخصية." },
};

/**
 * A fictional account for a script: the Clerk user (Backend API), signed in on this page, our
 * onboarding page filled as a person would, and, for a recruiter, an authenticator app enrolled
 * and the session signed in again with it. Ends on the account space.
 */
export async function accountFor(page, email, role, language = "fr") {
  const labels = SPACE[language];
  await createUser(email);
  await signIn(page, email);
  await page.goto(`${base}/onboarding`);
  await page.getByRole("radio", { name: labels[role] }).check();
  await page.getByRole("checkbox", { name: labels.terms }).check();
  await page.getByRole("button", { name: labels.open, exact: true }).click();
  if (role === "recruiter") {
    await page.waitForURL((url) => url.pathname.startsWith("/account"));
    await enrolTotp(page, email);
    await signIn(page, email, "/account");
  }
  await page.getByRole("heading", { level: 1, name: labels.home, exact: true }).waitFor();
}

/** Deletes the account from its space (Clerk asks for the password again after 10 minutes). */
export async function deleteThroughSpace(page, email, language = "fr") {
  const labels = SPACE[language];
  await page.goto(`${base}/account`);
  await page.getByRole("heading", { level: 1, name: labels.home, exact: true }).waitFor();
  await page.getByRole("button", { name: labels.delete, exact: true }).click();
  const password = page.locator(".cl-modalContent input[name=password], [role=dialog] input[type=password]").first();
  const done = page.getByText(labels.deleted, { exact: true });
  if ((await Promise.race([done.waitFor().then(() => "done"), password.waitFor().then(() => "password")])) === "password") {
    await password.fill(passwordFor(email));
    await page.keyboard.press("Enter");
    await done.waitFor();
  }
}
