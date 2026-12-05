"""Common real-world CV formats, on a fictional CV generated at test time (tests/real_format_cv.py)."""

import json

import pymupdf
import pytest
from real_format_cv import EMAIL, GITHUB, HANDLE, LINKEDIN, NAME, PHONE, real_format_cv

from app.services.coverage import qualification_projection
from app.services.extraction import DeterministicCandidateExtractor, extract_skills
from app.services.job_vocabulary import skills_in
from app.services.multilingual import date_value
from app.services.pdf import PDFText, extract_pdf

EXPECTED_WARNINGS = [
    "Deterministic extraction is partial; unrecognized layouts and unlabeled fields may be omitted. Review all extracted information.",
    "Candidate name inferred only from the CV header; confirm during review.",
    "Education entry interpreted from source order; review field associations.",
    "Experience entry interpreted from source order; review field associations.",
    "Projects entry interpreted from source order; review field associations.",
    "certifications could not be reliably identified.",
    "Skills are dictionary-matched mentions in the skills section; proficiency and unsupported technologies are not inferred.",
]
SKILLS = {
    "Python", "PyTorch", "LangChain", "LlamaIndex", "Hugging Face Transformers", "Power BI", "DAX", "Power Query", "Talend", "PySpark", "Matplotlib",
    "Spring Boot", "Vue.js", "Symfony", "HTML", "CSS", "REST APIs", "PostgreSQL", "Neo4j", "MongoDB", "Git", "GitHub", "MLflow", "Odoo", "Salesforce",
}


def extract(pdf: bytes):
    return DeterministicCandidateExtractor().extract(extract_pdf(pdf))


@pytest.fixture(scope="module")
def result():
    return extract(real_format_cv())


def test_the_fictional_cv_is_read_completely_with_only_expected_warnings(result):
    candidate = result.candidate
    assert (candidate.full_name, candidate.email, candidate.phone) == (NAME, EMAIL, PHONE)
    assert (str(candidate.linkedin_url), str(candidate.github_url)) == (LINKEDIN, GITHUB)
    assert result.parsing_metadata.warnings == EXPECTED_WARNINGS


# --- Profile links: the URI of a PDF link annotation, in the contact area only -----------------

def test_profile_urls_are_read_from_link_annotations_with_their_origin(result):
    evidence = {item.field: item for item in result.parsing_metadata.evidence if item.method == "link"}
    assert set(evidence) == {"linkedin_url", "github_url"}
    for field, uri in (("linkedin_url", LINKEDIN), ("github_url", GITHUB)):
        # The quote is the URI as written in the annotation; the visible text only shows a handle.
        assert (evidence[field].quote, evidence[field].page, evidence[field].uncertain) == (uri, 1, True)
        assert evidence[field].source_id.startswith("p1-link") and evidence[field].bbox is not None
    assert HANDLE in extract_pdf(real_format_cv()).text and LINKEDIN not in extract_pdf(real_format_cv()).text


def test_a_profile_link_outside_the_contact_area_is_never_used():
    alone = extract(real_format_cv(header_links=False, body_link=LINKEDIN))
    assert alone.candidate.linkedin_url is None
    assert "linkedin_url could not be reliably identified." in alone.parsing_metadata.warnings
    # A project link to another profile never competes with the contact one.
    both = extract(real_format_cv(body_link="https://www.linkedin.com/in/someone-else"))
    assert str(both.candidate.linkedin_url) == LINKEDIN
    assert not any("Multiple contact values" in warning for warning in both.parsing_metadata.warnings)


def two_profile_links() -> bytes:
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((40, 52), "Sam Exemple", fontname="hebo", fontsize=18)
        for index, handle in enumerate(("sam-exemple", "sam-exemple-2")):
            page.insert_text((40 + 150 * index, 75), handle, fontname="helv", fontsize=10)
            page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(40 + 150 * index, 65, 120 + 150 * index, 77), "uri": f"https://www.linkedin.com/in/{handle}"})
        page.insert_text((40, 110), "Languages", fontname="hebo", fontsize=12)
        page.insert_text((40, 125), "English: Fluent", fontname="helv", fontsize=10)
        return document.tobytes()


