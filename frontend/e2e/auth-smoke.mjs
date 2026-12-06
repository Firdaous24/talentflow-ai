import assert from "node:assert/strict";
import { chromium } from "playwright";
import { allowTesting, backendApi, base, deleteUser, enrolTotpThroughProfile, reverifyWithTotp, sessionToken, signInThroughForm, signUpThroughForm, testEmail } from "./clerk.mjs";
import { clerkHost } from "./platform.mjs";

// Accounts with Clerk (ADR 0001) against the real stack (nginx -> FastAPI -> PostgreSQL) and a
// Clerk development instance in test mode: sign-up in Clerk's embedded form (e-mail code 424242),
// onboarding (role, terms, consents), the session token on every API call and no cookie
// credential, sign-out, sign-in, and deletion here and in Clerk; in French for a candidate, then
// in English for a recruiter, who enrols an authenticator app in Clerk's security settings and
// confirms it before reaching any data. The demo keeps working without an account.
// Fictional addresses only (+clerk_test@example.com).
const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
await allowTesting(context);
const page = await context.newPage();
page.setDefaultTimeout(30000);
const pageErrors = [];
const externalRequests = [];
const cspViolations = [];
page.on("pageerror", (error) => pageErrors.push(error.message));
page.on("console", (message) => {
  if (/Content Security Policy/i.test(message.text())) cspViolations.push(message.text());
});
page.on("request", (request) => {
  const url = new URL(request.url());
  if (/^https?:$/.test(url.protocol) && url.origin !== new URL(base).origin && !clerkHost(url.hostname)) externalRequests.push(url.origin);
});
const candidate = testEmail("candidate");
const recruiter = testEmail("recruiter");

async function api(method, path, { token = true, data } = {}) {
  const headers = token ? { Authorization: `Bearer ${await sessionToken(page)}` } : {};
  return page.request.fetch(`${base}${path}`, { method, headers, data });
}

async function clerkUserExists(email) {
  return ((await backendApi("GET", `/users?email_address=${encodeURIComponent(email)}`)) ?? []).length > 0;
}

async function until(check, what) {
  for (let attempt = 0; attempt < 40; attempt += 1) {
    if (await check()) return;
    await page.waitForTimeout(500);
  }
  throw new Error(`timed out: ${what}`);
}

