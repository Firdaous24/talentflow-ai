import { mkdir } from "node:fs/promises";
import { chromium } from "playwright";
import { allowTesting } from "./clerk.mjs";

// Review captures of the public screens, light and dark, in French, with Clerk's embedded
// sign-up and sign-in forms (ADR 0001). Writes PNG files to OUT_DIR (mount a host folder
// there). No account is created; the testing token only keeps bot protection out of the way.
const base = process.env.APP_URL ?? "http://host.docker.internal:5173";
const out = process.env.OUT_DIR ?? "/out";
await mkdir(out, { recursive: true });
const screens = [
  { name: "welcome", path: "/welcome", heading: "Des décisions de recrutement qui s'appuient sur des preuves.", fullPage: true },
  { name: "sign-up", path: "/register", heading: "Créer un compte" },
  { name: "sign-in", path: "/login", heading: "Se connecter" },
];
const browser = await chromium.launch({ headless: true });
try {
  for (const theme of ["light", "dark"]) {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, reducedMotion: "reduce" });
    await context.addInitScript((value) => localStorage.setItem("talentflow-theme", value), theme);
    await allowTesting(context);
    const page = await context.newPage();
    for (const screen of screens) {
      await page.goto(`${base}${screen.path}`);
      await page.getByRole("heading", { level: 1, name: screen.heading, exact: true }).waitFor();
      if (screen.path !== "/welcome") await page.locator("input[name=emailAddress], input[name=identifier]").waitFor();
      if (screen.name === "sign-up") await page.locator("input[name=emailAddress]").fill("juno.fictional@example.com");
      await page.evaluate(() => document.fonts.ready);
      await page.screenshot({ path: `${out}/${screen.name}-${theme}.png`, fullPage: !!screen.fullPage });
    }
    await context.close();
  }
  console.log(`screenshots written to ${out}`);
} finally {
  await browser.close();
}
