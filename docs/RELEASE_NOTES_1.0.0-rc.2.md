# TalentFlow AI 1.0.0-rc.2 — release candidate

**Evidence over scores.** TalentFlow AI organises job applications by documentary coverage: which criteria of a job post a CV documents, with the exact excerpt as proof. It never computes a score or a percentage, and it never takes a decision.

> **Status: functionally complete, not production-ready.**
> - **Not legally validated.** The points a lawyer must settle (Moroccan law 09-08, CNDP declaration, terms, privacy policy, ranking notices) are listed in [LEGAL_REVIEW.md](LEGAL_REVIEW.md).
> - **No external penetration test** has been performed yet.
> - **Not publicly deployed.** Any online instance is a demonstration, with fictional data or invited users only.
> - Scope: Morocco only; not offered in the European Union.
>
> `1.0.0` will follow once the legal validation and a penetration test with no open critical or high finding are obtained.

This is a corrective release candidate. It brings two fixes found in manual testing on top of [1.0.0-rc.1](RELEASE_NOTES_1.0.0-rc.1.md). There is no new feature and no database migration, and the principles are unchanged: evidence, human review, anonymity by default, no automatic decision.

## What's fixed

### Extraction warnings in plain words

In the candidate's CV review and in the recruiter's review queue, the warnings of the CV extraction showed the English sentences of the backend. This happened in a French or Arabic interface, and the sentences were too technical.

- **Stable codes.** Each warning now carries a stable code with its parameters: field or section names only, never a CV value. The English sentence is kept as a fallback. Versions stored before this release get codes too.
- **Plain words.**
  - One visible sentence gives the number of points to check, and the detailed list is folded below it.
  - Fields that were not found are grouped in one line.
  - The candidate reads « votre … »; the recruiter reads a neutral wording.
  - French, English and Arabic are covered, Arabic with its six plural forms.
  - Review colours are kept, never red.
- **Other server texts.** These were shown as they came from the server and are now translated:
  - 14 API error codes;
  - the "no extractable text" upload error, which the interface expected under another code;
  - the "text limit" upload error;
  - the CV field named in a piece of evidence (« Expérience n°1 · Description » instead of `experience.0.description`).

### Common real-world CV formats

A manual test with a real CV showed formats the extraction missed. The CV was neither read nor copied. A fictional CV generated at test time now reproduces them.

- **Profile links.** LinkedIn and GitHub shown as a bare handle are read from the PDF link annotation.
  - Only a link sitting in the contact area is used, never one in a project or an experience.
  - The evidence keeps its origin: the URL as written, its page and its area.
  - A URL written in the text still wins, and two different links are never guessed between.
- **Phone numbers.** International numbers with a one-digit area code (`+212 6 12 34 56 78`) are recognised.
- **Languages on one line.**
  - « Arabe : langue maternelle | Français : maîtrise professionnelle | Anglais : niveau professionnel » now gives three languages with their levels.
  - Levels in parentheses are accepted, and levels are kept as written, never scored.
  - Amazigh is recognised.
- **Skills.**
  - Spring Boot is added.
  - « tableau de bord » no longer counts as the Tableau tool, and « vue d'ensemble », « en vue de » and « point de vue » no longer count as Vue.js, in CVs and in job posts. Tool lists keep matching.
  - A mention still never establishes proficiency.
- **Date of birth.** A date-of-birth line in the header is explicitly left out. It never becomes a field, a piece of evidence or part of a comparison.

## Validation

- **Backend: 1288 tests**, PostgreSQL and row-level security included, with a real encrypted backup restored into a new database. New tests cover:
  - the warning codes, and a scan of the extraction sources so that a new warning sentence without a code fails;
  - a cross-check that every warning code and client error code is translated;
  - 42 regression tests on the fictional CV, 19 of which fail on the previous code.
- **Accuracy evaluations.** The CV, job-analysis and comparison evaluations give identical results before and after these fixes.
- **Frontend: 152 tests** cover the three languages, both audiences, the Arabic plural forms and the fallbacks. ESLint and strict TypeScript also pass.
- **Browser: 17 real-API Chromium workflows.** The candidate (French), recruiter (French) and Arabic workflows now fail if an English extraction warning appears.
- **Test stability.** One second-factor test depended on the 30-second time step. It now computes its codes from the enrolment step; the server rule is unchanged.

## Known limitations

These are unchanged since 1.0.0-rc.1.

- **Legal:** not validated, and the 36 open points are listed. The terms of use and privacy policy are drafts, and the data controller's identity and contact channel are still to be defined.
- **Penetration test:** not performed. The scope is prepared in [compliance/PENTEST_SCOPE.md](compliance/PENTEST_SCOPE.md).
- **Recruiter second factor:** an account that loses both its device and its recovery codes needs an operator procedure, which is not yet defined. There is no reset by e-mail.
- **Inactive recruiter accounts:** the design sets no retention period for them, so none is applied.
- **PDF evidence reports:** available in French and English only.
- **Arabic:** the interface only. CVs and job posts are analysed in French and English.
- **Second-factor enrolment:** there is no QR code. The key is shown in groups of four characters, with an `otpauth://` link.
- **Production setup:** TLS, HSTS, off-site backup scheduling and volume encryption belong to the hosting setup and are not provided here.
- **CV extraction:** it stays deterministic and partial. Every extracted value must be reviewed by the candidate or the recruiter before use.

## Upgrading from 1.0.0-rc.1

- **No migration.** Rebuild the images.
- **API.** The changes are additive:
  - `warning_details` is added to the CV version detail and to the review queue;
  - evidence can use the method `link`.
  - Existing fields are unchanged, and the demo API (`/api/v1`) is unchanged.
- **Stored CVs.** Versions uploaded before this release keep their extracted values, and their warnings get codes when read. To read profile links from hyperlinks or a one-line language list, upload a new version.

Full history: [CHANGELOG.md](CHANGELOG.md) · Details: [extraction_warning_codes.md](extraction_warning_codes.md), [multilingual_cv_parsing.md](multilingual_cv_parsing.md#common-real-world-formats).
