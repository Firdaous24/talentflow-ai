"""Unit tests of the PDF evidence report (phase 9): verified text content, exact quotes
and offsets, anonymity, escaping, and no score or recommendation."""

import re
from datetime import UTC, datetime

import pymupdf
import pytest

from app.models.job import QualificationProfile, ReviewedRequirement
from app.services import coverage
from app.services.jobs import DeterministicJobAnalyzer, compare_job
from app.services.report_pdf import LABELS, ReportInput, render_report, report_html
from app.storage.matching import review_request

JOB = "Backend Developer\nRequired qualifications:\n- Python\n- Docker\n- Fluent English\nPreferred qualifications:\n- Kubernetes\n- FastAPI\nTechnical environment: PostgreSQL, Redis\n"
PROFILE = {
    "technical_skills": [{"name": "Python", "category": "programming_language"}, {"name": "FastAPI", "category": "framework"}],
    "projects": [{"name": "Plateforme « Atlas »", "description": "Conception d’une API Python déployée avec Docker — équipe produit, 3 ans", "technologies": ["Python", "Docker"]}],
    "languages": [{"name": "English", "proficiency": "Fluent"}],
}
WHEN = datetime(2026, 11, 30, 9, 15, tzinfo=UTC)


def comparison():
    analysis = DeterministicJobAnalyzer().analyze(JOB)
    requirements = [ReviewedRequirement(id=item.id, text=item.text, category=item.category, classification=item.classification) for item in analysis.requirements]
    return compare_job(review_request(analysis, requirements, QualificationProfile.model_validate(PROFILE)), DeterministicJobAnalyzer())


def report(locale="fr", identity=None, acknowledged=None, comparisons=None):
    result = comparison()
    counts = coverage.coverage_counts(result.comparisons)
    return ReportInput(
        locale=locale, job_title="Backend Developer", organization="Atlas Recrutement (fictif)", alias=7, identity_name=identity,
        counts=(counts.required_documented, counts.required_total, counts.preferred_documented, counts.preferred_total, counts.needs_review),
        comparisons=comparisons if comparisons is not None else result.comparisons, criteria_confirmed_at=WHEN, profile_confirmed_at=WHEN,
        computed_at=WHEN, review_acknowledged_at=acknowledged, generated_at=WHEN, method=result.method,
    )


def extracted(data: bytes) -> str:
    document = pymupdf.open("pdf", data)
    flags = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP
    return re.sub(r"\s+", " ", " ".join(page.get_text("text", flags=flags) for page in document))


def test_report_text_reproduces_every_quote_and_offset_exactly():
    data = report()
    pdf, pages = render_report(data)
    assert pdf.startswith(b"%PDF-") and pages == pymupdf.open("pdf", pdf).page_count >= 1
    text = extracted(pdf)
    assert "Rapport de preuves · Candidat·e A-7" in text
    assert "Backend Developer · Atlas Recrutement (fictif)" in text
    assert "2/3 requis · 1/2 souhaités · 1 à interpréter" in text
    assert "Classement par couverture documentaire. Il n'évalue pas la compétence réelle. La décision appartient au recruteur." in text
    for item in data.comparisons:
        assert item.requirement_text in text
        assert LABELS["fr"][item.status] in text
        for evidence in item.job_evidence:
            assert JOB[evidence.start:evidence.end] == evidence.quote
            assert f"Dans l'offre · car. {evidence.start}–{evidence.end} {evidence.quote}" in text
        for evidence in item.candidate_evidence:
            assert f"Dans le CV · {evidence.field}" in text
            assert re.sub(r"\s+", " ", evidence.quote) in text
    # Accents, typographic quotes and dashes survive as such.
    assert "Conception d’une API Python déployée avec Docker — équipe produit, 3 ans" in text
    assert "Aucun extrait du CV ne documente ce critère." in text  # Kubernetes: a neutral absence.
    assert "Revue guidée des preuves (LangGraph) : non effectuée pour cette version" in text
    assert "page 1/" in text


def test_report_is_anonymous_unless_the_identity_was_revealed_before():
    anonymous = extracted(render_report(report())[0])
    assert "Rapport anonyme : nom, contact, ville, photo et dates ne figurent pas dans ce document." in anonymous
    named_pdf, _ = render_report(report(identity="Fictional Person"))
    named = extracted(named_pdf)
    assert "Identité révélée avant la demande : Fictional Person" in named
    metadata = pymupdf.open("pdf", named_pdf).metadata
    assert metadata["title"] == "Rapport de preuves · Candidat·e A-7"  # Never the name in metadata.
    assert (metadata["author"], metadata["producer"], metadata["subject"]) == ("", "TalentFlow AI", "qualification-document-checklist-v1")


def test_report_has_no_score_rank_or_recommendation_in_either_language():
    for locale in ("fr", "en"):
        text = extracted(render_report(report(locale=locale, acknowledged=WHEN))[0]).lower()
        for word in ("score", "%", "rang", "rank ", "recommand", "recommend", "best", "meilleur"):
            assert word not in text, (locale, word)
    english = extracted(render_report(report(locale="en", acknowledged=WHEN))[0])
    assert "Evidence report · Candidate A-7" in english
    assert "2/3 required · 1/2 preferred · 1 to interpret" in english
    assert "Guided evidence review (LangGraph): acknowledged on 2026-11-30 09:15 UTC" in english
    assert "In the job post · chars 45–51 Python" in english


def test_document_text_is_escaped_never_interpreted():
    hostile = comparison().comparisons[0].model_copy(update={"requirement_text": "<b>Python</b> & <script>alert(1)</script>"})
    html = report_html(report(comparisons=[hostile]))
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "<b>Python</b> & <script>alert(1)</script>" in extracted(render_report(report(comparisons=[hostile]))[0])


@pytest.mark.parametrize("locale", ["fr", "en"])
def test_labels_are_complete_in_both_languages(locale):
    assert set(LABELS[locale]) == set(LABELS["fr"])