def test_two_different_profile_links_in_the_contact_area_are_not_guessed():
    parsed = extract(two_profile_links())
    assert parsed.candidate.linkedin_url is None
    assert "Multiple contact values for linkedin_url; review required." in parsed.parsing_metadata.warnings


def test_a_url_written_in_the_contact_text_still_wins():
    text = "Sam Exemple\nLinkedIn: https://www.linkedin.com/in/sam-text\nLanguages\nEnglish: Fluent"
    assert str(DeterministicCandidateExtractor().extract(PDFText(text, 1)).candidate.linkedin_url) == "https://www.linkedin.com/in/sam-text"


# --- Contact header: icon glyphs, international numbers, no date of birth --------------------

@pytest.mark.parametrize("icon", ["☎", "", ""])
def test_icon_glyphs_in_front_of_contact_values_are_ignored(icon):
    # ZapfDingbats glyphs come out as symbols; icon fonts as private-use code points. Glued or
    # spaced, an icon never hides the value next to it (a guard: this already held).
    text = f"Sam Exemple\n{icon} 06 12 34 56 78 {icon}sam.exemple@example.com\nLanguages\nEnglish: Fluent"
    candidate = DeterministicCandidateExtractor().extract(PDFText(text, 1)).candidate
    assert (candidate.full_name, candidate.phone, candidate.email) == ("Sam Exemple", "06 12 34 56 78", "sam.exemple@example.com")


@pytest.mark.parametrize("phone", ["+212 6 12 34 56 78", "+33 6 12 34 56 78", "+212 6-12-34-56-78", "06 12 34 56 78", "+212612345678", "+1 (555) 010-0199"])
def test_common_phone_formats_are_recognized(phone):
    candidate = DeterministicCandidateExtractor().extract(PDFText(f"Sam Exemple\n{phone}\nLanguages\nEnglish: Fluent", 1)).candidate
    assert candidate.phone == phone


def test_a_date_of_birth_in_the_header_is_never_extracted_or_used():
    with_birth = extract(real_format_cv(birth_date="01/01/2000"))
    without = extract(real_format_cv())
    assert with_birth.candidate == without.candidate
    texts = json.dumps([with_birth.candidate.model_dump(mode="json"), [item.quote for item in with_birth.parsing_metadata.evidence], with_birth.parsing_metadata.warnings], ensure_ascii=False)
    assert "01/01/2000" not in texts and "Née le" not in texts
    assert "2000" not in json.dumps(qualification_projection(with_birth.candidate).model_dump(mode="json"))


@pytest.mark.parametrize("line", ["Date de naissance : 14.05.2001", "Né le 14 05 2001", "Date of birth: 14/05/2001", "Born on 14-05-2001"])
def test_birth_date_lines_never_become_a_phone_or_any_field(line):
    parsed = DeterministicCandidateExtractor().extract(PDFText(f"Sam Exemple\n{line}\nsam.exemple@example.com\nLanguages\nEnglish: Fluent", 1))
    dumped = json.dumps(parsed.candidate.model_dump(mode="json"))
    assert parsed.candidate.phone is None and "2001" not in dumped


# --- Experience rows with French abbreviated months -------------------------------------------

def test_french_abbreviated_months_are_read_on_title_rows(result):
    experience = [(item.job_title, item.company, item.start_date, item.end_date) for item in result.candidate.experience]
    assert experience == [
        ("Data Scientist Stagiaire", "Exemple Analytics", "2026-02", "2026-08"),
        ("Analyste Data Stagiaire", "Démo Conseil", "2025-07", "2025-08"),
    ]
    education = result.candidate.education[0]
    assert (education.degree, education.institution, education.start_date, education.end_date) == ("Diplôme d'ingénieur en informatique", "École Exemple d'Ingénieurs", "2021-09", "2026-07")


@pytest.mark.parametrize(("value", "month"), [("Fév. 2026", "2026-02"), ("Févr. 2026", "2026-02"), ("Juil. 2025", "2025-07"), ("Août 2026", "2026-08"), ("Sept. 2021", "2021-09"), ("Déc. 2024", "2024-12"), ("Janv. 2023", "2023-01")])
def test_french_month_abbreviations(value, month):
    assert date_value(value) == month


# --- Languages on one line ---------------------------------------------------------------------

