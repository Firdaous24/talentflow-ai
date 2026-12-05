import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { AuthApiError } from "../auth/api";
import { i18n } from "../i18n";
import { ar } from "../i18n/ar";
import { en } from "../i18n/en";
import { fr } from "../i18n/fr";
import { cvFieldLabel } from "../public/candidate/Coverage";
import type { ExtractionWarning } from "../public/candidate/api";
import { useErrorText } from "../public/shared";
import { ExtractionWarningSummary, withCodes } from "../public/WarningSummary";

/** Extraction warnings in plain words (candidate CV review, recruiter review queue) and translated API errors. */
const PARTIAL = "Deterministic extraction is partial; unrecognized layouts and unlabeled fields may be omitted. Review all extracted information.";
const warning = (code: string, message: string, params: ExtractionWarning["params"] = {}): ExtractionWarning => ({ code, params, message });
const WARNINGS: ExtractionWarning[] = [
  warning("extraction_partial", PARTIAL),
  warning("entry_from_source_order", "Projects entry interpreted from source order; review field associations.", { section: "projects" }),
  warning("field_not_identified", "linkedin_url could not be reliably identified.", { field: "linkedin_url" }),
  warning("field_not_identified", "github_url could not be reliably identified.", { field: "github_url" }),
  warning("field_not_identified", "certifications could not be reliably identified.", { field: "certifications" }),
];
const ENGLISH = /could not be reliably identified|Deterministic extraction|interpreted from source order|review field associations/;

function listItems(container: HTMLElement) {
  return [...container.querySelectorAll(".warning-summary-details li")].map((item) => item.textContent);
}

afterEach(async () => {
  await i18n.changeLanguage("fr");
});

