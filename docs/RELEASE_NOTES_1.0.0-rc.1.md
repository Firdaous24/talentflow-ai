# TalentFlow AI 1.0.0-rc.1 — release candidate

**Evidence over scores.** TalentFlow AI organises job applications by documentary coverage: which criteria of a job post a CV documents, with the exact excerpt as proof. It never computes a score or a percentage, and it never takes a decision.

> **Status: functionally complete, not production-ready.**
> - **Not legally validated.** The points a lawyer must settle (Moroccan law 09-08, CNDP declaration, terms, privacy policy, ranking notices) are listed in [LEGAL_REVIEW.md](LEGAL_REVIEW.md).
> - **No external penetration test** has been performed yet.
> - **Not publicly deployed.** Any online instance is a demonstration, with fictional data or invited users only.
> - Scope: Morocco only; not offered in the European Union.
>
> `1.0.0` will follow once the legal validation and a penetration test with no open critical or high finding are obtained.

## Principles

- **Evidence.** Every count links to the exact quote of the CV and of the job post, located by code-point offsets checked against the source.
- **Three statuses only:** *documented*, *not documented* and *needs review*. "Not documented" never means "not competent".
- **Human review.** A CV profile and the job criteria must both be reviewed and confirmed by a person before any comparison; any change invalidates earlier results.
- **Anonymity by default.** The ordering only sees qualifications (never identity, contact, employer, place, dates, photo or protected characteristics). Profiles appear as aliases. An identity is revealed only on purpose, with a logged reason.
- **No automatic decision.** Nothing is rejected, accepted, e-mailed or moved because of a position in a list. Every pipeline move is an explicit, logged human action.
- **Privacy.** CVs are stored encrypted only. Every purpose has its own explicit, revocable consent. No external model is called without configuration and per-request consent.

## What's in this release

### Visitors

- A public home page with a permanent demonstration banner (Morocco only), sign-up with a role choice, e-mail verification, and the legal pages (draft texts).
- An account-free demo workbench: CV parsing, job analysis, evidence comparison and a LangGraph workflow with a real human-review interrupt.
- **French, English and Arabic.** The Arabic interface is right to left, with Western digits, self-hosted Arabic fonts and user content kept in its own direction. The demo stays in English.

### Candidates

- **CVs.** Encrypted, versioned CVs with review, history, diff, export and deletion. The original PDF is not kept by default.
- **Job posts and coverage.** Private job posts with reviewed criteria. The coverage report and the gaps show the job clause and the CV excerpt side by side.
- **Recommendations.** Every open, public job post, ordered by what it leaves uncovered, so long posts are not favoured. Every count links to its evidence.
- **Applications and visibility.** Applications to public job posts. Visibility to recruiters is off by default; withdrawing it takes effect at once.
- **Notifications.** In-app notifications under a separate consent, never by e-mail.
- **Inactive accounts.** An account inactive for 11 months receives a notice e-mail. It is deleted 30 days later at the earliest, unless the person signs in.

### Recruiters

- **Second factor.** An authenticator app (TOTP) is mandatory at every sign-in, with single-use recovery codes.
- **Job posts.** Organisations and job posts with reviewed criteria. Posts can be opened, made public and closed. Closed posts are deleted after 6 months.
- **Bulk import.** Requires an attestation that candidates were informed. Imported CVs are processed by a background worker and deleted after 90 days unless the candidate claims them through an invitation link.
- **Anonymous ranking.** A strict lexicographic order: documented required criteria, then documented preferred criteria, then fewest items to interpret. Ties are grouped, and a permanent notice says the ordering does not assess competence.
- **Pipeline and comparison.** A Kanban pipeline with a full keyboard alternative and a move history. A side-by-side comparison of two profiles, with no winner.
- **Reports and review.** PDF evidence reports. A guided review that survives a restart and resumes only after an explicit acknowledgment.
- **Discovery.** Anonymous discovery of candidates who turned on visibility, for public posts only. A candidate is added to the pipeline one profile at a time, on request.

## Security

- **Accounts.** Argon2id passwords; server-side `HttpOnly` sessions; CSRF on every unsafe request; rate limits; deny-by-default authorization. Another organisation's resource answers 404, never 403.
- **Encryption.**
  - CVs are sealed with AES-256-GCM, one data key per version, wrapped by a master key kept outside the database. Deleting an account destroys its keys, so its CVs become unreadable.
  - Second-factor secrets are sealed; recovery codes are stored as keyed hashes only.
- **Row-level security in PostgreSQL.** The application runs as a restricted role. A query without context sees nothing. Organisation membership is checked by the database itself, so a forged organisation identifier opens nothing.
- **Audit log.** Append-only and pseudonymous; it never holds an e-mail address, a password or any content. Every e-mail sent is logged with its template and time only.
- **Browser protection.** A strict Content-Security-Policy (no inline script or style), a deny-all policy on API responses, and loopback-only ports in the Compose setup.
- **Backups.** Encrypted as a stream with a key separate from the data key. The restore is tested: automatically in CI, and with a drill script against the Compose stack.
- **CI.** Every push runs `pip-audit`, `npm audit` (high and critical) and `gitleaks` on the whole history, and Dependabot proposes updates.

## Accessibility

axe-core runs the WCAG 2.2 A and AA rules on 120 screens: public, candidate, recruiter, second factor and demo, in French and Arabic, light and dark. It reports no violation. Every drag and drop has a keyboard alternative, and reduced motion is respected.

## Validation

- **Backend:** 1224 tests, PostgreSQL and row-level security included. They cover:
  - the generated authorization matrix;
  - retention with a simulated clock;
  - a real encrypted backup restored into a new database;
  - reversible migrations.
- **Frontend:** 139 tests, ESLint and strict TypeScript.
- **Browser:** 17 real-API Chromium workflows, including the whole platform in Arabic and the accessibility sweep.

## Known limitations

- **Legal:** not validated, and the 36 open points are listed. The terms of use and privacy policy are drafts, and the data controller's identity and contact channel are still to be defined.
- **Penetration test:** not performed. The scope is prepared in [compliance/PENTEST_SCOPE.md](compliance/PENTEST_SCOPE.md).
- **Recruiter second factor:** an account that loses both its device and its recovery codes needs an operator procedure, which is not yet defined. There is no reset by e-mail.
- **Inactive recruiter accounts:** the design sets no retention period for them, so none is applied.
- **PDF evidence reports:** available in French and English only.
- **Arabic:** the interface only. CVs and job posts are analysed in French and English.
- **Second-factor enrolment:** there is no QR code. The key is shown in groups of four characters, with an `otpauth://` link.
- **Production setup:** TLS, HSTS, off-site backup scheduling and volume encryption belong to the hosting setup and are not provided here.

## Upgrading from 0.12.0

- **Migrations.** Run `0006` (Arabic locale, second factor, inactivity notice) and `0007` (row-level security). Migration `0007` creates the cluster role `talentflow_app`. On a new PostgreSQL server, create this role before restoring a backup ([BACKUP_RUNBOOK.md](BACKUP_RUNBOOK.md)).
- **Recruiters.** Every recruiter enrols an authenticator app at their next sign-in.
- **Backups.** Set `TALENTFLOW_BACKUP_KEY` in the shell that runs `ops/backup.sh`. Never put it in `.env` and never store it next to the backups.

Full history: [CHANGELOG.md](CHANGELOG.md) · Design: [V1_DESIGN.md](V1_DESIGN.md) · Phase details: [security_compliance_phase11.md](security_compliance_phase11.md).
