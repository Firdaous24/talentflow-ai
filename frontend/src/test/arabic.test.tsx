import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { resetCsrf } from "../auth/api";
import { i18n, intlLocale } from "../i18n";
import { ar } from "../i18n/ar";
import { en } from "../i18n/en";
import { fr } from "../i18n/fr";
import { formatDate } from "../public/candidate/shared";

/** Arabic interface (phase 11): complete translation, right to left, Western digits. */
const PLURAL = /_(zero|one|two|few|many|other)$/;
const ARABIC_FORMS = ["zero", "one", "two", "few", "many", "other"];
const placeholders = (text: string) => [...text.matchAll(/\{\{(\w+)\}\}/g)].map((match) => match[1]).sort();

function leaves(tree: unknown, prefix = ""): Map<string, string> {
  const result = new Map<string, string>();
  if (typeof tree === "string") result.set(prefix, tree);
  else if (Array.isArray(tree)) tree.forEach((item, index) => leaves(item, `${prefix}[${index}]`).forEach((value, key) => result.set(key, value)));
  else if (tree && typeof tree === "object") Object.entries(tree).forEach(([key, value]) => leaves(value, prefix ? `${prefix}.${key}` : key).forEach((text, path) => result.set(path, text)));
  return result;
}

function server() {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    const path = new URL(url, "http://localhost").pathname;
    if (path === "/api/v2/auth/csrf") return new Response(JSON.stringify({ csrf_token: "csrf" }), { status: 200, headers: { "Content-Type": "application/json" } });
    if (path === "/api/v1/health") return new Response(JSON.stringify({ status: "ok", service: "talentflow-ai", version: "1.0.0-rc.2" }), { status: 200, headers: { "Content-Type": "application/json" } });
    return new Response(JSON.stringify({ detail: { code: "not_authenticated", message: "Sign in." } }), { status: 401, headers: { "Content-Type": "application/json" } });
  }));
}

beforeEach(async () => {
  resetCsrf();
  await i18n.changeLanguage("fr");
});
afterEach(async () => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  window.localStorage.clear();
  await i18n.changeLanguage("fr");
});

describe("Arabic dictionary", () => {
  const french = leaves(fr);
  const arabic = leaves(ar);
  const english = leaves(en);

  it("translates every French key, with the same placeholders and markup", () => {
    for (const [key, text] of french) {
      if (PLURAL.test(key)) continue;
      expect(arabic.has(key), key).toBe(true);
      expect(english.has(key), key).toBe(true);
      expect(placeholders(arabic.get(key) ?? ""), key).toEqual(placeholders(text));
      expect((arabic.get(key) ?? "").trim() === "", key).toBe(text.trim() === "");
    }
    expect(ar.register.terms).toMatch(/<terms>.+<\/terms>.*<privacy>.+<\/privacy>/);
    for (const [key] of arabic) if (!PLURAL.test(key)) expect(french.has(key), key).toBe(true);
  });

  it("gives every plural key the six Arabic forms", () => {
    const bases = [...french.keys()].filter((key) => key.endsWith("_other")).map((key) => key.slice(0, -"_other".length));
    expect(bases.length).toBeGreaterThan(10);
    for (const base of bases) {
      for (const form of ARABIC_FORMS) expect(arabic.has(`${base}_${form}`), `${base}_${form}`).toBe(true);
      const others = placeholders(french.get(`${base}_other`) ?? "").filter((name) => name !== "count");
      for (const form of ARABIC_FORMS) expect(placeholders(arabic.get(`${base}_${form}`) ?? "").filter((name) => name !== "count"), `${base}_${form}`).toEqual(others);
      for (const form of ["few", "many", "other"]) expect(arabic.get(`${base}_${form}`), `${base}_${form}`).toContain("{{count}}");
    }
  });

  it("selects the right plural form and keeps Western digits", async () => {
    await i18n.changeLanguage("ar");
    expect(i18n.t("recruiter.ranking.pending", { count: 0 })).toBe("لا ملفات قيد الحساب");
    expect(i18n.t("recruiter.ranking.pending", { count: 1 })).toBe("ملف واحد قيد الحساب");
    expect(i18n.t("recruiter.ranking.pending", { count: 2 })).toBe("ملفان قيد الحساب");
    expect(i18n.t("recruiter.ranking.pending", { count: 3 })).toBe("3 ملفات قيد الحساب");
    expect(i18n.t("recruiter.ranking.pending", { count: 11 })).toBe("11 ملفًّا قيد الحساب");
    expect(i18n.t("recruiter.ranking.pending", { count: 100 })).toBe("100 ملف قيد الحساب");
    expect(intlLocale("ar")).toBe("ar-u-nu-latn");
    const date = formatDate("2026-12-02T10:00:00Z", "ar");
    expect(date).toMatch(/2026/);
    expect(date).not.toMatch(/[٠-٩۰-۹]/);
    // Offsets stay one left-to-right run inside Arabic text.
    expect(i18n.t("candidate.coverage.chars", { start: 45, end: 51 })).toBe("الأحرف ⁦45–51⁩");
  });
});

describe("Right to left", () => {
  it("turns public pages right to left in Arabic, and keeps the demo English and left to right", async () => {
    server();
    const user = userEvent.setup();
    const { unmount } = render(<MemoryRouter initialEntries={["/welcome"]}><App /></MemoryRouter>);
    await user.click(await screen.findByRole("button", { name: "العربية" }));
    await waitFor(() => expect(document.documentElement.dir).toBe("rtl"));
    expect(document.documentElement.lang).toBe("ar");
    expect(await screen.findByRole("heading", { level: 1, name: "قرارات توظيف تستند إلى الأدلة." })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "العربية" })).toHaveAttribute("aria-pressed", "true");
    expect(window.localStorage.getItem("talentflow-language")).toBe("ar");
    expect(document.body.textContent).not.toMatch(/[٠-٩۰-۹]/);
    unmount();

    render(<MemoryRouter initialEntries={["/"]}><App /></MemoryRouter>);
    await waitFor(() => expect(document.documentElement.dir).toBe("ltr"));
    expect(document.documentElement.lang).toBe("en");
  });
});
