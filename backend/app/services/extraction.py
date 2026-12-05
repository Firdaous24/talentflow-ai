"""Conservative, replaceable extraction rules for supported English CV layouts."""

import re
from typing import Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from app.models.candidate import (
    CandidateProfile,
    Certification,
    ContactInformation,
    CVParsingResponse,
    Education,
    FieldEvidence,
    Language,
    ParsingMetadata,
    Project,
    TechnicalSkill,
    WorkExperience,
)
from app.services.multilingual import date_value, evidence_for, header_name, natural_records, section_sources
from app.services.pdf import PDFLink, PDFText
from app.services.sections import normalized, section_heading


class CandidateExtractor(Protocol):
    def extract(self, document: PDFText) -> CVParsingResponse: ...


SECTION_ALIASES = {
    "education": "education", "academic background": "education",
    "professional experience": "experience", "work experience": "experience", "experience": "experience",
    "technical skills": "skills", "skills": "skills", "technologies": "skills",
    "projects": "projects", "personal projects": "projects",
    "certifications": "certifications", "certificates": "certifications",
    "languages": "languages", "spoken languages": "languages",
    "summary": "other", "profile": "other", "interests": "other", "references": "other",
    "contact": "contact", "contact information": "contact", "personal information": "contact",
}
# Deliberately small and auditable. Matching a mention never establishes proficiency.
TECHNOLOGIES = {
    "programming_language": {"Python": ("python",), "JavaScript": ("javascript",), "TypeScript": ("typescript",), "Java": ("java",), "SQL": ("sql",), "C++": ("c++",), "C#": ("c#",), "Go": ("golang",)},
    "framework": {"FastAPI": ("fastapi",), "Django": ("django",), "Flask": ("flask",), "React": ("react", "react.js"), "Node.js": ("node.js", "nodejs")},
    "database": {"PostgreSQL": ("postgresql", "postgres"), "MySQL": ("mysql",), "MongoDB": ("mongodb",), "Redis": ("redis",), "SQLite": ("sqlite",)},
    "ai_ml": {"PyTorch": ("pytorch",), "TensorFlow": ("tensorflow",), "scikit-learn": ("scikit-learn", "sklearn"), "pandas": ("pandas",), "NumPy": ("numpy",), "LangGraph": ("langgraph",)},
    "cloud_devops": {"Docker": ("docker",), "Kubernetes": ("kubernetes", "k8s"), "AWS": ("aws", "amazon web services"), "Azure": ("azure",), "GitHub Actions": ("github actions",)},
    "tool": {"Git": ("git",), "Power BI": ("power bi",), "Tableau": ("tableau",), "Excel": ("excel",)},
}
M = TypeVar("M", bound=BaseModel)


# Audited exceptions. A few aliases are also everyday French words: the mention is not a
# technology when the neighbouring words show the everyday sense (« tableau de bord », « tableau
# des effectifs », « vue d'ensemble », « en vue de », « point de vue »). Tool lists (« Tableau,
# Power BI », « React, Vue ») keep matching, and a mention never establishes proficiency.
EVERYDAY_USE = {
    "tableau": (re.compile(r"\s+(?:(?:de|des|du)\b|d['’ ])", re.I), None),
    "vue": (re.compile(r"\s+(?:(?:de|des|du|sur|globale)\b|d['’ ])", re.I), re.compile(r"\b(?:une|la|de|point de)\s+$", re.I)),
}


def everyday_use(alias: str, text: str, start: int, end: int) -> bool:
    rules = EVERYDAY_USE.get(alias.casefold())
    if rules is None:
        return False
    after, before = rules
    return bool(after.match(text, end) or (before and before.search(text[max(0, start - 24):start])))


def mentions(alias: str, text: str) -> bool:
    return any(not everyday_use(alias, text, match.start(), match.end()) for match in re.finditer(r"(?<![\w+#])" + re.escape(alias) + r"(?![\w+#])", text, re.I))


def extract_skills(text: str, include_github: bool = False) -> list[TechnicalSkill]:
    text = '\n'.join(line for line in text.splitlines() if not re.search(r'\b(?:want to learn|would like to learn|souhaite(?:rais)? apprendre|not familiar with|no experience with|sans expérience|aucune expérience|future ambition)\b', line, re.I))
    text = re.sub(r'https?://\S+', '', text, flags=re.I)
    result = []
    for category, names in TECHNOLOGIES.items():
        for name, aliases in names.items():
            if name == 'GitHub' and not include_github:
                continue
            if any(mentions(alias, text) for alias in aliases):
                result.append(TechnicalSkill(name=name, category=category))
    return result


