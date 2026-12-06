"""Stable codes of the CV extraction warnings (candidate and recruiter spaces)."""

import ast
import json
from pathlib import Path

import pytest

from app.services.extraction import DeterministicCandidateExtractor
from app.services.pdf import PDFText
from app.services.warning_codes import CODES, TEMPLATES, UNRECOGNIZED, describe

APP = Path(__file__).resolve().parents[1] / "app"
FIXTURES = Path(__file__).parent / "fixtures"
# Every file of the CV pipeline that writes a warning sentence.
PIPELINE = ("services/extraction.py", "services/records.py", "services/layout.py", "services/pdf.py", "services/llm.py")
SECTIONS = {"contact", "education", "experience", "projects", "certifications", "languages"}
FIELDS = {
    "full_name", "email", "phone", "linkedin_url", "github_url", "education", "experience", "technical_skills", "projects", "languages", "certifications",
    "degree", "institution", "field_of_study", "start_date", "end_date", "job_title", "company", "location", "description", "technologies", "name", "issuer", "date",
}


@pytest.mark.parametrize(("message", "code", "params"), [
    ("linkedin_url could not be reliably identified.", "field_not_identified", {"field": "linkedin_url"}),
    ("certifications could not be reliably identified.", "field_not_identified", {"field": "certifications"}),
    ("Deterministic extraction is partial; unrecognized layouts and unlabeled fields may be omitted. Review all extracted information.", "extraction_partial", {}),
    ("A language entry could not be reliably identified.", "language_not_identified", {}),
    ("Multiple contact values for email; first value retained.", "multiple_contact_values_first_kept", {"field": "email"}),
    ("Multiple contact values for github_url; review required.", "multiple_contact_values", {"field": "github_url"}),
    ("Invalid education.end_date was omitted.", "invalid_value_omitted", {"section": "education", "field": "end_date"}),
    ("Ambiguous experience.company; later value omitted.", "ambiguous_value", {"section": "experience", "field": "company"}),
    ("Ambiguous education institution; later value omitted.", "ambiguous_institution", {}),
    ("Experience entry interpreted from source order; review field associations.", "entry_from_source_order", {"section": "experience"}),
    ("certifications.description exceeded 2000 characters and was truncated; review the source.", "description_truncated", {"section": "certifications"}),
    ("Two-column reading order was inferred from geometry; review section and entry associations.", "two_column_order", {}),
    # The technical detail of a model failure is never returned as a parameter.
    ("Optional model extraction unavailable or rejected (timeout after 30 s); local deterministic results retained.", "model_unavailable", {}),
])
def test_known_sentences_get_a_stable_code_and_their_names_as_parameters(message, code, params):
    assert describe(message) == (code, params)


@pytest.mark.parametrize("message", ["", "Something the extraction never writes.", "Linkedin_url could not be reliably identified.", "Invalid education.end_date was omitted. Extra"])
def test_an_unknown_sentence_is_unrecognized_without_parameters(message):
    assert describe(message) == (UNRECOGNIZED, {})


def test_codes_are_unique_and_every_template_reads_back_its_own_sentence():
    assert len(CODES) == len(TEMPLATES)
    assert UNRECOGNIZED not in CODES
    samples = {"{field}": "linkedin_url", "{section}": "experience", "{Section}": "Experience", "{detail}": "a technical detail"}
    for template in TEMPLATES:
        sentence = template.text
        for placeholder, value in samples.items():
            sentence = sentence.replace(placeholder, value)
        expected = {key: value for key, value in (("field", "linkedin_url"), ("section", "experience")) if "{" + key in template.text or "{" + key.capitalize() in template.text}
        assert describe(sentence) == (template.code, expected), template.code


