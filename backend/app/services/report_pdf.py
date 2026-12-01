"""Evidence report as PDF (phase 9), rendered with PyMuPDF's HTML layout engine.

PyMuPDF is already the CV parser, so the report needs no new dependency nor any
system library (the design's WeasyPrint would require Pango/GTK). Every text that
comes from a document is HTML-escaped and laid out with `white-space: pre-wrap`,
so quotes are reproduced exactly, with their code-point offsets. The report is
anonymous unless the identity was revealed before it was requested. It carries the
ordering notice, no score, and nothing that reads as a recommendation.
"""

import html
import io
from dataclasses import dataclass
from datetime import datetime

import pymupdf

from app.models.job import RequirementComparison

LABELS = {
    "fr": {
        "title": "Rapport de preuves",
        "candidate": "Candidat·e A-{alias}",
        "identity": "Identité révélée avant la demande : {name}",
        "anonymous": "Rapport anonyme : nom, contact, ville, photo et dates ne figurent pas dans ce document.",
        "notice": "Classement par couverture documentaire. Il n'évalue pas la compétence réelle. La décision appartient au recruteur.",
        "no_action": "Aucune action automatique : ni rejet, ni acceptation, ni e-mail au candidat.",
        "counts": "{rd}/{rt} requis · {pd}/{pt} souhaités · {nr} à interpréter",
        "review": "Statut de revue",
        "criteria_confirmed": "Critères de l'offre confirmés le {date}",
        "profile_confirmed": "Profil du CV confirmé le {date}",
        "computed": "Comparaison calculée le {date}",
        "acknowledged": "Revue guidée des preuves (LangGraph) : accusée le {date}",
        "not_acknowledged": "Revue guidée des preuves (LangGraph) : non effectuée pour cette version",
        "method": "Méthode : {method}",
        "generated": "Généré le {date}",
        "criteria": "Critères et preuves",
        "required": "Requis", "preferred": "Souhaité", "unspecified": "Non précisé",
        "technical_environment": "Environnement technique",
        "documented": "Documenté", "not_documented": "Non documenté", "needs_review": "À interpréter",
        "in_job": "Dans l'offre · car. {start}–{end}",
        "in_cv": "Dans le CV · {field}",
        "in_cv_excerpt": "Dans le CV · {field} · car. {start}–{end}",
        "no_cv": "Aucun extrait du CV ne documente ce critère.",
        "limits": "« Non documenté » ne signifie pas « incompétent ». Les extraits du CV sont des déclarations non vérifiées ; les offsets sont en points de code Unicode.",
        "page": "TalentFlow AI · rapport de preuves · page {page}/{pages}",
    },
    "en": {
        "title": "Evidence report",
        "candidate": "Candidate A-{alias}",
        "identity": "Identity revealed before the request: {name}",
        "anonymous": "Anonymous report: name, contact details, city, photo and dates are not in this document.",
        "notice": "Ordering by documentary coverage. It does not assess actual competence. The decision belongs to the recruiter.",
        "no_action": "No automatic action: no rejection, no acceptance, no e-mail to the candidate.",
        "counts": "{rd}/{rt} required · {pd}/{pt} preferred · {nr} to interpret",
        "review": "Review status",
        "criteria_confirmed": "Job post criteria confirmed on {date}",
        "profile_confirmed": "CV profile confirmed on {date}",
        "computed": "Comparison computed on {date}",
        "acknowledged": "Guided evidence review (LangGraph): acknowledged on {date}",
        "not_acknowledged": "Guided evidence review (LangGraph): not done for this version",
        "method": "Method: {method}",
        "generated": "Generated on {date}",
        "criteria": "Criteria and evidence",
        "required": "Required", "preferred": "Preferred", "unspecified": "Unspecified",
        "technical_environment": "Technical environment",
        "documented": "Documented", "not_documented": "Not documented", "needs_review": "To interpret",
        "in_job": "In the job post · chars {start}–{end}",
        "in_cv": "In the CV · {field}",
        "in_cv_excerpt": "In the CV · {field} · chars {start}–{end}",
        "no_cv": "No CV excerpt documents this criterion.",
        "limits": "“Not documented” does not mean “not competent”. CV excerpts are unverified statements; offsets are Unicode code points.",
        "page": "TalentFlow AI · evidence report · page {page}/{pages}",
    },
}

CSS = """
body { font-family: sans-serif; font-size: 9.5pt; color: #1f2328; line-height: 1.35; }
h1 { font-size: 17pt; margin: 0 0 2pt 0; }
h2 { font-size: 12pt; margin: 14pt 0 4pt 0; border-bottom: 0.6pt solid #8c959f; padding-bottom: 2pt; }
h3 { font-size: 10.5pt; margin: 10pt 0 2pt 0; }
p { margin: 2pt 0; }
.muted { color: #57606a; }
.notice { border: 0.8pt solid #57606a; padding: 5pt 7pt; margin: 8pt 0; background-color: #f6f8fa; }
.counts { font-size: 11.5pt; font-weight: bold; margin: 6pt 0; }
.tags { font-size: 8.5pt; color: #57606a; margin: 0 0 3pt 0; }
.status { font-weight: bold; color: #1f2328; }
.status-not_documented { color: #57606a; }
.label { font-size: 8.5pt; color: #57606a; margin: 4pt 0 1pt 0; }
.quote { white-space: pre-wrap; border-left: 2pt solid #8c959f; padding: 2pt 0 2pt 6pt; margin: 0 0 3pt 0; font-family: monospace; font-size: 8.5pt; }
.absent { border-left: 2pt dashed #8c959f; padding: 2pt 0 2pt 6pt; color: #57606a; }
ul { margin: 2pt 0 2pt 12pt; padding: 0; }
"""