TECHNOLOGIES['framework'].update({'Vue.js': ('vue.js', 'vuejs', 'vue'), 'Symfony': ('symfony',)})
TECHNOLOGIES['database'].update({'Neo4j': ('neo4j',)})
TECHNOLOGIES['ai_ml'].update({'PySpark': ('pyspark',), 'LangChain': ('langchain',), 'LlamaIndex': ('llamaindex',), 'RAG': ('rag',), 'GraphRAG': ('graphrag',), 'LLMs': ('llms', 'llm'), 'Knowledge Graphs': ('knowledge graphs', 'graphes de connaissances'), 'Hugging Face Transformers': ('hugging face transformers', 'transformers'), 'MLflow': ('mlflow',)})
TECHNOLOGIES['tool'].update({'GitHub': ('github',), 'DAX': ('dax',), 'Power Query': ('power query',)})
TECHNOLOGIES['web_technology'] = {'HTML': ('html', 'html5'), 'CSS': ('css', 'css3')}
TECHNOLOGIES['framework'].update({'Odoo': ('odoo',), 'Spring Boot': ('spring boot', 'springboot', 'spring-boot')})
TECHNOLOGIES['tool'].update({'Talend': ('talend',), 'Salesforce': ('salesforce',), 'REST APIs': ('rest api', 'rest apis', 'restful api', 'restful apis')})
TECHNOLOGIES['ai_ml'].update({'Matplotlib': ('matplotlib',), 'Prompt Engineering': ('prompt engineering', 'ingenierie de prompt', 'ingénierie de prompt'), 'AI Agents': ('ai agents', 'agents ia'), 'Machine Learning': ('machine learning', 'apprentissage automatique')})