try {
  // Public home: French by default, permanent demo warning, Morocco-only notice.
  await page.goto(`${base}/welcome`);
  await page.getByRole("heading", { level: 1, name: "Des décisions de recrutement qui s'appuient sur des preuves." }).waitFor();
  const banner = page.getByRole("note");
  assert.match(await banner.innerText(), /Version de démonstration/i);
  assert.match(await banner.innerText(), /Maroc/);

  // French candidate: Clerk's form, the e-mail code, then our onboarding.
  await page.getByRole("main").getByRole("link", { name: "Créer un compte", exact: true }).click();
  await page.getByRole("heading", { level: 1, name: "Créer un compte" }).waitFor();
  await page.getByText("Avec une adresse e-mail ou un compte Google. Votre rôle se choisit juste après.", { exact: true }).waitFor();
  await signUpThroughForm(page, candidate);
  await page.getByRole("heading", { level: 1, name: "Quel espace voulez-vous ouvrir ?" }).waitFor();
  assert.equal(new URL(page.url()).pathname, "/onboarding");
  assert.equal((await api("GET", "/api/v2/me/account")).status(), 403, "no local account before onboarding");
  await page.getByRole("button", { name: "Ouvrir mon espace", exact: true }).click();
  await page.getByText("Cette case est nécessaire pour créer un compte.", { exact: true }).waitFor();
  await page.getByRole("radio", { name: /Je suis candidat·e/ }).check();
  await page.getByRole("checkbox", { name: /J'accepte les conditions d'utilisation/ }).check();
  await page.getByRole("button", { name: "Ouvrir mon espace", exact: true }).click();
  await page.getByRole("heading", { level: 1, name: "Bonjour", exact: true }).waitFor();
  await page.getByText("Espace candidat", { exact: true }).waitFor();
  await page.getByText(`Connecté·e en tant que ${candidate.toLowerCase()}`, { exact: true }).waitFor();

  // The session token is the only credential: Clerk's cookies alone open nothing, no CSRF token exists.
  assert.equal((await api("GET", "/api/v2/candidate/overview")).status(), 200);
  assert.equal((await api("GET", "/api/v2/orgs")).status(), 403, "candidates cannot use recruiter routes");
  assert.equal((await api("GET", "/api/v2/me/account", { token: false })).status(), 401, "a cookie is never a credential");
  assert.equal((await api("PUT", "/api/v2/me/consents/marketing", { data: { granted: true } })).status(), 200, "no CSRF token needed with a bearer token");
  assert.equal((await api("PUT", "/api/v2/me/consents/marketing", { token: false, data: { granted: false } })).status(), 401);

  // The session survives a reload; sign-out goes through Clerk.
  await page.reload();
  await page.getByRole("heading", { level: 1, name: "Bonjour", exact: true }).waitFor();
  await page.getByRole("button", { name: "Se déconnecter", exact: true }).click();
  await page.getByText("Vous êtes déconnecté·e.", { exact: true }).waitFor();
  assert.equal(await page.evaluate(() => window.Clerk?.session ?? null), null);

  // Sign in again in Clerk's form, then delete the account: here and in Clerk.
  await page.goto(`${base}/login`);
  await page.getByRole("heading", { level: 1, name: "Se connecter", exact: true }).waitFor();
  await signInThroughForm(page, candidate);
  await page.getByRole("heading", { level: 1, name: "Bonjour", exact: true }).waitFor();
  const zone = page.locator("section", { has: page.getByRole("heading", { name: "Supprimer mon compte" }) });
  await zone.getByText("Par sécurité, il peut vous être demandé de confirmer votre identité juste avant.", { exact: true }).waitFor();
  await zone.getByRole("button", { name: "Supprimer définitivement mon compte", exact: true }).click();
  await page.getByText("Votre compte et ses données personnelles ont été supprimés.", { exact: true }).waitFor();
  assert.equal(new URL(page.url()).pathname, "/welcome");
  await until(async () => !(await clerkUserExists(candidate)), "the Clerk user deleted with the account");

  // English recruiter: the language switch is explicit and stored on click.
  await page.getByRole("button", { name: "English", exact: true }).click();
  await page.getByRole("heading", { level: 1, name: "Hiring decisions grounded in evidence." }).waitFor();
  assert.equal(await page.evaluate(() => localStorage.getItem("talentflow-language")), "en");
  await page.goto(`${base}/register`);
  await page.getByRole("heading", { level: 1, name: "Create an account" }).waitFor();
  await signUpThroughForm(page, recruiter);
  await page.getByRole("heading", { level: 1, name: "Which space do you want to open?" }).waitFor();
  await page.getByRole("radio", { name: /I am recruiting/ }).check();
  await page.getByRole("checkbox", { name: /I accept the terms of use/ }).check();
  await page.getByRole("button", { name: "Open my space", exact: true }).click();

  // Decision D11: nothing of the recruiter space before an authenticator app is enrolled and verified.
  await page.getByRole("heading", { level: 1, name: "Two-factor authentication", exact: true }).waitFor();
  await page.getByRole("heading", { name: "Set up your authenticator app" }).waitFor();
  const gated = await api("GET", "/api/v2/orgs");
  assert.equal(gated.status(), 403);
  assert.equal((await gated.json()).detail.code, "mfa_required");
  await enrolTotpThroughProfile(page, recruiter);
  await page.getByRole("button", { name: "Confirm with a code", exact: true }).click();
  await reverifyWithTotp(page, recruiter);
  await page.getByRole("heading", { level: 1, name: "Hello", exact: true }).waitFor();
  await page.getByText("Recruiter space", { exact: true }).waitFor();
  assert.equal((await api("GET", "/api/v2/candidate/overview")).status(), 403, "recruiters cannot use candidate routes");
  await page.getByLabel("Organization name", { exact: true }).fill("Fictional Hiring Co");
  await page.getByRole("button", { name: "Create the organization", exact: true }).click();
  const organizations = page.getByRole("list", { name: "Organization" });
  await organizations.getByText("Fictional Hiring Co", { exact: true }).waitFor();
  await organizations.getByText("1 member", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await page.getByText("You are signed out.", { exact: true }).waitFor();

  // Signing in again asks Clerk for the authenticator code; then the account is deleted.
  await page.goto(`${base}/login`);
  await signInThroughForm(page, recruiter);
  await page.getByRole("heading", { level: 1, name: "Hello", exact: true }).waitFor();
  const recruiterZone = page.locator("section", { has: page.getByRole("heading", { name: "Delete my account" }) });
  await recruiterZone.getByRole("button", { name: "Permanently delete my account", exact: true }).click();
  await page.getByText("Your account and its personal data have been deleted.", { exact: true }).waitFor();
  await until(async () => !(await clerkUserExists(recruiter)), "the recruiter's Clerk user deleted");

  // Narrow screens: Clerk's sign-up form fits without horizontal scrolling.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`${base}/register`);
  await page.locator("input[name=emailAddress]").waitFor();
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), "no horizontal overflow on mobile");
  await page.setViewportSize({ width: 1280, height: 900 });

  // The demo still works without any account.
  await context.clearCookies();
  await page.goto(base);
  await page.getByRole("heading", { name: "A clearer view of talent.", exact: true }).waitFor();
  await page.getByRole("link", { name: "My account", exact: true }).waitFor();

  assert.deepEqual(pageErrors, []);
  assert.deepEqual([...new Set(externalRequests)], []);
  assert.deepEqual(cspViolations, []);
  console.log("auth-smoke: FR candidate and EN recruiter sign-up in Clerk, onboarding, bearer token, second factor, sign-out, sign-in and deletion here and in Clerk passed");
} finally {
  for (const email of [candidate, recruiter]) await deleteUser(email).catch(() => undefined);
  await browser.close();
}
