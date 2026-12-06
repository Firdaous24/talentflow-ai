# TalentFlow AI

[![CI](https://github.com/Firdaous24/talentflow-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/Firdaous24/talentflow-ai/actions/workflows/ci.yml)

**Evidence over scores: applications organised by documentary coverage, anonymous by default, where every number links to its proof and the decision stays human.**

> [!IMPORTANT]
> **Status:** functionally complete (**1.0.0-rc.2**). Not legally validated, no external penetration test, not publicly deployed: any online instance is a demonstration.

## Why this project

Screening tools often reduce a person to an opaque match score. **TalentFlow AI organises applications by documentary coverage, never by an opaque score.** Every position is explained by counted criteria (“5/6 required · 2/3 preferred”) and every number opens on the exact excerpt of the CV and of the job post. The ordering is anonymous by default, does not measure real competence, and neither rejects nor accepts anyone: the decision always belongs to the recruiter. On the candidate side, the same transparency shows what a CV already documents, what is missing and what still needs interpretation, without ever inventing a skill.

Under the hood, it extracts what the documents actually say, links every statement to its exact source text, and marks each job requirement as *documented*, *not documented* or *needs human review*. There is no score, percentage or gauge, and nothing is decided automatically. A CV profile and the job requirements must both be reviewed and confirmed by a person before any comparison runs, the comparison only sees qualification fields (never identity, contact details, employers, locations or dates), and no external model is called without explicit configuration and per-upload consent. “Not documented” never means “not competent”.

The v1 platform is designed for users in **Morocco only** (law 09-08); any online instance is a demo with fictional data or invited users. The full design, privacy and ordering rules are in [docs/V1_DESIGN.md](docs/V1_DESIGN.md); the coverage-based ordering ships with the [recruiter space](#recruiter-space) since v0.10.0. The interface is available in French, English and Arabic (right to left) since 1.0.0-rc.1.

## Preview

All screenshots use fictional documents against the local stack. Light and dark themes are both supported.

| Dashboard with demo mode | Side-by-side evidence |
|---|---|
| ![Dashboard hero with the "Try with fictional data" demo, session state and the six-step path](docs/images/dashboard.png) | ![Job clause on the left and CV excerpt on the right, exact spans highlighted from code-point offsets with "chars" badges](docs/images/evidence-side-by-side.png) |
| **AI Agents — paused for human review** | **AI Agents — final report (dark theme)** |
| ![Seven-node LangGraph visualization paused at the human_review interrupt](docs/images/agents-human-review.png) | ![Completed seven-node LangGraph workflow after an explicit review acknowledgment, in the dark theme](docs/images/agents-final-report.png) |
| **Public home (French, demo warning)** | **Role choice at sign-up (dark theme)** |
| ![Public home in French with the permanent “Version de démonstration · Maroc” banner, the evidence-over-scores headline and links to the demo and sign-up](docs/images/public-home.png) | ![Sign-up role choice with two cards, “Je suis candidat·e” and “Je recrute”, each explaining what the space allows, in the dark theme](docs/images/role-choice.png) |
| **Candidate space — documentary coverage** | **Candidate space — CV versions (dark theme)** |
| ![Coverage report in French: the permanent “not an assessment of your ability” notice, the count “1/3 requis · 1/2 souhaités · 1 à interpréter”, and each criterion with the job clause and the CV excerpt side by side; “Docker” is shown as a neutral, dashed “Non documenté”](docs/images/candidate-coverage.png) | ![“Mon CV” in the dark theme: upload of a new version (only the encrypted text is kept) and the version history with the current, confirmed version](docs/images/candidate-cv.png) |
| **Recruiter space — anonymous coverage ordering** | **Recruiter space — identity revealed with a reason (dark theme)** |
| ![Anonymous ordering in French: aliases “Candidat·e A-3” to “A-6” with counts such as “2/3 requis · 1/2 souhaités · 1 à interpréter”, ties grouped under “Même couverture · ordre d'arrivée, non significatif”, and the permanent notice below the list: ordering by documentary coverage, not real competence, the decision belongs to the recruiter, no automatic action](docs/images/recruiter-ranking.png) | ![Evidence panel of one imported profile in the dark theme, then the “Identité” card shown only after a voluntary reveal: fictional name and example.com e-mail, and the line “Identité révélée le 27 nov. 2026 · motif : Entretien planifié”, above the invitation link button](docs/images/recruiter-reveal.png) |
| **Pipeline — Kanban with explicit, logged moves** | **Two-profile comparison, no winner (dark theme)** |
| ![Kanban in French with four columns, “À examiner”, “Présélection”, “Entretien” and “Décision”, under the notice that every move is an explicit, logged human action and that no column, “Décision” included, e-mails or acts on the candidate; each anonymous card shows its counts, a “Déplacer vers…” keyboard menu, “Historique” and “Voir les preuves”](docs/images/recruiter-pipeline.png) | ![Comparison of “Candidat·e A-1” and “Candidat·e A-2” in the dark theme, under the notice “Comparaison côte à côte, sans gagnant”: each job criterion with its clause and offsets, then each CV's status and excerpt side by side; “Docker” is a neutral, dashed “Non documenté” for A-2](docs/images/recruiter-compare.png) |
| **Recommendations — ordered by uncovered criteria** | **Discovery — opted-in profiles, anonymous (dark theme)** |
| ![Candidate recommendations in French under the notice that this is documentary coverage, not an assessment, with no score or percentage: “Platform Engineer” (1/1 requis · 0/1 souhaités · 0 à interpréter) comes first, then “Backend Developer” and “Backend Engineer” (2/3 requis · 1/2 souhaités · 1 à interpréter) framed together as a tie, each count a link to its evidence](docs/images/candidate-recommendations.png) | ![Recruiter discovery for a public job post in the dark theme: only candidates who turned on visibility, labelled “Profil D-1” to “D-3” with their counts, a tie framed together, the notice that withdrawing the consent removes them at once, and the permanent notice below the list](docs/images/recruiter-discovery.png) |
| **Arabic home — right to left** | **Anonymous ranking — in Arabic** |
| ![Public home in Arabic, right to left: the demo banner, the logo kept unmirrored on the right, the headline « قرارات توظيف تستند إلى الأدلة », the forward arrow of the sign-up button mirrored, and the example count « 5/6 مطلوبة · 2/3 مستحسنة · 1 للتأويل » in Western digits](docs/images/arabic-home.png) | ![Anonymous ranking in Arabic in the dark theme: aliases « المرشّح(ة) A-1 » to « A-4 » kept left to right inside the Arabic text, counts such as « 2/3 مطلوبة · 1/2 مستحسنة · 1 للتأويل », a tie framed together, and the permanent notice that the ordering does not assess competence and triggers no automatic action](docs/images/arabic-ranking.png) |

## Architecture

```mermaid
flowchart LR
    browser["Browser<br/>React 19 + TypeScript (Vite)"] -->|"same-origin /api"| nginx["Nginx<br/>127.0.0.1:5173"]
    nginx -->|proxy| api["FastAPI + Pydantic<br/>127.0.0.1:8000<br/>loopback Host/Origin boundary"]
    api --> parse["CV parsing<br/>PyMuPDF, layout-aware FR/EN"]
    api --> jobs["Job analysis<br/>deterministic FR/EN rules"]
    api --> compare["Evidence comparison<br/>qualification-only projection"]
    parse -.->|"optional, config + consent"| llm["OpenAI-compatible provider<br/>(off by default)"]
    subgraph wf["LangGraph StateGraph · in-memory checkpoints"]
        direction TB
        n1[intake_validation] --> n2[candidate_preparation] --> n3[job_preparation] --> n4[evidence_comparison] --> n5[evidence_verification] --> n6{{"human_review<br/>interrupt()"}} --> n7[final_report]
    end
    api --> wf
    n4 -.->|reuses| compare
    reviewer(["Human reviewer"]) -.->|"inspect, acknowledge, Command(resume)"| n6
```

Data flow: **PDF CV** → parsed profile with source evidence → human review and confirmation → **job description** → extracted requirements with exact offsets → human review → **evidence checklist**, either directly (`POST /api/v1/jobs/compare`) or through the LangGraph workflow, which pauses for an explicit review before its final report.

## Technical highlights

- **Source-grounded evidence.** Every job requirement and every CV excerpt carries its exact quote and `start`/`end` offsets in Unicode code points; the server re-checks them against a fresh analysis of the source before answering.
- **Qualification-only projection.** Comparisons accept education, experience descriptions, skills, projects, certifications and languages only; identity, contact, employer, location and date fields are rejected by the schema.
- **Real LangGraph interrupt/resume.** A seven-node `StateGraph` pauses at `interrupt()` and continues with `Command(resume=...)` after a human acknowledgment; evidence is verified again before the final report. No simulated progress.
- **No opaque scores, no automated decisions.** Three statuses only (`documented`, `not_documented`, `needs_review`), with explicit limitations attached to every result; no percentage, gauge or automatic rejection.
- **Accounts with roles.** Candidate and recruiter accounts under `/api/v2`. Identity (sign-up, sign-in, e-mail verification, sessions, second factor) is delegated to [Clerk](docs/adr/0001-clerk-identity.md); authorization stays here: roles, organisations, row-level security, versioned consents, anonymity, retention, complete deletion and a pseudonymised append-only audit log in PostgreSQL. The `/api/v1` demo stays public and account-free.
- **Candidate space with encrypted CVs (v0.9.0).** Versioned CVs stored as AES-256-GCM ciphertext only, one data key per version wrapped by a master key from the environment (crypto-shredding on deletion); review, history and diff; private job posts, documentary coverage after both reviews, honest gaps, full export and deletion.
- **Recruiter space with anonymous ordering (v0.10.0).** Job posts with reviewed criteria, attested bulk import processed by a PostgreSQL work queue, and an anonymous strict lexicographic ordering by documented criteria, where every count opens its evidence; identity is revealed only on purpose, with a logged reason. No score, no automatic action.
- **Pipeline, comparison and evidence reports (v0.11.0).** A Kanban per job post where every move is an explicit, logged human action with a full keyboard alternative, a side-by-side comparison of two profiles with no winner, PDF evidence reports with exact quotes and offsets rendered by the worker, and a LangGraph review persisted (encrypted) in PostgreSQL that survives a restart and resumes only after an explicit acknowledgment.
- **Discovery, recommendations and notifications (v0.12.0).** Candidates see every public job post with the documentary coverage of their confirmed CV, ordered by what each post leaves uncovered (so long posts are not favoured), every count opening its evidence; recruiters discover, for a public post, only candidates who turned on visibility, anonymously, and add one to the pipeline only on explicit request; in-app notifications exist only under an explicit, revocable consent, and nothing is e-mailed.
- **Arabic, security and compliance (1.0.0-rc.1).** A complete Modern Standard Arabic interface, right to left, with Western digits and user content kept in its own direction; a mandatory second factor for recruiters; automated retention; PostgreSQL row-level security; a strict Content-Security-Policy; dependency and secret scanning in CI; encrypted backups with a tested restore; and the drafts a lawyer needs, with nothing presented as legally validated.
- **Local-first and private by default.** Loopback-only ports, Host/Origin checks on every API route, bounded request bodies, CVs never stored in clear (the original PDF is off by default), no external calls without consent; e-mails are captured locally by Mailpit.
- **Side-by-side evidence view.** The job clause and the CV excerpt sit next to each other, with the exact span highlighted from the API offsets and a `chars a–b` badge; “not documented” is shown as a neutral absence, never as a failure.
- **Tested end to end.** 1288 backend tests (including reversible migrations, a generated authorization matrix with cross-organisation isolation and the second factor, row-level security tested as "a query without context sees nothing", retention with a simulated clock, a real encrypted backup restored into a new database, property tests of both orderings, a check that no CV content is stored in clear, PDF text read back against its sources and immediate consent withdrawal), 152 frontend tests, 17 real-browser Chromium workflows (including the whole platform in Arabic and axe-core accessibility checks on every screen), ruff and ESLint, strict TypeScript, and GitHub Actions CI with a PostgreSQL service, dependency audits and secret scanning on every push.

## Quick start

A `.env` file is **required**: it holds the database credentials, the secret used for audit pseudonyms, the master key that encrypts stored CVs, and the keys of a Clerk **development** instance. Never commit it.

```powershell
Copy-Item .env.example .env
# Generate the secret and set it as TALENTFLOW_SECRET_KEY in .env (at least 32 characters):
python -c "import secrets; print(secrets.token_urlsafe(48))"
# Generate the CV encryption master key and set it as TALENTFLOW_DATA_KEY in .env (32 bytes, base64url):
python -c "import secrets; print(secrets.token_urlsafe(32))"
# Replace POSTGRES_PASSWORD, and set CLERK_PUBLISHABLE_KEY and CLERK_SECRET_KEY from the Clerk dashboard (API keys).
docker compose up -d --build --wait
```

> [!WARNING]
> **Back up `TALENTFLOW_DATA_KEY` outside the repository** (for example in a password manager), separately from the database. **If it is lost, every stored CV becomes unreadable**: there is no recovery. If it leaks, treat it as compromised and rotate it.

The backend refuses a secret shorter than 32 characters or starting with `change-me`, and answers 503 `encryption_not_configured` on CV routes while `TALENTFLOW_DATA_KEY` is missing or a placeholder. Compose starts `db` (PostgreSQL), `migrate` (applies Alembic migrations, then exits), `backend`, `worker`, `mailpit` and `frontend`. Then open:

| URL | What |
|---|---|
| http://localhost:5173/welcome | Public home, sign-up and sign-in (open the interface at exactly this host: session tokens are accepted for `APP_BASE_URL` only) |
| http://localhost:5173 | Account-free demo workspace |
| http://localhost:8025 | Mailpit: our own e-mails (the inactivity notice) are captured here, never sent out; sign-up e-mails are Clerk's |
| http://127.0.0.1:8000/docs | API documentation |

On the Dashboard, **Try with fictional data** generates a fictional CV and a sample job post in the browser and walks you through the full flow in under a minute; the demo profile still requires your review and confirmation, and nothing is stored. See [Docker workflow](#docker-workflow-primary) for details and [Run tests on the host](#run-tests-on-the-host-optional) for local checks.

## Accounts and roles

Since v0.8.0 (phase 6 of the [v1 design](docs/V1_DESIGN.md)), people can open an account and choose its role. One e-mail address has one role. Since [ADR 0001](docs/adr/0001-clerk-identity.md), identity is Clerk's and authorization stays in the backend.

| Role | Space | Today |
|---|---|---|
| **Visitor** | Public home, demo, legal pages | Account-free demo at `/`, home at `/welcome`, permanent demo warning (Morocco only) |
| **Candidate** | Own data only | [Candidate space](#candidate-space): encrypted CV versions, review and diff, private job posts, coverage and gaps, [recommendations and notifications](#discovery-and-notifications), consents, export, account deletion |
| **Recruiter** | Data of their organisations only | [Recruiter space](#recruiter-space): organisation, job posts and criteria review, attested bulk import, anonymous coverage ordering with evidence, reasoned identity reveal, invitation links, [pipeline, comparison and reports](#pipeline-comparison-and-reports), [anonymous discovery](#discovery-and-notifications), account deletion |

The flow is: sign-up in Clerk's form embedded in our page (e-mail and password, or Google) → e-mail code → **onboarding** here: role, terms (a versioned consent), optional consents → own space → sign-out or account deletion (Clerk asks the person to confirm who they are when the last check is older than 10 minutes). Public pages, Clerk's forms and account spaces are in French by default, with English and Arabic (right to left) available; Clerk's own French and Arabic texts are completed by ours. The choice is stored only when you click a language. Recruiters enrol an authenticator app in the embedded security settings and confirm it before reaching any data.

Security in short: every `/api/v2` request carries a short-lived Clerk session token (`Authorization: Bearer`), checked locally: RS256 against the instance's JWKS (cached, refreshed on key rotation), issuer, authorized origin (`azp`), expiry and session; no cookie is a credential, so there is no CSRF token. Clerk never receives a CV, a job post, a role, a consent or a result. Authorization is deny-by-default: no token → 401, no onboarding → 403 `onboarding_required`, another role's route → 403 `forbidden_role`, another organisation's resource → 404. A test generated from the OpenAPI schema fails if a new `/api/v2` route has no access policy. Deleting an account erases everything here first, then deletes the Clerk user (an outbox retries if Clerk is unreachable); a user deleted in Clerk is erased here by the signed webhook or, locally, by the worker's daily reconciliation. Only a pseudonymised `account.deleted` audit entry remains; the audit log is append-only (PostgreSQL trigger) and kept 12 months.

> [!IMPORTANT]
> **Known limit.** Clerk's multi-factor authentication needs a paid plan on a production instance. The recruiter rule (`REQUIRE_RECRUITER_MFA`, on by default, on in development and tests) can be turned off there until one is subscribed; this is an open point of the [legal review](docs/LEGAL_REVIEW.md) (J-39). Identity data is hosted by Clerk in the United States (J-37), and the pages allow inline styles for Clerk's components (J-40): both are accepted risks for the demo.

Routes, error codes and the retention worker are documented in [docs/accounts_phase6.md](docs/accounts_phase6.md).

## Candidate space

Since v0.9.0 (phase 7), a signed-in candidate works in three tabs, **Aperçu**, **Mon CV** and **Mes offres**, following one ordered path: upload a CV → review and confirm it → paste a job post → review and confirm its criteria → read the documentary coverage and the gaps.

- **Encrypted storage.** Each upload adds a version and never overwrites an older one. Only ciphertext is stored: the extracted text, the parsing result and the reviewed profile, sealed with AES-256-GCM under a per-version data key that `TALENTFLOW_DATA_KEY` wraps. Deleting the key shreds the version everywhere, backups included. The original PDF is **not kept by default** (`CV_ORIGINAL_STORAGE=disabled`).
- **Review and history.** Only the current version is reviewed; any edit clears its confirmation. Older versions stay readable and locked, and two versions can be compared item by item.
- **Coverage.** Computed by the existing `compare_job` on the qualification-only projection, only after both reviews. It shows « x/y requis · a/b souhaités · n à interpréter », each number filtering the side-by-side evidence, under a permanent notice that it is not an assessment of ability.
- **Gaps.** Fixed sentences, such as « Si c'est vrai, ajoutez-le avec un exemple vérifiable », with a link to the matching CV section. Nothing is written in the candidate's place.
- **Your data.** A complete JSON export, recruiter visibility as a withdrawable opt-in, and account deletion that removes rows, keys and files.

Details, routes and the deviations from the design are in [docs/candidate_space_phase7.md](docs/candidate_space_phase7.md).

## Recruiter space

Since v0.10.0 (phase 8), a signed-in recruiter creates an organisation, then works per job post: paste the post → review and confirm its criteria → open it (and optionally make it public) → import CVs → confirm the imported profiles → read the anonymous ordering and its evidence.

**How the ordering works.** It answers one question only, *how many of this post's criteria does each CV document?*, and nothing else.

- **Strict lexicographic sort, no weights.** First the number of documented **required** criteria (more first); on a tie, the number of documented **preferred** criteria (more first); on a further tie, the number of criteria **needing interpretation** (fewer first). No coefficient, no sum, no score, no percentage, no gauge and no rank number: a candidate documenting one more required criterion always comes before, whatever the rest. The sort lives in one function (`app/services/ranking.py`), checked by property tests against an independently written reference.
- **Ties are grouped.** Profiles with the same three counts are shown together in a group labelled « Même couverture · ordre d'arrivée, non significatif »: inside a group, the order is only the order of arrival.
- **Every number opens its proof.** Each line reads « 5/6 requis · 2/3 souhaités · 1 à interpréter », and each count opens the matching criteria with the job clause and the CV excerpt side by side. Counts come from the existing `compare_job` on the qualification-only projection, after both the criteria and the profile have been reviewed.
- **Anonymous by default.** The ordering, the evidence and the review queue show qualifications only, under a stable alias per post (« Candidat·e A-17 »): no name, contact details, city, photo or dates.
- **Reveal on purpose, with a reason, logged.** Showing one profile's identity requires a reason from a closed list (interview scheduled, reference check, candidate's request, other) and a short note. The append-only audit log records who revealed which profile, when and why, but never the identity or the note.
- **No automatic action.** A permanent notice sits under the list, even when it is empty: the ordering reflects documentary coverage, not real competence, and the decision belongs to the recruiter. Nothing is ever triggered by a position: no threshold, rejection, acceptance or e-mail to candidates.

**Where the profiles come from.**

- **Attested bulk import.** Up to 200 PDFs per batch, after a mandatory attestation that the candidates were informed (timestamped and logged; without it the API answers 422 and creates nothing). Files are queued encrypted and parsed in the background by the worker (a PostgreSQL queue with `FOR UPDATE SKIP LOCKED`, retries and duplicate detection). Imported profiles are **deleted automatically after 90 days**, and only enter the ordering once the recruiter has confirmed them.
- **Invitation link.** For any imported profile, the recruiter can create a link and pass it on themselves (no e-mail is sent). The candidate can delete the profile at once without an account, or claim it into a candidate account to correct it.
- **Registered candidates** can apply to public posts. They are visible to a recruiter **only while their « visible par les recruteurs » consent is active**, even after applying; withdrawing it hides them immediately. The rule is a single SQL condition (`storage/matching.visible_profile()`).
- **Strict isolation.** Every resource of another organisation answers 404, checked route by route by the authorization matrix.

Details, routes, tests and the deviations from the design are in [docs/recruiter_space_phase8.md](docs/recruiter_space_phase8.md).

## Pipeline, comparison and reports

Since v0.11.0 (phase 9), each job post has three tabs: **Critères et classement**, **Pipeline** and **Comparer deux profils**. The evidence panel of every profile adds a PDF report and a guided review.

**Pipeline rules.**

- **Every move is an explicit human action, logged with its author and time.** A move names the stage the person saw and the target stage; if someone else moved the card in the meantime, nothing changes (409). Each move is stored in the card's history (author, time, both stage labels at that moment) and in the append-only audit log (pseudonymised actor, stage identifiers only). Entering the first stage is not a move.
- **No stage acts on the candidate.** No column, « Décision » included, sends an e-mail, changes a status or shows anything to the candidate: the decision is taken and communicated outside the tool. A notice says so above the board and inside the « Décision » column.
- **Drag and drop always has a keyboard alternative.** Every card has a « Déplacer vers… » menu (arrows, Home/End, Enter, Escape); focus follows the card into its new column and a live region announces the move.
- **Cards never follow the ordering.** Inside a column, cards are listed by time in the stage, marked as not meaningful. Cards stay anonymous, with their « x/y requis · a/b souhaités · n à interpréter » counts.
- **Configurable stages.** Four translated defaults (« À examiner », « Présélection », « Entretien », « Décision ») that each organisation can rename, reorder or extend, from 1 to 12 stages; a stage that still holds an application cannot be deleted, so nobody is moved automatically.

**Comparison and reports.**

- **Two profiles side by side, no winner.** The same criteria with the job clause and each CV's excerpt; the API contract has no score, rank or winner field, and swapping A and B only swaps the columns.
- **PDF evidence report.** Rendered in the background by the worker with PyMuPDF: exact quotes and code-point offsets, the ordering notice and the review status. It is anonymous unless the identity was revealed before the request (and never in its metadata), sealed with the CV version's key, downloaded with `no-store`, audited and deleted after 30 days.
- **Guided review that survives a restart.** The demo's seven-node LangGraph graph runs on one application and stops at its real `human_review` interrupt. Its checkpoints are exported after each execution and stored encrypted in PostgreSQL, so the review resumes after a restart; resuming requires an explicit acknowledgment, recorded with its author and time, and any change of criteria or CV makes the review stale.

Every new route is classified in the authorization matrix (another organisation's stages, applications, reports and reviews answer 404), and migration `0004` is reversible. Details, routes and the deviations from the design (PyMuPDF instead of WeasyPrint, stage settings inside the Pipeline page) are in [docs/pipeline_phase9.md](docs/pipeline_phase9.md).

## Discovery and notifications

Since v0.12.0 (phase 10), the documentary coverage of every open, public job post by every registered candidate's confirmed CV is computed once by the worker, encrypted, and read from both sides: the candidate's **Recommandations** tab and the recruiter's **Découvrir des profils** tab of that job post.

**Recommendations (candidates).**

- **Ordered by what each job post leaves uncovered.** Fewest uncovered required criteria first (total minus documented), then fewest uncovered preferred ones, then the fewest items to interpret; ties are grouped in publication order, marked as not meaningful. Counting documented criteria across posts would favour long posts (2/3 before 1/1); counting what is left uncovered does not, and nothing is ever a proportion.
- **Counts and evidence, never a “match”.** Each post shows « x/y requis · a/b souhaités · n à interpréter », each count a link to the side-by-side evidence of the matching criteria, then the gaps and the application (apply or leave). A permanent notice says it is not an assessment.

**Discovery (recruiters).**

- **Only candidates who turned on visibility, only for public posts.** The single `visible_profile()` rule runs on every query, so withdrawing the « visible par les recruteurs » consent removes a profile at once. Discovery only covers open, public posts: a candidate sees in their recommendations every post for which they can be discovered, with exactly the same counts.
- **Anonymous, in the ranking's order.** Profiles are labelled « Profil D-n » and sorted like the ranking of that post (same post, same totals). The identity can only be revealed after the profile enters the pipeline, through the usual reasoned and audited reveal.
- **Explicit, one profile at a time.** « Ajouter au pipeline de l'offre » is a person's request, audited without identity; the profile enters the first stage with the source « Découverte ». A candidate who leaves a post is not proposed again by its discovery unless they apply.

**Notifications.** In the application only, never by e-mail, and only under the « notifications » consent: explicit, never pre-ticked, revocable with immediate effect, for every role. Candidates hear about posts published after their consent (once, with their counts) and about an organisation adding their profile; recruiters about new applications, only while the candidate is visible. Notifications are deleted after 90 days.

The 10 new operations are in the authorization matrix (another organisation's discovery and another account's notifications answer 404), and migration `0005` is reversible. Details, routes and the choices made are in [docs/discovery_phase10.md](docs/discovery_phase10.md).

## Arabic, security and compliance

Since 1.0.0-rc.1 (phase 11), the platform is functionally complete. What remains before 1.0.0 does not depend on the code: a legal validation and an external penetration test.

**Arabic, right to left.**

- **Complete Modern Standard Arabic.** Every public and signed-in text is translated, typed key for key against the French messages, with the six Arabic plural forms. Choosing « العربية » sets `<html lang="ar" dir="rtl">` before the first paint; e-mails follow the account's language.
- **Direction handled, not just flipped.** The layout uses logical CSS properties only. Arrows and chevrons are mirrored, but never the logo, CV or job excerpts, titles, names or aliases, which keep their own direction (`<bdi>`, `dir="auto"`). Numbers and offsets stay in Western digits.
- **Fonts and scope.** IBM Plex Sans Arabic and Noto Naskh Arabic are self-hosted, with no CDN. The demo workbench stays in English, left to right, and PDF evidence reports stay in French or English.

**Security.**

- **Second factor for recruiters.** No data route answers (`mfa_required`) until the recruiter has an authenticator app enrolled in Clerk **and** a second factor verified in the session; Clerk's own e-mail code for a new browser does not count. Enrolment and backup codes live in Clerk's embedded security settings.
- **Row-level security.** PostgreSQL itself keeps organisations and candidates apart. The application runs as a restricted role; a query without context sees nothing, and membership is checked by the database, so a forged organisation identifier opens nothing.
- **Automated retention.** An inactive candidate account gets a notice e-mail at 11 months and is deleted at 12 months, never sooner than 30 days after the notice; signing in cancels it. Job posts closed for 6 months are deleted with everything attached. Each pass is audited with counts only.
- **Hardening.** The pages run under a strict Content-Security-Policy for scripts (no inline script; clerk-js is served from our own origin, never a CDN); inline styles are allowed for Clerk's components (accepted risk). API responses carry a deny-all policy.
- **CI.** `pip-audit`, `npm audit` and `gitleaks` run on every push.
- **Backups.** Backups are encrypted as a stream with their own key, and `ops/restore-drill.sh` restores one into a scratch database to check it ([backup runbook](docs/BACKUP_RUNBOOK.md)).

**Compliance, prepared but not validated.** [docs/LEGAL_REVIEW.md](docs/LEGAL_REVIEW.md) lists the 36 exact points a lawyer must settle:
- law 09-08 and the CNDP declaration;
- terms of use and privacy policy;
- the notices shown with the ordering.

The drafts of a DPIA, a processing register, the CNDP file elements and the penetration test scope are in [docs/compliance/](docs/compliance/). Nothing in them is presented as legally validated.

**Accessibility.** axe-core (WCAG 2.2 A and AA rules) runs on every screen, in French and Arabic, light and dark: 120 audited screens, no violation.

Routes, choices and limits are in [docs/security_compliance_phase11.md](docs/security_compliance_phase11.md).

Release history and the validation recorded at each phase are in [docs/CHANGELOG.md](docs/CHANGELOG.md).

## Current status

**Current release: v1.0.0-rc.2** (release candidate: functionally complete, not legally validated, no external penetration test). **Phases 1 through 11 are implemented:** backend foundation, Docker infrastructure, React workspace, layout-aware French/English CV parsing, source evidence, human review, deterministic job analysis and document comparison, technical-environment provenance, compact evidence results, source-bound excerpts, bounded LangGraph orchestration, (phase 6) mandatory PostgreSQL with accounts, roles and consents, (phase 7) the candidate space with encrypted CV versions, (phase 8) the recruiter space with attested bulk import and anonymous coverage ordering, (phase 9) the pipeline with explicit, logged moves, two-profile comparison, PDF evidence reports and a persisted guided review, (phase 10) recommendations, anonymous discovery of opted-in candidates and opt-in in-app notifications, and (phase 11) the Arabic interface, the recruiters' second factor, automated retention, row-level security, a strict CSP, security CI and encrypted backups. Optional CV model extraction requires backend configuration and per-upload consent; job analysis and the graph require no AI credentials. Validation for each phase is recorded in the [changelog](docs/CHANGELOG.md).

Implemented:

- Modular, typed FastAPI backend, version `1.0.0-rc.2`.
- Candidate space with encrypted, versioned CVs, private job posts, coverage, gaps, applications to public posts and export (see [Candidate space](#candidate-space)).
- Recruiter space with job posts, attested bulk import, review of imported profiles, anonymous lexicographic ordering with evidence, reasoned identity reveal and invitation links (see [Recruiter space](#recruiter-space)).
- Kanban pipeline with configurable stages, explicit and logged moves and a keyboard alternative, two-profile comparison, PDF evidence reports and a guided LangGraph review persisted encrypted (see [Pipeline, comparison and reports](#pipeline-comparison-and-reports)).
- Recommendations ordered by uncovered criteria, anonymous discovery of candidates who opted in, explicit additions to the pipeline and opt-in in-app notifications (see [Discovery and notifications](#discovery-and-notifications)).
- French, English and Arabic (right to left) interface, a mandatory second factor for recruiters, automated retention, row-level security, encrypted backups with a restore drill (see [Arabic, security and compliance](#arabic-security-and-compliance)).
- PostgreSQL (SQLAlchemy 2, psycopg 3) with reversible Alembic migrations, candidate and recruiter accounts under `/api/v2`, a worker (import queue, coverage computation, PDF reports, retention purges) and local e-mail capture with Mailpit (see [Accounts and roles](#accounts-and-roles)).
- Service information at `GET /` and liveness at `GET /api/v1/health`.
- Swagger documentation at `/docs` and OpenAPI schema at `/openapi.json`.
- Browser CORS access restricted to `http://localhost:5173` for GET and POST requests.
- PDF ingestion at `POST /api/v1/candidates/parse` (multipart field `file`).
- PyMuPDF structure checks, 5 MiB file limit, 10-page limit, and rejection of damaged, encrypted, and textless PDFs.
- Pydantic v2 candidate schemas and deterministic extraction with explicit warnings.
- Six fictional CV scenarios with PDFs generated in memory during tests.
- Automated endpoint, PDF service, extraction, schema, upload-limit, and CORS tests.
- Docker Compose workflow with a non-root backend, dedicated test image, and a required internal PostgreSQL service.
- Responsive React interface with Dashboard, CV Parser, Candidates, and application information pages.
- Layout-aware French/English section and entry extraction, expanded skill vocabulary and source evidence.
- In-memory corrections/removal and explicit reviewed-profile confirmation.
- Optional provider abstraction with structured outputs, evidence rejection and local fallback; no external calls without per-upload consent.
- Typed API client, local PDF validation, structured backend errors, extraction warnings, and temporary candidate profiles.
- Frontend production image with a same-origin Nginx API proxy and React Router fallback.
- French/English job analysis at `POST /api/v1/jobs/analyze`, qualification comparison at `POST /api/v1/jobs/compare`, and public limitations at `GET /api/v1/jobs/capabilities`.
- Reviewed original/corrected requirements, exact job excerpts, qualification-only candidate snapshots and in-memory evidence results at **Job Analysis** (`/matching`).
- Documented, not documented and needs review statuses with explanations; no candidate scores, eligibility decisions or hiring recommendations (the only ordering is the recruiter space's anonymous lexicographic one).
- Decorated multilingual job headings and slash/comma/pipe lists, distinct job-only technology aliases, source-bound location/contract/work-mode metadata and separate environment-only review states.
- Real seven-node LangGraph workflow, memory checkpoints, human interrupt/resume, source verification, session-scoped workflow access and an AI Agents workspace at `/agents`.

Planned:

- Before 1.0.0: the legal validation ([docs/LEGAL_REVIEW.md](docs/LEGAL_REVIEW.md)) and an external penetration test with no open critical or high finding ([scope](docs/compliance/PENTEST_SCOPE.md)).
- Broader/complex CV layout support and OCR.
- Broader independent extraction/comparison holdouts.

The health endpoint checks application liveness only. CORS is a browser access policy, not authentication. Public deployment remains out of scope: any online instance is a demo.

In the `/api/v1` demo, candidate and requirement confirmations are **unverified client workflow assertions**, not authenticated approvals. The API checks current snapshots and original source evidence, but has no authenticated identity or durable review history. Agent workflows additionally require a random browser-session capability for every action; this is local scoping, not multi-user authentication. “Documented” means an unverified profile statement is present; “not documented” does not establish lack of ability. Final interpretation remains with a human.

## Technology stack

| Area | Technology | Status |
| --- | --- | --- |
| Backend | Python, FastAPI, Uvicorn | Implemented |
| Tests | pytest, httpx, FastAPI TestClient | Implemented |
| CV ingestion and schemas | PyMuPDF, python-multipart, Pydantic v2 | Implemented |
| AI orchestration | LangGraph 1.2.15 | Deterministic local evidence workflow with human interrupt/resume; demo checkpoints in memory, recruiter reviews persisted encrypted |
| Database | PostgreSQL 17, SQLAlchemy 2, psycopg 3, Alembic | Required; accounts (linked to Clerk by its user id), consents, organisations, job posts, import queue, matches, pipeline stages and moves, report queue, review runs, shared coverage of public posts, notifications, audit log |
| PDF reports | PyMuPDF `Story` (HTML/CSS to PDF), rendered by the worker | Implemented; no new dependency |
| Accounts | Clerk (identity, `@clerk/react` with bundled clerk-js), PyJWT (local token checks), Mailpit (our local e-mail) | Implemented under `/api/v2` |
| CV encryption | cryptography (AES-256-GCM envelope encryption) | Candidate and imported CVs, queued files, stored comparisons, PDF reports and review checkpoints kept as ciphertext only |
| Frontend | React, TypeScript, Vite, Tailwind CSS, Lucide, React Router, i18next (FR/EN) | Implemented |
| Packaging | Docker, Docker Compose | Implemented |

## Project structure

```text
talentflow-ai/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app, middlewares, routers, workflow lifespan
│   │   ├── api/
│   │   │   ├── local_boundary.py  # Loopback Host/Origin check and 1 MiB JSON limit on /api/v1 and /api/v2
│   │   │   ├── upload_limits.py   # 5 MiB multipart limit for CV uploads
│   │   │   ├── routes/            # /api/v1: health, candidates, jobs, agents
│   │   │   └── v2/                # /api/v2: identity (onboarding, Clerk webhook), account, spaces
│   │   ├── auth/                # Clerk boundary (tokens, Backend API, webhook), rate limiter, mailer
│   │   ├── core/config.py       # Settings from the environment (secret, database, cookies, e-mail)
│   │   ├── db/                  # SQLAlchemy models, sessions and the row-level security context
│   │   ├── storage/             # Envelope encryption of stored CVs (crypto, cv, optional original files),
│   │   │                        # matching (visibility rule, import queue, matches), pipeline, reports, workflows,
│   │   │                        # discovery (recommendations and discovery), notifications
│   │   ├── worker.py            # Import queue, coverage computation, PDF reports, retention purges
│   │   ├── retention.py         # Inactive candidate accounts (notice, then deletion) and closed job posts
│   │   ├── backup.py            # Encrypted backup stream and restore checks
│   │   ├── models/              # Pydantic contracts: candidate.py, job.py
│   │   ├── services/            # pdf, layout, sections, records, multilingual, extraction, llm (optional),
│   │   │                        # jobs, job_formatting, job_vocabulary, ranking (lexicographic ordering), report_pdf
│   │   └── agents/              # LangGraph StateGraph, checkpoints (in memory, or exported for persisted reviews),
│   │                            # verification, boundary middleware
│   ├── migrations/              # Alembic (reversible migrations, tested in CI)
│   ├── tests/                   # pytest suites and fictional fixtures
│   ├── evaluate*.py             # Offline evaluation scripts (CV, jobs, comparison accuracy)
│   ├── requirements.txt / requirements.lock / requirements-dev.txt
│   ├── ruff.toml
│   └── Dockerfile               # base / test / runtime targets
├── frontend/
│   ├── src/
│   │   ├── App.tsx              # Layout, navigation and routes
│   │   ├── pages/               # Dashboard, Parser, Candidates, JobAnalysis, AIAgents, Settings, NotFound
│   │   ├── public/              # Public home, sign-up, sign-in, legal pages and account spaces
│   │   ├── auth/ · i18n/        # /api/v2 client and session context · FR/EN/AR messages
│   │   ├── components/          # ReviewProfile, ComparisonResults, Profile, warnings, ConnectionBadge
│   │   ├── *Session.tsx         # In-memory session state (CV, job, agents)
│   │   ├── *Api.ts / api.ts     # Typed API clients
│   │   └── test/                # Vitest suites
│   ├── e2e/                     # Playwright Chromium scripts and image
│   ├── eslint.config.js
│   ├── nginx.conf
│   └── Dockerfile
├── docs/                        # Architecture notes, CHANGELOG, legal review, compliance drafts, screenshots (docs/images)
├── ops/                         # Encrypted backup and restore drill scripts
├── evaluation/                  # Recorded fictional evaluation results
├── .github/workflows/ci.yml     # Backend, frontend, security and Compose checks
├── docker-compose.yml           # db, migrate, backend, worker, mailpit, frontend
├── compose.dev.yaml / compose.test.yaml / compose.e2e.yaml
├── .env.example
└── README.md
```

## Docker workflow (primary)

Install Docker Desktop for Windows with the WSL 2 backend, enable Linux containers, and start Docker Desktop. The workflow requires the Docker Compose plugin; host Python is unnecessary for container execution and testing. Run commands from `C:\Users\MSI\Desktop\talentflow-ai`.

Initial setup (copy the example only if `.env` does not already exist, then set `TALENTFLOW_SECRET_KEY` and `TALENTFLOW_DATA_KEY` as in the [Quick start](#quick-start)):

```powershell
Set-Location C:\Users\MSI\Desktop\talentflow-ai
docker --version
docker compose version
docker info
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker compose config --quiet
docker compose up -d --build --wait
```

`.env` is required. The example supplies public local-development placeholders for `POSTGRES_DB`, `POSTGRES_USER` and `POSTGRES_PASSWORD` (replace the password), placeholders for `TALENTFLOW_SECRET_KEY` and `TALENTFLOW_DATA_KEY` that the backend refuses until you generate real ones, `CV_ORIGINAL_STORAGE=disabled`, and the names of the Clerk settings (`CLERK_PUBLISHABLE_KEY`, `CLERK_SECRET_KEY`, `CLERK_WEBHOOK_SIGNING_SECRET`, `CLERK_AUTHORIZED_PARTIES`, `REQUIRE_RECRUITER_MFA`). In the Clerk dashboard, enable the authenticator app and backup codes as second factors, keep « Require multi-factor authentication » off, and turn test mode on for a development instance. Compose stops with an explicit error if a required value is missing. Keep `.env` out of Git; secrets go to containers at runtime, never into image contents. Avoid sharing full `docker compose config` output because it contains resolved passwords; use `--quiet` for validation.

Open **http://localhost:5173/welcome** for the public home, **http://localhost:5173** for the demo workspace, **http://localhost:8025** for Mailpit and **http://127.0.0.1:8000/docs** for Swagger. Initial image downloads/builds may take several minutes. HTTP services are published only on loopback (ports 5173, 8000 and 8025 must be free), and every `/api/v1` and `/api/v2` route rejects non-local `Host`/`Origin` headers.

PostgreSQL is required. The `migrate` service runs `alembic upgrade head` before the backend and worker start. The database is reachable from containers as `db:5432` and has no public port. The `postgres_data` volume is never removed by these commands.

Daily operations:

```powershell
docker compose ps
docker compose logs --tail 100 -f backend
docker compose logs --tail 100 db
docker compose stop
docker compose start
docker compose down
```

`stop` keeps containers and data; `down` removes project containers/network and preserves the database volume. Do not add `-v` for ordinary shutdown.

For source editing with reload, explicitly use the development override:

```powershell
docker compose -f docker-compose.yml -f compose.dev.yaml config --quiet
docker compose -f docker-compose.yml -f compose.dev.yaml up -d --build --wait
docker compose -f docker-compose.yml -f compose.dev.yaml logs -f backend
```

Only `backend/app` is mounted, read-only; edits made on the host are visible to Uvicorn. Dependencies remain inside the container. To switch back to the image's normal command, run `docker compose up -d --build --wait`. No automatic development override enables reload in the base configuration.

Build and run the full test suite inside the dedicated test image:

```powershell
docker compose -f docker-compose.yml -f compose.test.yaml build backend
docker compose -f docker-compose.yml -f compose.test.yaml run --rm backend
```

Tests run without host Python, a running API or external services. Database tests use the `test-db` service from `compose.test.yaml`, held in tmpfs and distinct from `postgres_data`. Rebuild the test image after source/test changes. Docker installs `requirements.txt` constrained by the Linux-resolved `requirements.lock`; the Python and PostgreSQL images are pinned by digest. For ordinary rebuilds:

```powershell
docker compose build backend
docker compose -f docker-compose.yml -f compose.test.yaml build backend
docker compose up -d --wait
```

Database persistence and reset: PostgreSQL data is held in the project-scoped `postgres_data` volume, normally named `talentflow-ai_postgres_data`. Initialization variables apply only to an empty volume; changing `.env` does not alter existing database credentials. Inspect project volumes with `docker volume ls --filter label=com.docker.compose.project=talentflow-ai`. After an explicit decision to discard all local database data and any necessary backup, the destructive reset command is `docker compose down --volumes`, followed by `docker compose up -d --wait`. This command is documented only; automated work must obtain explicit approval before running it. Never use a global prune to reset this project.

Troubleshooting: if Docker reports a daemon/named-pipe connection error, start Docker Desktop and verify Linux-container mode and daemon access. If ports 8000 or 5173 are occupied, stop the conflicting service or change its loopback host port. Use `docker compose ps` and service logs to diagnose unhealthy containers. Initial pulls/builds require internet access. Direct browser requests to the backend support CORS from `http://localhost:5173`; the default frontend uses its same-origin proxy.

The backend and frontend run as non-root users; no service is privileged, secrets are excluded from build contexts, and database ports are not published. Public deployment, managed secrets, TLS and worker isolation remain future work. See [Docker architecture](docs/docker_architecture.md).

After intentionally editing `backend/requirements.txt`, refresh the lock in a container before rebuilding normally. This explicit opt-out resolves dependencies without the old lock; leave the running service alone until the reviewed lock and final builds are ready:

```powershell
docker compose build --build-arg LOCK_FILE=/dev/null backend
$resolvedDependencies = docker compose run --rm --no-deps backend python -m pip freeze
if ($LASTEXITCODE -ne 0) { throw "Dependency lock generation failed" }
$resolvedDependencies | Set-Content -Encoding ascii backend/requirements.lock
git diff -- backend/requirements.txt backend/requirements.lock
```

Review the version changes, rebuild both runtime and test images normally, run containerized tests, then recreate the runtime service. Do not replace this Linux lock with a freeze of the Windows virtual environment. Digest pins must also be updated deliberately to receive base-image security fixes; version constraints are not artifact-hash verification.

## Frontend architecture and pages

The existing `frontend/` directory contains a React + TypeScript SPA built by Vite with Tailwind CSS and Lucide icons. `src/App.tsx` owns the shared sidebar/topbar and React Router routes; `pages/Parser.tsx` handles document selection and parsing; `components/Profile.tsx` renders the real candidate contract; `components/ErrorBoundary.tsx` provides recovery from rendering failures. `session.tsx` owns temporary profiles and periodic backend health checks. `types.ts` mirrors the Pydantic candidate and metadata models; `api.ts` handles requests, timeouts, PDF validation, and both structured document errors and FastAPI validation arrays.

**Design system.** All colours, type sizes, spacing, radii, shadows and durations are tokens in `src/theme/tokens.css` (warm-paper light theme, deep-slate dark theme, WCAG AA text contrast); no colour is hard-coded elsewhere. Fonts are self-hosted through `@fontsource` (Instrument Serif, Inter, JetBrains Mono); no CDN is used. Primitives live in `src/components/ui` (Button, Card, Badge, StatusPill, Stepper, EmptyState, Skeleton). The header carries a persistent workflow stepper derived from session state and a theme toggle that follows `prefers-color-scheme` until the user chooses. `prefers-reduced-motion` disables animations.

| Page | Current behavior |
| --- | --- |
| Dashboard | Product home: hero, fictional demo mode, live session state, six-step path, principles and recent activity |
| CV Parser | Select/drop one PDF, validate extension/MIME/header and 5 MiB size, submit, show fields and warnings, retry or upload another |
| Candidates | Successfully parsed profiles in memory, profile detail route, clear session profiles |
| Job Analysis | Select any session profile, confirm its review, analyze FR/EN text, review source-bound requirements and compare qualification evidence |
| AI Agents | Real deterministic LangGraph execution, actual checkpoint/review/resume, source-grounded report; no autonomous model agents |
| Settings | Actual application information, backend status and working health recheck |

The frontend calls `GET /api/v1/health`, `POST /api/v1/candidates/parse`, and `GET /api/v1/candidates/extraction-config` for public optional provider availability. The parse route remains compatible; optional form flags require explicit consent. Multipart requests use the field `file`, letting the browser set the boundary. `VITE_API_BASE_URL` is a build-time Vite variable; an empty value uses relative `/api/v1/...` paths. Vite proxies `/api` to `127.0.0.1:8000` during host development. The Docker frontend uses Nginx on port 8080 to proxy `/api/` to `backend:8000` and serve SPA routes; the browser sees only `localhost:5173`. Frontend startup waits for API health. The Node build stage is excluded from the lightweight non-root Nginx runtime image.

In the demo workbench, processing stays local: no CV file or profile is written to browser storage or a database (the candidate space stores CVs encrypted only, see [Candidate space](#candidate-space)). Optional model assistance transmits extracted text only after explicit per-upload consent to the displayed provider, whose retention policy applies. Successful candidate data is held in React memory until refresh/close or clearing the session. Raw uploaded file references are released after successful parsing. Do not put secrets in `VITE_*` variables: these values are public build output. The default Compose build explicitly uses the same-origin proxy; to change its base URL, change the frontend build argument and rebuild.

For optional host development, install Node 22.12+ (Node 22 LTS is used in Docker), start the backend, then:

```powershell
Set-Location frontend
npm ci
# Optional: copy .env.example to .env and set a public API base URL.
npm run dev
```

Open http://localhost:5173. The dev override `compose.dev.yaml` enables backend reload only; frontend changes require an image rebuild or the optional Vite development server.

## Frontend testing

With Node installed, run from `frontend/`:

```powershell
npm ci
npm test
npm run build
```

Without host Node, test the same source in Docker from the project root:

```powershell
docker build --target test -t talentflow-ai-frontend-test:local frontend
docker run --rm talentflow-ai-frontend-test:local
docker compose build frontend
```

Vitest + Testing Library cover PDF size/type/header validation, multipart API contracts, health, backend document/validation/network errors, timeout handling, upload/drop/loading/retry, profile sections and warnings, candidate session navigation/clearing, no persistent storage, and planned module labels. The production build compiles TypeScript with strict mode before bundling. Existing backend tests remain unchanged and are run separately using the commands below.

Manual browser checks: open Dashboard at desktop and mobile widths; check sidebar keyboard focus and mobile menu; upload a fictional text-based PDF; inspect all result sections and warnings; confirm reviewed corrections; open Job Analysis; paste a fictional job description, review requirements and compare evidence; refresh to verify profiles and results disappear. The application has no OCR, durable persistence, authentication or active agents. Default extraction is deterministic and partial; optional CV model extraction requires backend configuration and explicit consent. Backend health indicates liveness only.

Optional real Chromium smoke test (Docker Desktop, after Compose startup):

```powershell
docker build -t talentflow-ai-browser-test:local frontend/e2e
docker run --rm --ipc=host --add-host=host.docker.internal:host-gateway talentflow-ai-browser-test:local
```

This generates a fictional PDF in browser memory, uploads it to the real API through the frontend, checks profile sections/warnings and candidate navigation, then verifies route reload/session clearing, mobile navigation and invalid PDF handling. It defaults to `http://host.docker.internal:5173`, reaching the Docker Desktop host's published frontend. If host access is unavailable, use `--network talentflow-ai_default -e APP_URL=http://frontend:8080` to test the Compose service directly.

## Windows setup (optional host workflow)

Use PowerShell and the existing Python environment; do not recreate it. From the project root:

```powershell
Set-Location C:\Users\MSI\Desktop\talentflow-ai
.\backend\.venv\Scripts\python.exe -m pip install -r .\backend\requirements.txt
```

For a fresh clone only, install Python 3.10 or later and create the environment with `py -m venv backend/.venv` before installing dependencies. This implementation was tested on Python 3.11. The `/api/v1` demo runs without a database or environment variables; `/api/v2` answers 503 `service_not_configured` until `DATABASE_URL` (or `POSTGRES_*`) and `TALENTFLOW_SECRET_KEY` are set and migrations are applied (`.venv\Scripts\python.exe -m alembic upgrade head`). Never commit credentials or real candidate CVs.

## Run the backend on the host (optional)

From the project root:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open:

- Service: http://127.0.0.1:8000/
- Health: http://127.0.0.1:8000/api/v1/health
- Swagger UI: http://127.0.0.1:8000/docs

`--reload` is for local development. Stop the server with Ctrl+C.

## Run tests on the host (optional)

From the project root:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m pytest
```

Tests use FastAPI TestClient and do not require a running server or external services. The 355 database tests (`/api/v2`, migrations, encryption at rest, worker, pipeline, reports, persisted reviews, discovery and notifications) run only when `TEST_DATABASE_URL` points to a **disposable** PostgreSQL database, because their fixtures downgrade and truncate it; without it they are skipped. See [docs/accounts_phase6.md](docs/accounts_phase6.md#tests) for a one-line throwaway container.

## Parse a CV

In the web interface at http://localhost:5173, open **CV Parser**, choose or drop a fictional PDF, and select **Parse CV**. Review the extracted profile and warnings, then open **Candidates** to revisit it during this session. Select **Upload another CV** to repeat. Textless/scanned, damaged, encrypted, and over-page-limit PDFs are rejected by the backend with actionable errors.

In Swagger at http://127.0.0.1:8000/docs, expand **POST /api/v1/candidates/parse**, select **Try it out**, choose a fictional PDF in the `file` field, and select **Execute**. The file is validated by its actual content; extension and declared MIME type are not trusted. No authentication or external service is required for local development.

PowerShell request example:

```powershell
curl.exe -X POST "http://127.0.0.1:8000/api/v1/candidates/parse" -F "file=@C:\path\to\synthetic.pdf;type=application/pdf"
```

The following is an abbreviated response example using fictional information; additional candidate fields and warnings are returned by the actual schema:

```json
{
  "candidate": {
    "full_name": "Avery Example",
    "email": "avery@example.com",
    "phone": null,
    "linkedin_url": null,
    "github_url": null,
    "education": [],
    "experience": [],
    "technical_skills": [{"name": "Python", "category": "programming_language"}],
    "projects": [],
    "languages": [],
    "certifications": []
  },
  "parsing_metadata": {
    "status": "partial",
    "page_count": 1,
    "engine": "deterministic-v2",
    "warnings": ["experience could not be reliably identified."]
  }
}
```

Document failures use `{"detail":{"code":"encrypted_pdf","message":"Encrypted PDFs are not supported."}}`. Limits return HTTP 413, non-PDF content returns 415, and unreadable, encrypted, over-page-limit or textless PDFs return 422. Missing multipart fields use FastAPI's standard 422 validation response. The full multipart body is limited to 5 MiB plus 64 KiB of form overhead, independently of Content-Length.

## Multilingual parsing, review and evaluation

Phase 3.6 adds complete role/degree subtitles, next-line employers and source-supported locations, abbreviated French/English months, preparatory-cycle education and consecutive/wrapped colon projects. Entry-bound evidence prevents repeated dates/institutions from citing another record. Vocabulary expands CRM/data/web/AI terms with token/URL/negative-context guards; HTML/CSS use `web_technology`. Warnings show a short summary with accessible grouped expansion, and profile sections keep natural heights without redesigning the dashboard.

On four new fictional regression PDFs, field precision improved **68.75% to 100%**, recall **25% to 100%**, exact projects **0/7 to 7/7**, and incorrect/unsupported predicted fields **20/64 to 0/176**. These are development fixtures, not general real-world accuracy. The original eight multilingual fixtures still match all 202 expected fields. Full before/after counts, methodology, snapshot fingerprints and file inventory are in [CV accuracy refinement](docs/cv_accuracy_refinement.md).

```powershell
docker compose -f docker-compose.yml -f compose.test.yaml run --rm --no-deps backend python evaluate.py --dataset accuracy
```


Phase 3.5 retains PDF blocks/lines/spans, fonts and geometry before reading column regions. French and English heading aliases, unlabeled header/entry rules, French month dates, broader skill dictionaries and source evidence supplement existing labeled rules. Missing or ambiguous values remain null/empty with warnings. Profiles still report partial extraction.

After parsing, select **Review & correct profile** to edit identity, education, experience, skills, projects, languages and certifications; remove incorrect entries or add missing values. Review the source evidence and acknowledge the warning review before selecting **Confirm reviewed profile**. Saving new edits clears previous confirmation. Both the original extraction and the reviewed profile stay in browser memory only.

Optional model configuration uses backend `LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_MODEL`, and `LLM_API_KEY` runtime variables; all are empty in `.env.example`. Set `LLM_PROVIDER=openai-compatible`, supply the actual server/model/key, and recreate the backend with the normal Compose command. Local extraction needs none of these values. The frontend displays the destination/model and requires per-upload opt-in before any CV text is sent. Provider failures or unsupported output produce explicit warnings and retain the local result. No model name or provider destination is supplied by the application.

The eight fictional French/English evaluation PDFs are generated in memory from independently authored ground truth. Run from `backend/`:

```powershell
.\.venv\Scripts\python.exe evaluate.py
```

Or run the test image without host Python:

```powershell
docker compose -f docker-compose.yml -f compose.test.yaml build backend
docker compose -f docker-compose.yml -f compose.test.yaml run --rm --no-deps backend python evaluate.py
```

Measured development-fixture results: **202/202 correct predicted fields, 202/202 recalled fields, 8/8 exact profiles, 48/48 skill precision/recall, 0/202 unsupported fields against ground truth**. These are small regression fixtures developed alongside the parser, not an independent holdout or real-world accuracy estimate.

Scanned PDFs still require future OCR. Dense/overlapping/multi-band layouts, hidden annotation URLs, company-first records and ambiguous short dates may remain incomplete. Dictionary matches do not establish proficiency. Quotes/evidence do not verify qualification truth. File/page/text limits do not provide hard native CPU/memory isolation. No real CV is committed, persisted to PostgreSQL or logged by the parser.

See [multilingual parsing and evaluation](docs/multilingual_cv_parsing.md), [recorded evaluation](evaluation/multilingual_results.json), [fictional French output](evaluation/fictional_french_output.json), and [CV parsing architecture](docs/cv_parsing_architecture.md).

## Job analysis and evidence comparison

Open **Job Analysis** at http://localhost:5173/matching. Select any uploaded candidate, including Awaiting review profiles. If needed, follow **Review selected candidate**, review and explicitly confirm the profile, then return with the same selection. Paste a French/English job description, analyze the real source, inspect required/preferred/unspecified groups, correct labels, acknowledge requirement review and select **Compare evidence**. Both reviews are required for comparison. The results show documented, not documented and needs human review sections with explanations and source excerpts. Original extraction and corrections remain separate. Changes to qualifications, confirmation, source or requirements invalidate previous results; refresh/clearing removes session data. The same reviewed documents can now be reused in the AI Agents workflow.

The API endpoints are `POST /api/v1/jobs/analyze`, `POST /api/v1/jobs/compare` and `GET /api/v1/jobs/capabilities`. Comparison accepts qualification-only snapshots and validates source/evidence and current review snapshots. Names, contact fields, employers, institutions, locations, dates and links are excluded. Free-text qualification descriptions still require human privacy review. Confirmations are unverified workflow assertions, without authentication or durable approval records. No ranking, suitability scores, eligibility or employment recommendations are produced.

Technical environment lists, compact results, the Technical Evidence Overview and source-bound excerpts are described in the [changelog](docs/CHANGELOG.md), [job analysis architecture](docs/job_analysis_architecture.md) and [comparison results UX](docs/comparison_results_ux.md).

## Local evidence orchestration (AI Agents)

Open **AI Agents** at http://localhost:5173/agents after reviewing a candidate and job in Job Analysis. Start an evidence workflow to execute real LangGraph nodes: intake validation, candidate preparation, job preparation, existing deterministic comparison, evidence verification, human review and final report. Execution pauses at an actual LangGraph `interrupt`; inspect the evidence, explicitly acknowledge the local review assertion and select **Review & Resume**. Supported `Command(resume=...)` continues the checkpoint and verifies evidence again before finalization. Status/report reads do not rerun nodes.

The workspace reuses current React session reviews and qualification-only payloads. Candidate/job edits invalidate old evidence and acknowledgment. Actual backend steps, blocked/failed errors, cancellation/expiry and the existing Technical Evidence Overview remain inspectable. No model, ranking, proficiency inference or hiring recommendation is added. LangGraph does not automatically improve CV extraction accuracy.

Workflows use separate memory checkpointers, 30-minute TTL, a maximum of 32 retained workflows, bounded retries/timeouts and a random 256-bit browser capability. Input/checkpoints are deleted on terminal states; a completed evidence report can remain until TTL/capacity cleanup. Backend restart loses workflows; browser refresh loses candidate/review state and the capability. Nothing is persisted to PostgreSQL or browser storage. Keep the existing loopback-only deployment: there is no authenticated multi-user access or durable approval history.

Versioned routes are under `/api/v1/agents/workflows`: start, status, review, resume, cancel and report. All require `X-Workflow-Session`; the server verifies ownership, original snapshots, source spans, qualification fields and canonical technical references. Requests are bounded before JSON parsing; validation errors do not echo submitted text. No external provider or tracing export occurs during graph execution.

See [agent workflow testing](docs/agent_workflow_testing.md) for actual results, commands and screenshots, and [LangGraph architecture](docs/langgraph_architecture.md) for actual transitions, schemas, routes, retention, setup and limitations.

## Quality checks and CI

- **Lint:** `ruff check app tests migrations *.py` in `backend/` (rules E/F/I/B/UP, `backend/ruff.toml`; dev tools in `backend/requirements-dev.txt`) and `npm run lint` in `frontend/`.
- **Types and tests:** `npx tsc --noEmit`, `npx vitest run` and `npm run build` in `frontend/`; `pytest` in `backend/`.
- **CI:** `.github/workflows/ci.yml` runs on pushes and pull requests to `main`: backend (lock-constrained install, ruff, Alembic `upgrade` → `downgrade base` → `upgrade` → `check` against a disposable PostgreSQL service, then pytest with database tests and the real backup restore required), frontend (Node 22: lint, tsc, vitest, build), security (`pip-audit` on the Python lock, `npm audit --audit-level=high`, `gitleaks` on the whole history), Compose configuration validation, and `clerk-contract`: on pushes and same-repository pull requests only, it creates a test user on the Clerk **development** instance, checks a real session token with our verifier and deletes the user (secrets `CLERK_TEST_PUBLISHABLE_KEY` and `CLERK_TEST_SECRET_KEY`). It deploys nothing.
- **End-to-end:** seventeen real-API Chromium scripts in `frontend/e2e/`, on a Clerk development instance in test mode (`+clerk_test@example.com` addresses, code 424242, testing tokens past bot protection; run them with `--env-file .env`), recruiters enrolling an authenticator app in each, including the demo mode, `auth-smoke.mjs` (sign-up in Clerk's form, onboarding, the bearer token and no cookie credential, the authenticator enrolled in Clerk's security settings, sign-out, sign-in and deletion here and in Clerk, in French and English), `candidate-smoke.mjs` (CV versions, review, job post criteria, coverage counts, evidence, gaps, diff, export and deletion), `recruiter-smoke.mjs` (attested import of generated PDFs processed by the worker, review, sorted anonymous ordering, evidence, reasoned reveal, deletion through the invitation link, an application hidden when consent is withdrawn) `pipeline-smoke.mjs` (moves by mouse and by keyboard, no e-mail sent, history, stages, comparison, guided review, and the downloaded PDF read back) `discovery-smoke.mjs` (recommendations by uncovered criteria with evidence, anonymous discovery of opted-in candidates only, immediate withdrawal, explicit addition, opt-in notifications, no e-mail), `rtl-smoke.mjs` (the platform in Arabic, right to left, from Clerk's sign-up form to the pipeline: Western digits, mirrored icons, no overflow on a phone, the demo still in English) and `a11y-smoke.mjs` (axe-core on every screen, French and Arabic, light and dark); see [agent workflow testing](docs/agent_workflow_testing.md). To run them back to back, start the backend with the `compose.e2e.yaml` override, which raises only the per-client onboarding limit (`RATE_LIMIT_<NAME>`) and accepts the tokens of the Chromium container (`host.docker.internal`); the default configuration keeps the normal limits.

## Roadmap

The v1 platform is delivered in phases, each tagged with a green CI ([V1_DESIGN.md §9](docs/V1_DESIGN.md)): accounts and roles (v0.8.0, done), candidate space (v0.9.0, done), recruiter space with anonymous coverage ordering (v0.10.0, done), pipeline and evidence reports (v0.11.0, done), discovery (v0.12.0, done), compliance, hardening and the Arabic interface (v1.0.0-rc.1, done, with fixes in v1.0.0-rc.2), then v1.0.0 once the legal validation and an external penetration test are obtained. The recruiter ordering only counts documented criteria (recommendations count what each post leaves uncovered), never produces a score, and never triggers an automatic decision; hiring decisions remain outside this tool's purpose.