describe("extraction warnings", () => {
  it("says in French how many points to check and groups the fields that were not found", async () => {
    await i18n.changeLanguage("fr");
    const { container } = render(<ExtractionWarningSummary warnings={WARNINGS} audience="candidate" />);
    // Five warnings, three of them one grouped line: three points.
    expect(screen.getByText("Vérifiez ces 3 points avant de valider.")).toBeInTheDocument();
    expect(container.querySelector("details")).not.toHaveAttribute("open");
    expect(screen.getByText("Voir le détail")).toBeInTheDocument();
    expect(listItems(container)).toEqual([
      "La lecture automatique du CV est partielle : des informations peuvent manquer ou être mal placées. Relisez chaque rubrique.",
      "Une entrée de la rubrique « Projets » a été lue dans l'ordre du document : vérifiez que chaque information est au bon endroit.",
      "Nous n'avons pas trouvé votre lien LinkedIn, votre lien GitHub et vos certifications : ajoutez ces informations si besoin.",
    ]);
    expect(container.textContent).not.toMatch(ENGLISH);
    expect(container.querySelector("[lang=en]")).toBeNull();
  });

  it("uses the singular for one point and for one field", async () => {
    await i18n.changeLanguage("fr");
    const { container } = render(<ExtractionWarningSummary warnings={[WARNINGS[2]]} audience="candidate" />);
    expect(screen.getByText("Vérifiez ce point avant de valider.")).toBeInTheDocument();
    expect(listItems(container)).toEqual(["Nous n'avons pas trouvé votre lien LinkedIn : ajoutez cette information si besoin."]);
  });

  it("translates the same warnings into English and Arabic", async () => {
    await i18n.changeLanguage("en");
    const english = render(<ExtractionWarningSummary warnings={WARNINGS} audience="candidate" />);
    expect(screen.getByText("Check these 3 points before confirming.")).toBeInTheDocument();
    expect(listItems(english.container)).toContain("We could not find your LinkedIn link, your GitHub link, and your certifications: add this information if needed.");
    english.unmount();

    await i18n.changeLanguage("ar");
    const arabic = render(<ExtractionWarningSummary warnings={WARNINGS} audience="candidate" />);
    expect(screen.getByText("تحقّق من 3 نقاط قبل التأكيد.")).toBeInTheDocument();
    expect(screen.getByText("عرض التفاصيل")).toBeInTheDocument();
    expect(listItems(arabic.container)).toEqual([
      "القراءة الآلية للسيرة الذاتية جزئية: قد تنقص بعض المعلومات أو تكون في غير موضعها. راجِع كلّ قسم.",
      "قُرِئ إدخال في قسم « المشاريع » حسب ترتيب المستند: تحقّق من أنّ كلّ معلومة في مكانها الصحيح.",
      "لم نعثر في سيرتك الذاتية على رابط LinkedIn ورابط GitHub والشهادات المهنية: أضِف هذه المعلومات عند الحاجة.",
    ]);
    expect(arabic.container.textContent).not.toMatch(ENGLISH);
    // Western digits in the count, even in Arabic.
    expect(arabic.container.textContent).toContain("3");
  });

  it("counts the points with the six Arabic plural forms", async () => {
    await i18n.changeLanguage("ar");
    const lines = (count: number) => Array.from({ length: count }, (_, index) => warning(`newer_code_${index}`, `Sentence ${index}.`));
    for (const [count, candidate, recruiter] of [
      [1, "تحقّق من نقطة واحدة قبل التأكيد.", "تحقّق من نقطة واحدة قبل تأكيد الملف."],
      [2, "تحقّق من نقطتين قبل التأكيد.", "تحقّق من نقطتين قبل تأكيد الملف."],
      [3, "تحقّق من 3 نقاط قبل التأكيد.", "تحقّق من 3 نقاط قبل تأكيد الملف."],
      [11, "تحقّق من 11 نقطة قبل التأكيد.", "تحقّق من 11 نقطة قبل تأكيد الملف."],
      [100, "تحقّق من 100 نقطة قبل التأكيد.", "تحقّق من 100 نقطة قبل تأكيد الملف."],
    ] as const) {
      const own = render(<ExtractionWarningSummary warnings={lines(count)} audience="candidate" />);
      expect(own.container.querySelector(".warning-summary-lead")).toHaveTextContent(candidate);
      own.unmount();
      const imported = render(<ExtractionWarningSummary warnings={lines(count)} audience="recruiter" />);
      expect(imported.container.querySelector(".warning-summary-lead")).toHaveTextContent(recruiter);
      imported.unmount();
    }
  });

  it("speaks of the CV, not of « your » CV, to a recruiter", async () => {
    await i18n.changeLanguage("fr");
    const { container } = render(<ExtractionWarningSummary warnings={WARNINGS} audience="recruiter" />);
    expect(screen.getByText("Vérifiez ces 3 points avant de confirmer le profil.")).toBeInTheDocument();
    expect(listItems(container)).toContain("Le CV ne mentionne pas le lien LinkedIn, le lien GitHub et les certifications.");
    expect(container.textContent).not.toContain("votre");
  });

  it("shows the English sentence of the backend for an unknown code or an unknown name", async () => {
    await i18n.changeLanguage("fr");
    const unknown = [
      warning("a_code_from_a_newer_backend", "A sentence this interface cannot translate yet."),
      warning("ambiguous_value", "Ambiguous experience.salary; later value omitted.", { section: "experience", field: "salary" }),
      warning("field_not_identified", "hobbies could not be reliably identified.", { field: "hobbies" }),
    ];
    const { container } = render(<ExtractionWarningSummary warnings={unknown} audience="candidate" />);
    expect(screen.getByText("Vérifiez ces 3 points avant de valider.")).toBeInTheDocument();
    const fallbacks = [...container.querySelectorAll("li[lang=en]")];
    expect(fallbacks.map((item) => item.textContent)).toEqual(unknown.map((item) => item.message));
    expect(fallbacks.every((item) => item.getAttribute("dir") === "ltr")).toBe(true);
  });

  it("keeps the sentences of a version stored before the codes", async () => {
    await i18n.changeLanguage("fr");
    const legacy = withCodes(undefined, ["experience could not be reliably identified."]);
    expect(legacy).toEqual([{ code: "unrecognized", params: {}, message: "experience could not be reliably identified." }]);
    const { container } = render(<ExtractionWarningSummary warnings={legacy} audience="candidate" />);
    expect(container.querySelector("li[lang=en]")).toHaveTextContent("experience could not be reliably identified.");
    expect(withCodes(WARNINGS, [])).toBe(WARNINGS);
  });

  it("says when there is nothing to check", async () => {
    await i18n.changeLanguage("fr");
    render(<ExtractionWarningSummary warnings={[]} audience="candidate" empty="Aucun avertissement." />);
    expect(screen.getByText("Aucun avertissement.")).toBeInTheDocument();
  });

  it("translates every code in the three languages", () => {
    const codes = Object.keys(fr.extraction.codes);
    expect(codes.length).toBe(24);
    for (const dictionary of [en, ar]) expect(Object.keys(dictionary.extraction.codes).sort()).toEqual([...codes].sort());
    for (const dictionary of [fr, en, ar]) {
      for (const text of Object.values(dictionary.extraction.codes)) expect(text).not.toMatch(/\b(?:omitted|reliably|deterministic)\b/i);
    }
  });
});