def detect_sections(text: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {"contact": []}
    current = "contact"
    for raw in text.replace("\f", "\n").splitlines():
        if raw.strip() == '[[REGION]]':
            current = 'contact'
            continue
        line = raw.strip()
        if not line:
            sections.setdefault(current, []).append("")
            continue
        heading, _, inline = line.partition(":")
        key, inline = section_heading(line, current)
        if heading.strip().casefold() == "technologies" and current in {"experience", "projects"} and inline.strip():
            key = None
        if key is not None:
            current = key
            sections.setdefault(current, [])
            if inline.strip():
                sections[current].append(inline.strip())
        else:
            sections.setdefault(current, []).append(line)
    return sections


def validated_fields(model: type[M], fields: dict, warnings: list[str], section: str) -> M | None:
    """Discard invalid fields individually, without leaking their values into warnings."""
    while True:
        try:
            return model.model_validate(fields)
        except ValidationError as error:
            if any(item["type"] == "missing" for item in error.errors()):
                warnings.append(f"An incomplete {section} entry was omitted.")
                return None
            for item in error.errors():
                key = item["loc"][0]
                fields.pop(key, None)
                warnings.append(f"Invalid {section}.{key} was omitted.")


def labeled_records(lines: list[str], model: type[M], labels: dict[str, str], anchors: set[str], warnings: list[str], section: str) -> list[M]:
    multilingual_labels = {
        'education': {'diplôme': 'degree', 'établissement': 'institution', 'spécialité': 'field_of_study', 'début': 'start_date', 'fin': 'end_date'},
        'experience': {'poste': 'job_title', 'entreprise': 'company', 'organisation': 'company', 'début': 'start_date', 'fin': 'end_date'},
        'projects': {'projet': 'name', 'nom': 'name'},
        'certifications': {'nom': 'name', 'organisme': 'issuer'},
    }
    labels = {normalized(key): value for key, value in {**labels, **multilingual_labels.get(section, {})}.items()}
    records: list[M] = []
    fields: dict = {}
    unsupported = False

    def flush() -> None:
        nonlocal fields
        if fields:
            record = validated_fields(model, fields, warnings, section)
            anchored = record is not None and (not anchors or any(getattr(record, key, None) for key in anchors))
            if anchored and any(value for value in record.model_dump().values()):
                records.append(record)
            fields = {}

    for line in lines:
        if not line:
            flush()
            continue
        label, separator, value = line.partition(":")
        key = labels.get(normalized(label)) if separator else None
        if key is None or not value.strip():
            unsupported = True
            continue
        if key in anchors and key in fields:
            flush()
        if key in fields:
            warnings.append(f"Ambiguous {section}.{key}; later value omitted.")
            continue
        if key == "technologies":
            fields[key] = [skill.name for skill in extract_skills(value)]
        else:
            fields[key] = (date_value(value.strip()) or value.strip()) if key in {'start_date', 'end_date', 'date'} else value.strip()
    flush()
    if unsupported:
        warnings.append(f"Some {section} text was not mapped by the supported labeled-field rules.")
    return records


LANGUAGE_NAMES = r"English|French|Arabic|Spanish|German|Portuguese|Italian|Mandarin|Arabe|Français|Francais|Anglais|Espagnol|Allemand|Italien|Amazigh|Tamazight|Berbère|Berbere"
# « Anglais : niveau professionnel », « Anglais – C1 » or « Anglais (courant) »: the level is kept as written, never scored.
LANGUAGE = re.compile(rf"({LANGUAGE_NAMES})(?:\s*[:–\-]\s*([^\n]{{1,100}})|\s*\(([^()\n]{{1,60}})\))?", re.I)


def language_entries(line: str) -> list[str]:
    """« Arabe : langue maternelle | Français : maîtrise professionnelle » holds two entries. A comma
    separates entries only between several language names (« Anglais : B2, TOEIC 850 » stays one)."""
    entries = []
    for part in (part.strip() for part in re.split(r"\s*[|;•]\s*", line)):
        if not part:
            continue
        if "," in part and len(re.findall(rf"\b(?:{LANGUAGE_NAMES})\b", part, re.I)) > 1:
            entries += [piece.strip() for piece in part.split(",") if piece.strip()]
        else:
            entries.append(part)
    return entries


# A date of birth is never a field of the profile: its header line is left out of the contact area.
BIRTH_DATE = re.compile(r"\b(?:n[ée]e?\s+le|date\s+de\s+naissance|date\s+of\s+birth|birth\s*date|born(?:\s+on)?|dob)\b", re.I)
# International numbers with a one-digit area code (« +212 6 12 34 56 78 »), then the earlier rules.
PHONE = re.compile(r'(?<![\w\d])\+\d{1,3}[ .-]?\d(?:[ .-]?\d{2}){4}(?!\d)|(?<![\w\d])(?:\+\d{1,3}[ .-]?)?(?:\(?\d{2,4}\)?[ .-]){2,5}\d{2,4}(?!\d)|(?<!\d)(?:\+212|0)[567]\d{8}(?!\d)')
PROFILE_LINKS = {
    "linkedin_url": re.compile(r"https?://(?:www\.)?linkedin\.com/in/[A-Za-z0-9_%-]+/?", re.I),
    "github_url": re.compile(r"https?://(?:www\.)?github\.com/[A-Za-z0-9-]+/?", re.I),
}


def contact_links(document: PDFText) -> dict[str, list[tuple[str, PDFLink]]]:
    """Profile URLs of the PDF link annotations that sit on a line of the contact area (header or
    contact section), never a link of a project or an experience. The URL is read, never fetched."""
    contact = [line for line in section_sources(document).get("contact", []) if line.spans]
    found: dict[str, list[tuple[str, PDFLink]]] = {}
    for link in document.links:
        x0, y0, x1, y1 = link.bbox
        if not any(line.page == link.page and line.bbox[0] < x1 and x0 < line.bbox[2] and line.bbox[1] < y1 and y0 < line.bbox[3] for line in contact):
            continue
        uri = link.uri.split("#")[0].split("?")[0]
        for key, pattern in PROFILE_LINKS.items():
            if pattern.fullmatch(uri):
                found.setdefault(key, []).append((uri.rstrip("/"), link))
    return found


class DeterministicCandidateExtractor:
    def extract(self, document: PDFText) -> CVParsingResponse:
        warnings = list(document.warnings)
        warnings.append("Deterministic extraction is partial; unrecognized layouts and unlabeled fields may be omitted. Review all extracted information.")
        sections = detect_sections(document.text)
        sections["contact"] = [line for line in sections.get("contact", []) if not BIRTH_DATE.search(line)]
        contact_text = "\n".join(sections["contact"])
        fields: dict = {}
        labels = {"name": "full_name", "full name": "full_name", "nom": "full_name", "nom complet": "full_name", "email": "email", "courriel": "email", "phone": "phone", "telephone": "phone", "téléphone": "phone", "tel": "phone", "linkedin": "linkedin_url", "github": "github_url"}
        for line in sections.get("contact", []):
            label, separator, value = line.partition(":")
            key = labels.get(label.casefold().strip()) if separator else None
            if key and value.strip():
                if key in fields and fields[key] != value.strip():
                    warnings.append(f"Multiple contact values for {key}; first value retained.")
                else:
                    fields[key] = value.strip()
        # Unlabeled email and profile URLs are recognized only in the contact area.
        patterns = {
            "email": r"(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
            "linkedin_url": r"https?://(?:www\.)?linkedin\.com/in/[A-Za-z0-9_/%-]+",
            "github_url": r"https?://(?:www\.)?github\.com/[A-Za-z0-9_-]+(?![\w/-])",
        }
        for key, pattern in patterns.items():
            values = list(dict.fromkeys(re.findall(pattern, contact_text, re.I)))
            if key not in fields and len(values) == 1:
                fields[key] = values[0]
            elif len(values) > 1:
                warnings.append(f"Multiple contact values for {key}; review required.")
        # A profile shown as a bare handle keeps its URL in a link annotation of the contact area.
        linked: dict[str, PDFLink] = {}
        for key, found in contact_links(document).items():
            values = list(dict.fromkeys(uri for uri, _ in found))
            if key in fields:
                continue
            if len(values) == 1:
                fields[key], linked[key] = values[0], found[0][1]
            else:
                warnings.append(f"Multiple contact values for {key}; review required.")
        if 'full_name' not in fields:
            name = header_name(sections.get('contact', []), document)
            if name:
                fields['full_name'] = name
                warnings.append('Candidate name inferred only from the CV header; confirm during review.')
        if 'phone' not in fields:
            phones = list(dict.fromkeys(match.group().strip() for match in PHONE.finditer(contact_text)))
            phones = [v for v in phones if 9 <= len(re.sub(r'\D', '', v)) <= 15 and not re.fullmatch(r'\d{4}\s*[-–]\s*\d{4}', v)]
            if len(phones) == 1:
                fields['phone'] = phones[0]
            elif len(phones) > 1:
                warnings.append('Multiple phone numbers found; none selected automatically.')
        contact = validated_fields(ContactInformation, fields, warnings, "contact") or ContactInformation()
        candidate = CandidateProfile(**contact.model_dump())
        bindings = {}
        contracts = {
            'education': (Education, {'degree': 'degree', 'institution': 'institution', 'field of study': 'field_of_study', 'start date': 'start_date', 'end date': 'end_date'}, {'degree', 'institution'}),
            'experience': (WorkExperience, {'job title': 'job_title', 'company': 'company', 'location': 'location', 'start date': 'start_date', 'end date': 'end_date', 'description': 'description', 'technologies': 'technologies'}, {'job_title', 'company'}),
            'projects': (Project, {'project': 'name', 'name': 'name', 'description': 'description', 'technologies': 'technologies', 'github': 'github_url'}, {'name'}),
        }
        for section, (model, labels, anchors) in contracts.items():
            section_lines = sections.get(section, [])
            records = natural_records(section_lines, section, warnings, document, bindings)
            if not records:
                records = labeled_records(section_lines, model, labels, anchors, warnings, section)
            setattr(candidate, section, records)
        skill_text = "\n".join(sections.get("skills", []))
        candidate.technical_skills = extract_skills(skill_text, include_github=True)
        for entry in (entry for line in sections.get("languages", []) if line for entry in language_entries(line)):
            match = LANGUAGE.fullmatch(entry)
            if match:
                candidate.languages.append(Language(name=match[1].title(), proficiency=match[2] or match[3]))
            else:
                warnings.append("A language entry could not be reliably identified.")
        candidate.certifications = labeled_records(sections.get("certifications", []), Certification, {"certification": "name", "name": "name", "issuer": "issuer", "date": "date"}, {"name"}, warnings, "certifications")
        for key in ("full_name", "email", "phone", "linkedin_url", "github_url", "education", "experience", "technical_skills", "projects", "languages", "certifications"):
            if not getattr(candidate, key):
                warnings.append(f"{key} could not be reliably identified.")
        if skill_text:
            warnings.append("Skills are dictionary-matched mentions in the skills section; proficiency and unsupported technologies are not inferred.")
        evidence = evidence_for(candidate, document, bindings)
        for key, link in linked.items():
            if getattr(candidate, key) is not None:
                evidence.append(FieldEvidence(field=key, quote=link.uri, source_id=link.id, page=link.page, bbox=link.bbox, method="link", uncertain=True))
        return CVParsingResponse(candidate=candidate, parsing_metadata=ParsingMetadata(page_count=document.page_count, warnings=list(dict.fromkeys(warnings)), evidence=evidence))
