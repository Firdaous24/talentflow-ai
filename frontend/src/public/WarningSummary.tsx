import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { intlLocale } from "../i18n";
import type { ExtractionWarning } from "./candidate/api";

/** Who reads the warnings: the candidate about their own CV, or a recruiter about an imported one. */
export type WarningAudience = "candidate" | "recruiter";
/** One line of the list: a translated sentence, or the English sentence of the backend when its code (or a name in it) is unknown here. */
export interface WarningLine {
  text: string;
  fallback: boolean;
}

/** Responses stored before the codes only carry the English sentences: each one then shows as is. */
export function withCodes(details: ExtractionWarning[] | undefined, messages: string[]): ExtractionWarning[] {
  return details ?? messages.map((message) => ({ code: "unrecognized", params: {}, message }));
}

/**
 * The lines to show, in the order of the extraction. Fields that could not be found are grouped in
 * one line, at the place of the first one, so that the list stays short.
 */
export function warningLines(warnings: ExtractionWarning[], audience: WarningAudience, t: TFunction, exists: (key: string) => boolean, language: string): WarningLine[] {
  const own = audience === "candidate" ? "extraction.yours" : "extraction.names";
  const missing: string[] = [];
  const lines: (WarningLine | "missing")[] = [];
  for (const warning of warnings) {
    const { field, section } = warning.params;
    if (warning.code === "field_not_identified" && field !== undefined && exists(`${own}.${field}`)) {
      if (!missing.length) lines.push("missing");
      missing.push(t(`${own}.${field}`));
      continue;
    }
    const key = `extraction.codes.${warning.code}`;
    const known = exists(key) && (field === undefined || exists(`extraction.names.${field}`)) && (section === undefined || exists(`extraction.sections.${section}`));
    lines.push(known
      ? { text: t(key, { field: field === undefined ? undefined : t(`extraction.names.${field}`), section: section === undefined ? undefined : t(`extraction.sections.${section}`) }), fallback: false }
      : { text: warning.message, fallback: true });
  }
  const fields = new Intl.ListFormat(intlLocale(language), { type: "conjunction" }).format(missing);
  // One sentence for one field, another for several (no number in it, so no plural forms).
  const grouped = audience === "recruiter" ? t("extraction.missingRecruiter", { fields }) : t(missing.length === 1 ? "extraction.missingOne" : "extraction.missingMany", { fields });
  return lines.map((line) => (line === "missing" ? { text: grouped, fallback: false } : line));
}

/**
 * Extraction warnings in plain words (phase 11 fix): one visible sentence with the number of points
 * to check, the detailed list folded below it. Neutral review colours, never red: a warning is not
 * an error, and an unfound field is not a lack of competence.
 */
export function ExtractionWarningSummary({ warnings, audience, empty }: { warnings: ExtractionWarning[]; audience: WarningAudience; empty?: string }) {
  const { t, i18n } = useTranslation();
  const lines = warningLines(warnings, audience, t, (key) => i18n.exists(key), i18n.language);
  if (!lines.length) return empty ? <p>{empty}</p> : null;
  return (
    <div className="warning-summary">
      <p className="warning-summary-lead">{t(audience === "candidate" ? "extraction.summary" : "extraction.summaryRecruiter", { count: lines.length })}</p>
      <details className="warning-summary-details">
        <summary>{t("extraction.details")}</summary>
        <ul>
          {lines.map((line, index) => (line.fallback ? <li key={index} lang="en" dir="ltr">{line.text}</li> : <li key={index}>{line.text}</li>))}
        </ul>
      </details>
    </div>
  );
}