@dataclass(frozen=True)
class ReportInput:
    locale: str
    job_title: str | None
    organization: str
    alias: int
    identity_name: str | None
    counts: tuple[int, int, int, int, int]  # required documented/total, preferred documented/total, to interpret
    comparisons: list[RequirementComparison]
    criteria_confirmed_at: datetime
    profile_confirmed_at: datetime
    computed_at: datetime
    review_acknowledged_at: datetime | None
    generated_at: datetime
    method: str


def _date(value: datetime, locale: str) -> str:
    return value.strftime("%d/%m/%Y %H:%M UTC" if locale == "fr" else "%Y-%m-%d %H:%M UTC")


def _escape(value: str) -> str:
    return html.escape(value, quote=True)


def report_html(data: ReportInput) -> str:
    label = LABELS[data.locale]
    rd, rt, pd, pt, nr = data.counts
    title = label["title"] + " · " + label["candidate"].format(alias=data.alias)
    parts = [
        f"<h1>{_escape(title)}</h1>",
        f"<p class='muted'>{_escape(' · '.join(item for item in (data.job_title or '', data.organization) if item))}</p>",
        f"<p>{_escape(label['identity'].format(name=data.identity_name) if data.identity_name else label['anonymous'])}</p>",
        f"<div class='notice'><p><b>{_escape(label['notice'])}</b></p><p>{_escape(label['no_action'])}</p></div>",
        f"<p class='counts'>{_escape(label['counts'].format(rd=rd, rt=rt, pd=pd, pt=pt, nr=nr))}</p>",
        f"<h2>{_escape(label['review'])}</h2><ul>",
    ]
    review = [
        label["criteria_confirmed"].format(date=_date(data.criteria_confirmed_at, data.locale)),
        label["profile_confirmed"].format(date=_date(data.profile_confirmed_at, data.locale)),
        label["computed"].format(date=_date(data.computed_at, data.locale)),
        label["acknowledged"].format(date=_date(data.review_acknowledged_at, data.locale)) if data.review_acknowledged_at else label["not_acknowledged"],
        label["method"].format(method=data.method),
        label["generated"].format(date=_date(data.generated_at, data.locale)),
    ]
    parts += [f"<li>{_escape(line)}</li>" for line in review]
    parts += ["</ul>", f"<h2>{_escape(label['criteria'])}</h2>"]
    for item in data.comparisons:
        tags = [label[item.classification]]
        if item.origin == "technical_environment":
            tags.append(label["technical_environment"])
        parts.append(f"<h3>{_escape(item.requirement_text)}</h3>")
        parts.append(f"<p class='tags'>{_escape(' · '.join(tags))} · <span class='status status-{item.status}'>{_escape(label[item.status])}</span></p>")
        for evidence in item.job_evidence:
            parts.append(f"<p class='label'>{_escape(label['in_job'].format(start=evidence.start, end=evidence.end))}</p>")
            parts.append(f"<p class='quote'>{_escape(evidence.quote)}</p>")
        if not item.candidate_evidence:
            parts.append(f"<p class='absent'>{_escape(label['no_cv'])}</p>")
        for evidence in item.candidate_evidence:
            if evidence.excerpt is not None:
                heading = label["in_cv_excerpt"].format(field=evidence.field, start=evidence.excerpt.start, end=evidence.excerpt.end)
                quote = evidence.excerpt.quote
            else:
                heading, quote = label["in_cv"].format(field=evidence.field), evidence.quote
            parts.append(f"<p class='label'>{_escape(heading)}</p>")
            parts.append(f"<p class='quote'>{_escape(quote)}</p>")
    parts.append(f"<p class='muted' style='margin-top: 12pt'>{_escape(label['limits'])}</p>")
    return "\n".join(parts)


def render_report(data: ReportInput) -> tuple[bytes, int]:
    """The report as PDF bytes (fonts subset, compressed) and its page count."""
    story = pymupdf.Story(html=report_html(data), user_css=CSS)
    buffer = io.BytesIO()
    writer = pymupdf.DocumentWriter(buffer)
    mediabox = pymupdf.paper_rect("a4")
    frame = mediabox + (48, 48, -48, -56)
    more = True
    while more:
        device = writer.begin_page(mediabox)
        more, _ = story.place(frame)
        story.draw(device)
        writer.end_page()
    writer.close()
    document = pymupdf.open("pdf", buffer.getvalue())
    pages = document.page_count
    label = LABELS[data.locale]
    for number, page in enumerate(document, start=1):
        footer = label["page"].format(page=number, pages=pages)
        page.insert_text((48, mediabox.height - 30), footer, fontsize=7.5, fontname="helv", color=(0.34, 0.38, 0.42))
    document.subset_fonts()
    # Metadata never holds the identity: only the anonymous alias.
    document.set_metadata({
        "title": label["title"] + " · " + label["candidate"].format(alias=data.alias), "subject": data.method,
        "creator": "TalentFlow AI", "producer": "TalentFlow AI", "author": "", "keywords": "",
    })
    output = document.tobytes(garbage=3, deflate=True)
    document.close()
    return output, pages
