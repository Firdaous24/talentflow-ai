import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import { ar } from "./ar";
import { en } from "./en";
import { fr } from "./fr";

/**
 * Public pages and account spaces are translated: French by default, English, and Modern
 * Standard Arabic (right to left, phase 11). The local demo workbench keeps its English
 * labels, which the end-to-end tests read, and stays left to right.
 * The choice is stored only when the person clicks a language (like the theme).
 */
export type Language = "fr" | "en" | "ar";
export const LANGUAGES: Language[] = ["fr", "en", "ar"];
const STORAGE_KEY = "talentflow-language";

function isLanguage(value: unknown): value is Language {
  return value === "fr" || value === "en" || value === "ar";
}

function storedLanguage(): Language | null {
  try {
    const value = localStorage.getItem(STORAGE_KEY);
    return isLanguage(value) ? value : null;
  } catch {
    return null;
  }
}

void i18n.use(initReactI18next).init({
  resources: { fr: { translation: fr }, en: { translation: en }, ar: { translation: ar } },
  lng: storedLanguage() ?? "fr",
  fallbackLng: "fr",
  supportedLngs: LANGUAGES,
  interpolation: { escapeValue: false },
  returnNull: false,
});

export function setLanguage(language: Language) {
  try {
    localStorage.setItem(STORAGE_KEY, language);
  } catch {
    /* Storage can be unavailable (private mode); the language still applies now. */
  }
  void i18n.changeLanguage(language);
}

export function currentLanguage(): Language {
  return isLanguage(i18n.language) ? i18n.language : "fr";
}

export function direction(language: string): "rtl" | "ltr" {
  return language === "ar" ? "rtl" : "ltr";
}

/** The Intl locale of a language: Arabic keeps Western digits (latn numbering system, design §7.4). */
export function intlLocale(language: string): string {
  return language === "ar" ? "ar-u-nu-latn" : language;
}

export { i18n };
