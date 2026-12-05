"""Stable codes for the CV extraction warnings shown in the candidate and recruiter spaces.

The extraction keeps writing its English sentences unchanged: the demo workbench shows them, the
recorded evaluations hold them, and every stored CV version keeps them (encrypted). Each sentence
comes from one template below. ``describe`` turns a sentence back into a stable code and its
parameters, so a translated interface can explain it in plain words, including for versions
stored before the codes existed. A sentence that matches no template gets the code
``unrecognized``: the interface then shows the English sentence itself, as a fallback.

Parameters only ever hold field or section names of the extraction (``linkedin_url``,
``experience``), never a value read from the CV.
"""

import re
from dataclasses import dataclass, field

UNRECOGNIZED = "unrecognized"


@dataclass(frozen=True)
class Template:
    """One warning sentence of the extraction. Placeholders: ``{field}`` and ``{section}`` (a
    lower-case name), ``{Section}`` (the same name, capitalized at the start of the sentence) and
    ``{detail}`` (free technical text, never returned as a parameter)."""

    code: str
    text: str
    pattern: re.Pattern[str] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        parts = re.split(r"(\{\w+\})", self.text)
        groups = {"{field}": r"(?P<field>[a-z_]+)", "{section}": r"(?P<section>[a-z_]+)", "{Section}": r"(?P<Section>[A-Z][a-z_]*)", "{detail}": r".+?"}
        regex = "".join(groups[part] if part in groups else re.escape(part) for part in parts)
        object.__setattr__(self, "pattern", re.compile(regex + r"\Z"))

    def params(self, match: re.Match[str]) -> dict[str, str]:
        found = match.groupdict()
        result = {key: value for key, value in found.items() if key in {"field", "section"}}
        if "Section" in found:
            result["section"] = found["Section"].lower()
        return result


# Grouped by origin. Kept in the order of the pipeline: PDF reading, layout, contact block,
# section records, profile completeness, optional model assistance.
TEMPLATES: tuple[Template, ...] = (
    # app/services/pdf.py and app/services/layout.py
    Template("pages_without_text", "Some pages contain no extractable text; OCR is not supported."),
    Template("rotated_text_omitted", "Rotated text was omitted; review the original document."),
    Template("two_column_order", "Two-column reading order was inferred from geometry; review section and entry associations."),
    # app/services/extraction.py
    Template("extraction_partial", "Deterministic extraction is partial; unrecognized layouts and unlabeled fields may be omitted. Review all extracted information."),
    Template("multiple_contact_values_first_kept", "Multiple contact values for {field}; first value retained."),
    Template("multiple_contact_values", "Multiple contact values for {field}; review required."),
    Template("name_from_header", "Candidate name inferred only from the CV header; confirm during review."),
    Template("multiple_phone_numbers", "Multiple phone numbers found; none selected automatically."),
    Template("incomplete_entry_omitted", "An incomplete {section} entry was omitted."),
    Template("invalid_value_omitted", "Invalid {section}.{field} was omitted."),
    Template("ambiguous_value", "Ambiguous {section}.{field}; later value omitted."),
    Template("section_text_unmapped", "Some {section} text was not mapped by the supported labeled-field rules."),
    Template("language_not_identified", "A language entry could not be reliably identified."),
    Template("field_not_identified", "{field} could not be reliably identified."),
    Template("skills_from_dictionary", "Skills are dictionary-matched mentions in the skills section; proficiency and unsupported technologies are not inferred."),
    # app/services/records.py
    Template("unrecognized_month", "Unrecognized {section} month expression omitted; review the source."),
    Template("unrecognized_date", "Unrecognized {section} date expression omitted; review the source."),
    Template("ambiguous_date_ranges", "Ambiguous {section} date ranges; automatic dates omitted."),
    Template("ambiguous_location", "Ambiguous experience location; review required."),
    Template("uncertain_employer_details", "Uncertain experience employer metadata omitted; review the source entry."),
    Template("ambiguous_institution", "Ambiguous education institution; later value omitted."),
    Template("description_truncated", "{section}.description exceeded 2000 characters and was truncated; review the source."),
    Template("entry_from_source_order", "{Section} entry interpreted from source order; review field associations."),
    # app/services/llm.py (demo only, with explicit consent per request)
    Template("model_assisted", "A model was called with explicit consent. Model values passed textual evidence checks; local findings were retained where the model omitted fields. Semantic interpretation still requires human review."),
    Template("model_unavailable", "Optional model extraction unavailable or rejected ({detail}); local deterministic results retained."),
)
CODES = frozenset(template.code for template in TEMPLATES)


def describe(message: str) -> tuple[str, dict[str, str]]:
    """The stable code and parameters of one warning sentence (``unrecognized`` and no parameter
    when no template matches)."""
    for template in TEMPLATES:
        match = template.pattern.match(message)
        if match:
            return template.code, template.params(match)
    return UNRECOGNIZED, {}