function ErrorProbe({ error }: { error: unknown }) {
  const errorText = useErrorText();
  const { text, tone } = errorText(error);
  return <p data-tone={tone}>{text}</p>;
}

describe("API errors", () => {
  it("translates a code instead of showing the English message of the backend", async () => {
    await i18n.changeLanguage("fr");
    const { rerender } = render(<ErrorProbe error={new AuthApiError(403, "forbidden_role", "This account role cannot use this route.")} />);
    expect(screen.getByText("Cette action n'est pas disponible pour votre type de compte.")).toHaveAttribute("data-tone", "warning");
    rerender(<ErrorProbe error={new AuthApiError(422, "no_extractable_text", "The PDF has no extractable text.")} />);
    expect(screen.getByText("Le PDF ne contient pas de texte (PDF scanné ?). L'OCR n'est pas pris en charge.")).toBeInTheDocument();
    await i18n.changeLanguage("ar");
    rerender(<ErrorProbe error={new AuthApiError(404, "not_found", "Job post not found.")} />);
    expect(screen.getByText("هذا العنصر غير موجود أو لم يعُد متاحًا.")).toBeInTheDocument();
  });

  it("keeps the backend sentence for a code it does not know", async () => {
    await i18n.changeLanguage("fr");
    render(<ErrorProbe error={new AuthApiError(409, "a_code_from_a_newer_backend", "A newer reason.")} />);
    expect(screen.getByText("A newer reason.")).toBeInTheDocument();
  });
});

describe("CV field of a piece of evidence", () => {
  const exists = (key: string) => i18n.exists(key);
  it("names the section, the entry and the field instead of a technical path", async () => {
    await i18n.changeLanguage("fr");
    expect(cvFieldLabel("experience.0.description", i18n.t, exists)).toBe("Expérience n°1 · Description");
    expect(cvFieldLabel("projects.1.technologies.2", i18n.t, exists)).toBe("Projets n°2 · Technologies");
    await i18n.changeLanguage("en");
    expect(cvFieldLabel("technical_skills.2.name", i18n.t, exists)).toBe("Technical skills 3 · Title");
    await i18n.changeLanguage("ar");
    expect(cvFieldLabel("education.0.degree", i18n.t, exists)).toBe("التكوين رقم 1 · الشهادة");
  });

  it("keeps an unknown path as it is", async () => {
    await i18n.changeLanguage("fr");
    expect(cvFieldLabel("experience.0.salary", i18n.t, exists)).toBe("experience.0.salary");
    expect(cvFieldLabel("summary", i18n.t, exists)).toBe("summary");
  });
});
