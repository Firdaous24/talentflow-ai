// Phase 11: recruiters confirm a second factor (TOTP, RFC 6238) after every sign-in.
// The E2E scripts enrol on the first sign-in, reading the key shown on the page, and keep
// it in memory only (fictional accounts, deleted at the end of each script).
import { createHmac } from "node:crypto";

const ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
const LABELS = {
  fr: { title: "Double authentification", start: "Générer ma clé", code: "Code", enable: "Activer la double authentification", saved: "J'ai conservé mes codes", verify: "Vérifier", recovery: "Codes de récupération" },
  en: { title: "Two-factor authentication", start: "Generate my key", code: "Code", enable: "Turn on two-factor authentication", saved: "I have saved my codes", verify: "Verify", recovery: "Recovery codes" },
  ar: { title: "المصادقة الثنائية", start: "إنشاء مفتاحي", code: "الرمز", enable: "تفعيل المصادقة الثنائية", saved: "لقد حفظت رموزي", verify: "تحقّق", recovery: "رموز الاسترداد" },
};
const HOME = { fr: "Bonjour", en: "Hello", ar: "مرحبًا" };
const secrets = new Map();
const lastStep = new Map();

function decode(secret) {
  let bits = "";
  for (const char of secret.replace(/=+$/, "").toUpperCase()) bits += ALPHABET.indexOf(char).toString(2).padStart(5, "0");
  const bytes = [];
  for (let index = 0; index + 8 <= bits.length; index += 8) bytes.push(parseInt(bits.slice(index, index + 8), 2));
  return Buffer.from(bytes);
}

export function totp(secret, step) {
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(step));
  const digest = createHmac("sha1", decode(secret)).update(counter).digest();
  const offset = digest[digest.length - 1] & 0x0f;
  return String((digest.readUInt32BE(offset) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}

/** A code the server has not accepted yet for this account (it refuses a step twice). */
async function freshCode(email) {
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

/** After "Se connecter": enrol (first sign-in) or verify, then wait for the account space. */
export async function completeSecondFactor(page, email, language = "fr") {
  const labels = LABELS[language];
  const home = page.getByRole("heading", { level: 1, name: HOME[language], exact: true });
  const gate = page.getByRole("heading", { level: 1, name: labels.title, exact: true });
  await home.or(gate).first().waitFor();
  if (await home.isVisible()) return null; // Candidates have no second factor.
  let recovery = null;
  if (await page.getByRole("button", { name: labels.start, exact: true }).isVisible()) {
    await page.getByRole("button", { name: labels.start, exact: true }).click();
    const secret = await page.locator("code[data-secret]").getAttribute("data-secret");
    secrets.set(email, secret);
    await page.getByLabel(labels.code, { exact: true }).fill(await freshCode(email));
    await page.getByRole("button", { name: labels.enable, exact: true }).click();
    recovery = await page.getByRole("list", { name: labels.recovery }).locator("code").allTextContents();
    await page.getByRole("button", { name: labels.saved, exact: true }).click();
  } else {
    if (!secrets.has(email)) throw new Error(`No second factor known for ${email}`);
    await page.getByLabel(labels.code, { exact: true }).fill(await freshCode(email));
    await page.getByRole("button", { name: labels.verify, exact: true }).click();
  }
  await home.waitFor();
  return recovery;
}