def test_every_language_of_a_single_line_is_read_with_its_level(result):
    assert [(item.name, item.proficiency) for item in result.candidate.languages] == [
        ("Arabe", "langue maternelle"), ("Français", "maîtrise professionnelle"), ("Anglais", "niveau professionnel"),
    ]


@pytest.mark.parametrize(("line", "expected"), [
    ("Arabe : natif ; Français : courant", [("Arabe", "natif"), ("Français", "courant")]),
    ("Arabe (langue maternelle) • Anglais (courant)", [("Arabe", "langue maternelle"), ("Anglais", "courant")]),
    ("Français, Anglais, Arabe", [("Français", None), ("Anglais", None), ("Arabe", None)]),
    # One language with a comma in its level stays one entry.
    ("Anglais : B2, TOEIC 850", [("Anglais", "B2, TOEIC 850")]),
    ("Anglais – C1 | Amazigh : notions", [("Anglais", "C1"), ("Amazigh", "notions")]),
])
def test_language_lines_with_separators_and_french_levels(line, expected):
    parsed = DeterministicCandidateExtractor().extract(PDFText(f"Sam Exemple\nLangues\n{line}", 1))
    assert [(item.name, item.proficiency) for item in parsed.candidate.languages] == expected
    assert "A language entry could not be reliably identified." not in parsed.parsing_metadata.warnings


# --- Skills: audited dictionary, column subtitles and isolated words ---------------------------

def test_skills_of_two_columns_with_subtitles_are_exactly_the_listed_technologies(result):
    assert {skill.name for skill in result.candidate.technical_skills} == SKILLS
    names = {skill.name.casefold() for skill in result.candidate.technical_skills}
    for subtitle in ("Intelligence Artificielle", "Data & Business Intelligence", "Développement & APIs", "Bases de données & Outils", "analyse et visualisation de données"):
        assert subtitle.casefold() not in names
    # Neither a skill nor a warning: the subtitles and the isolated phrase are simply not technologies.
    assert not any("skills text" in warning or "language entry" in warning for warning in result.parsing_metadata.warnings)


@pytest.mark.parametrize(("text", "present", "absent"), [
    ("Spring Boot, Vue.js, Symfony", {"Spring Boot", "Vue.js", "Symfony"}, set()),
    ("Tableau de bord RH : suivi des effectifs", set(), {"Tableau"}),
    ("Tableau des effectifs et tableau d'activité", set(), {"Tableau"}),
    ("Power BI, Tableau, DAX", {"Power BI", "Tableau", "DAX"}, set()),
    ("Rédaction d'une vue d'ensemble, en vue de la migration, point de vue client", set(), {"Vue.js"}),
    ("React, Vue, Angular", {"React", "Vue.js"}, set()),
])
def test_audited_aliases_keep_tool_mentions_and_skip_everyday_french(text, present, absent):
    names = {skill.name for skill in extract_skills(text, include_github=True)}
    assert present <= names and not absent & names


def test_the_job_analyzer_skips_the_same_everyday_french():
    assert "Tableau" not in {skill.name for skill in skills_in("Construire un tableau de bord de suivi.")}
    assert "Tableau" in {skill.name for skill in skills_in("- Tableau", technical_context=True)}


# --- Candidate space: the same CV through the API, stored encrypted ----------------------------

def test_the_candidate_space_keeps_the_profile_links_and_their_origin(v2_client):
    from v2_helpers import sign_up, upload_cv

    sign_up(v2_client, "real-formats@example.com", "candidate")
    response = upload_cv(v2_client, real_format_cv())
    assert response.status_code == 201, response.text
    stored = v2_client.get(f"/api/v2/me/cv/versions/{response.json()['id']}").json()
    candidate = stored["parsed"]["candidate"]
    assert (candidate["phone"], candidate["linkedin_url"], candidate["github_url"]) == (PHONE, LINKEDIN, GITHUB)
    assert [item["name"] for item in candidate["languages"]] == ["Arabe", "Français", "Anglais"]
    links = [item for item in stored["parsed"]["parsing_metadata"]["evidence"] if item["method"] == "link"]
    assert {(item["field"], item["quote"]) for item in links} == {("linkedin_url", LINKEDIN), ("github_url", GITHUB)}