def written_warnings(path: Path) -> list[str]:
    """Each warning sentence a pipeline file can write, with sample names in its placeholders."""
    samples = {"key": "linkedin_url", "section": "experience", "kind": "experience", "kind.capitalize()": "Experience", "error": "a technical detail"}

    def render(node: ast.expr) -> str | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.JoinedStr):
            parts = []
            for value in node.values:
                if isinstance(value, ast.Constant):
                    parts.append(value.value)
                else:
                    expression = ast.unparse(value.value)
                    assert expression in samples, f"{path.name}: new placeholder {expression!r}; add a sample and a template"
                    parts.append(samples[expression])
            return "".join(parts)
        return None

    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in {"append", "extend"} and ast.unparse(node.func.value).endswith("warnings"):
            arguments = node.args[0].elts if node.args and isinstance(node.args[0], (ast.List, ast.Tuple)) else node.args
            found += [text for text in map(render, arguments) if text is not None]
        elif isinstance(node, ast.Assign) and any(ast.unparse(target).endswith("warnings") for target in node.targets) and isinstance(node.value, (ast.List, ast.Tuple, ast.IfExp)):
            values = [node.value.body, node.value.orelse] if isinstance(node.value, ast.IfExp) else [node.value]
            for value in values:
                if isinstance(value, (ast.List, ast.Tuple)):
                    found += [text for text in map(render, value.elts) if text is not None]
    return found


def test_every_warning_the_cv_pipeline_writes_has_a_code():
    sentences = [(name, text) for name in PIPELINE for text in written_warnings(APP / name)]
    assert len(sentences) >= 25  # The scan really reads the pipeline.
    missing = [f"{name}: {text}" for name, text in sentences if describe(text)[0] == UNRECOGNIZED]
    assert missing == []


def fixture_texts() -> list[str]:
    texts = [item["text"] for item in json.loads((FIXTURES / "cvs.json").read_text(encoding="utf-8"))]

    def collect(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key in {"text", "cv", "cv_text"} and isinstance(value, str):
                    texts.append(value)
                else:
                    collect(value)
        elif isinstance(node, list):
            for value in node:
                collect(value)

    for name in ("multilingual.json", "accuracy_regression.json"):
        collect(json.loads((FIXTURES / name).read_text(encoding="utf-8")))
    return texts


def test_warnings_of_every_fictional_cv_have_codes_and_only_names_as_parameters():
    seen = set()
    for text in fixture_texts():
        for message in DeterministicCandidateExtractor().extract(PDFText(text, 1)).parsing_metadata.warnings:
            code, params = describe(message)
            assert code != UNRECOGNIZED, message
            assert set(params) <= {"field", "section"}
            assert params.get("field", "linkedin_url") in FIELDS and params.get("section", "education") in SECTIONS, params
            seen.add(code)
    assert {"extraction_partial", "field_not_identified"} <= seen


FRENCH = Path(__file__).resolve().parents[2] / "frontend" / "src" / "i18n" / "fr.ts"


def translated_keys() -> dict[str, set[str]]:
    """Leaf keys of fr.ts grouped by their dotted parent path (multi-line objects only)."""
    import re

    result: dict[str, set[str]] = {}
    path: list[str] = []
    for line in FRENCH.read_text(encoding="utf-8").splitlines():
        if opened := re.match(r"^\s*(\w+): \{$", line):
            path.append(opened[1])
        elif re.match(r"^\s*\{$", line):
            path.append("[]")  # An object inside an array.
        elif re.match(r"^\s*\},?$", line) and path:
            path.pop()
        elif leaf := re.match(r"^\s*(\w+): [\"{]", line):
            result.setdefault(".".join(path), set()).add(leaf[1])
    return result


@pytest.mark.skipif(not FRENCH.exists(), reason="the frontend is not part of this checkout (backend test image)")
def test_the_interface_translates_every_warning_code_and_every_client_error_code():
    import re

    keys = translated_keys()
    # Unfound fields are grouped in one translated line instead of one sentence per field.
    assert CODES - {"field_not_identified"} <= keys["extraction.codes"]
    raised = set()
    for path in (APP / "api" / "v2").glob("*.py"):
        raised |= {code for status, code in re.findall(r'api_error\(\s*(\d+),\s*"([a-z_]+)"', path.read_text(encoding="utf-8")) if int(status) < 500}
    raised |= set(re.findall(r'CVParsingError\([^)]*?"([a-z_]+)"', (APP / "services" / "pdf.py").read_text(encoding="utf-8")))
    translated = set().union(*(keys.get(space, set()) for space in ("common.errors.codes", "candidate.errors", "candidate.blocked", "applications.errors", "recruiter.errors")))
    # Codes the account pages answer with their own sentence (validation_error has a generic one);
    # invalid_webhook only ever answers Clerk's servers (ADR 0001), never a page.
    handled = {"too_many_attempts", "validation_error", "invalid_webhook"}
    assert raised - translated - handled == set()
