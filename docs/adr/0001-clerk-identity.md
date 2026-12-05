# ADR 0001 — Identity with Clerk, authorization in the backend

- **Status:** proposed (2026-12-05), waiting for approval before any code
- **Branch:** `feat/clerk-auth`
- **Replaces:** the account authentication of phase 6 and the second factor of phase 11, which covered passwords, server sessions, double-submit CSRF and home-made TOTP ([accounts_phase6.md](../accounts_phase6.md), [security_compliance_phase11.md](../security_compliance_phase11.md))

## Context

Accounts (`/api/v2`) currently rely on authentication written in this repository:

- **Credentials and sessions.** Passwords are hashed with argon2. Server-side sessions use a `HttpOnly` cookie, with a 7-day absolute and 12-hour idle lifetime. A signed double-submit CSRF token protects every unsafe method.
- **E-mail flows.** E-mail verification and password reset use single-use hashed tokens.
- **Second factor.** A TOTP second factor with recovery codes is mandatory for recruiters.

The product needs a normal sign-up: e-mail, Google, and later other providers. Keeping that surface in-house means maintaining sensitive code: credentials, account recovery, OAuth, bot protection and MFA enrolment. The owner chose Clerk for identity.

Everything the product's guarantees depend on stays in the backend:

- roles and organizations;
- row-level security;
- the audit log and consents;
- anonymity and the ranking rules;
- retention and erasure.

The demo API (`/api/v1`) has no accounts and is not affected.

## Decision

**Clerk handles identity:**

- sign-up and sign-in (e-mail, Google);
- e-mail verification and account recovery;
- sessions and session tokens;
- enrolment and checking of the second factor.

**The backend keeps authorization:**

- the candidate and recruiter roles;
- internal organizations and memberships;
- RLS and audit;
- consents, anonymity and identity reveal;
- retention, account deletion and complete erasure.

**What this means in practice:**

- **Clerk Organizations are not used.**
- **No authorization data in Clerk.** No role, membership or consent is stored in Clerk metadata.
- **One link between the two.** The only link between the two systems is the Clerk user id (`user_…`), kept in `users.clerk_user_id`.
- **Embedded components.** The frontend uses Clerk's prebuilt components embedded in our own pages: `<SignIn>`, `<SignUp>`, and `<UserProfile>` for the security section. The hosted Account Portal is not used.

## Design

### 1. What Clerk receives, what it never receives

- **Clerk processes** the e-mail address, the name if the person types one, the Google profile when Google is chosen, the second-factor secrets, and session metadata (IP address, device). Clerk's bot and fraud protection (Cloudflare Turnstile, Clerk Protect) also processes browser signals.
- **Clerk never receives** a CV or anything from a CV, a job post, a role, a consent, an organization, a match or an audit entry.
- **Our database keeps** the internal user id, `clerk_user_id`, the verified e-mail (needed for the inactivity notice), the role, the locale and the consents, plus all business data, as today.

### 2. Verifying a request (backend)

- **Header only.** Every `/api/v2` route reads the session token from `Authorization: Bearer …` only, never from a cookie.
  - Without ambient credentials there is no CSRF surface. The CSRF middleware, the `/auth/csrf` route and the cookies are removed.
  - The `Host`/`Origin` allow-list (`local_requests_only`) and the body size limits stay.
- **Checks on the token:**
  - **Signature:** RS256 only, other algorithms refused. The key is either the instance's PEM public key from `CLERK_JWT_KEY` (networkless, the default) or the Frontend API JWKS fetched once and cached.
  - **`iss`:** must equal the instance's Frontend API URL.
  - **`azp`:** must be in `CLERK_AUTHORIZED_PARTIES`, the frontend origins. Clerk session tokens carry no `aud` claim, so `azp` is the audience check Clerk documents; a missing `azp` is refused.
  - **`exp` and `nbf`:** checked with at most 5 seconds of leeway.
  - **`sub` and `sid`:** must be present.
- **Errors:**
  - an invalid, expired or wrongly signed token → `401 not_authenticated`;
  - a valid token for a Clerk user who has not finished onboarding → `403 onboarding_required`;
  - the wrong role → `403 forbidden_role`, unchanged;
  - another organization's resource → `404`, unchanged.
- **RLS.** The context is set exactly as today from the **internal** user id (`app.user_id`, `app.org_id`, `app.scope`). The Clerk id never reaches a policy.
- **Library.** PyJWT with `cryptography`, already a dependency, plus `svix` for webhooks. Both are small and audited, and both are pinned in `requirements.lock` the usual way. The Clerk Python SDK is only needed for Backend API calls; if those three calls stay simple, plain `httpx` is enough, and that is the default choice.

### 3. User lifecycle

1. **Sign-up.** It happens in Clerk. No local row exists yet: data minimization means nothing is stored for someone who never finishes onboarding.
2. **Onboarding** (`POST /api/v2/onboarding`, authenticated by the Clerk token):
   - The person chooses the **role** (candidate or recruiter, final as today), accepts the **terms** (a versioned consent) and chooses optional consents and the locale.
   - The backend reads the verified primary e-mail through the Clerk Backend API (`GET /v1/users/{id}`, secret key) and creates the local user.
   - This step is audited (`account.created`, pseudonymized actor) and rate limited.
3. **Webhook** (`POST /api/v2/webhooks/clerk`), signed by Svix and checked on the raw body:
   - The `svix-id`, `svix-timestamp` and `svix-signature` headers are checked with a 5-minute tolerance. Each `svix-id` is processed only once and the record is kept 24 hours, so a retried delivery is not processed twice.
   - `user.created` → nothing (see 2).
   - `user.updated` → the e-mail is updated if the local user exists.
   - `user.deleted` → **complete erasure** through the same code as `DELETE /me`: CVs, profiles, consents, memberships, notifications and matches. The audit keeps only a pseudonymized entry.
   - An unsigned, wrongly signed or stale request → `400`, with nothing processed.
   - The route is excluded from bearer authentication only. It runs in an explicit `rls.system_scope()`.
4. **Reconciliation** (worker, daily). The local stack is not reachable from the Internet, so Clerk cannot deliver webhooks to it without a tunnel. The worker therefore asks the Backend API whether each linked Clerk user still exists and erases those deleted in Clerk. The webhook gives speed; the reconciliation gives the guarantee.
5. **Deletion on our side** (`DELETE /me`, or retention after 12 months of inactivity):
   - Local erasure happens first and never waits for Clerk.
   - The Clerk user is then deleted through the Backend API. If Clerk is unreachable, only the `clerk_user_id` is kept in a `clerk_deletions` outbox and the worker retries; the row is removed on success.
6. **Activity.** `last_active_at` is updated by authenticated requests, at most every 5 minutes, as today. The inactivity notice e-mail is still ours, sent through `send_mail()` and audited.

### 4. Second factor for recruiters

- **Clerk settings.** In the Clerk dashboard, TOTP and backup codes are enabled as second factors. The global « Require multi-factor authentication » switch stays **off**, because it would force candidates too. SMS is not enabled.
- **Enforcement by the backend.**
  - A recruiter's request is accepted only if the token's `fva` claim shows a second factor verified in this session (`fva[1] >= 0`). Otherwise the answer is `403 mfa_required`, the same code as today, and the interface shows the embedded `<UserProfile>` security section to enrol, then asks for the second factor through Clerk's reverification.
  - Candidates are not required to use a second factor, as today.
- **Sensitive actions.** Account deletion requires a first factor verified in the last 10 minutes (`fva[0] <= 10`, Clerk reverification). This replaces the password re-entry.
- **Cost.** In production, Clerk's MFA requires a paid plan. A development instance is free for building and testing.

### 5. Frontend

- **Package.** `@clerk/react` (the current major), with `<ClerkProvider>` mounted only under the public paths (`isPublicPath`), as `AuthProvider` today. The demo workbench never loads Clerk.
- **Pages.**
  - `/login` and `/register` embed `<SignIn>` and `<SignUp>` inside our existing page layout.
  - `/onboarding` holds the role choice, terms and consents, then lands on the candidate or recruiter space.
  - `/account/security` embeds `<UserProfile>` for the second factor.
  - The claim link keeps working: after sign-up and onboarding, the claim is accepted with its token.
  - The verification, password and second-factor pages are removed.
- **API calls.** Every call adds `Authorization: Bearer <getToken()>`. CSRF code is removed.
- **Look.**
  - The `appearance` values come from `src/theme/tokens.css`, read as computed values for light and dark. Direct values are used rather than `var()`, because Clerk derives shades with `color-mix()`. Radii and fonts are ours too; no colour is hard-coded.
  - `not_documented` and error colours keep their rules.
  - Fonts are still self-hosted.
- **Languages.**
  - `frFR`, `enUS` and `arSA` from `@clerk/localizations` (marked experimental by Clerk), completed by our own strings from `src/i18n/{fr,en,ar}.ts` where the provided text is missing or does not match our wording.
  - **RTL is the first thing checked in the implementation.** Clerk documents the Arabic locale but not a right-to-left layout. If the components do not mirror correctly inside `dir="rtl"`, I will stop and propose the alternative: our own forms built on Clerk's hooks, which give full control of RTL and CSP but mean more code.
- **No CDN.** `clerk-js` and `@clerk/ui` are served from our own origin (bundled or copied at build time) instead of Clerk's CDN, if the current major supports it. Otherwise the Frontend API host is added to `script-src` and the gap is noted.

### 6. Content-Security-Policy

Only what Clerk documents for its components is added, with the instance's Frontend API host (`FAPI`) filled in when the container starts:

| Directive | Added |
|---|---|
| `connect-src` | `https://FAPI`, `https://*.protect.clerk.com:*` |
| `script-src` | `https://challenges.cloudflare.com`, `https://*.protect.clerk.com` (plus `https://FAPI` only if clerk-js cannot be self-hosted) |
| `frame-src` | `https://challenges.cloudflare.com`, `https://*.protect.clerk.com` |
| `img-src` | `https://img.clerk.com` |
| `worker-src` | `'self' blob:` |
| `style-src` | `'unsafe-inline'`: **an accepted risk**. Clerk's components inject runtime CSS, and Clerk lists removing this requirement as roadmap work. Scripts stay without `'unsafe-inline'`. |

- **Unchanged:** `frame-ancestors 'none'`, `object-src 'none'` and `base-uri 'self'`.
- **`form-action 'self'`.** It stays, because Google sign-in is a redirect, not a form post.
- **API.** The API's own CSP does not change.

### 7. What is removed

- **Routes:**
  - `/api/v2/auth/{csrf,register,verify-email,verify-email/resend,login,logout,password/forgot,password/reset}`;
  - `/api/v2/auth/mfa/{setup,enable,verify}`.
  - `/api/v2/auth/me` becomes `GET /api/v2/me/account`, which returns the role, onboarding status, the second-factor status from the token, and consents.
- **Backend code:**
  - `app/auth/security.py` (argon2, session tokens, CSRF);
  - `app/auth/mfa.py`;
  - the `AccountBoundaryMiddleware` CSRF branch;
  - the register, login and MFA rate limits;
  - the e-mail templates `verify_email`, `already_registered` and `reset_password`;
  - `argon2-cffi`.
- **Frontend:**
  - `Login`, `Register`, `VerifyEmail`, `Password` and `SecondFactor` are rewritten or removed;
  - `auth/api.ts` loses CSRF and cookies.
- **E2E:**
  - `mfa.mjs` and the e-mail parts of `platform.mjs` and `auth-smoke.mjs` are rewritten for Clerk's test mode;
  - Mailpit stays for the inactivity notice.

### 8. Data migration — `0008_clerk_identity` (reversible)

**Upgrade:**

- `users`:
  - adds `clerk_user_id` (unique, nullable for legacy rows);
  - drops `password_hash`, `mfa_secret_enc`, `mfa_enabled_at` and `mfa_last_step`;
  - keeps `email_verified_at`, now copied from Clerk.
- Drops the `sessions`, `email_tokens` and `mfa_recovery_codes` tables.
- Adds `webhook_events` (processed `svix-id`, 24 hours) and `clerk_deletions` (outbox). Both get RLS policies (system scope only) and are classified in `tests/test_v2_rls.py`.

**Downgrade:**

- recreates the dropped columns (nullable) and tables, empty;
- drops `clerk_user_id` and the two new tables.
- Accounts created through Clerk cannot sign in with the old system after a downgrade, since they have no password. This is documented, not hidden.

**Existing rows:**

- **No row is deleted by the migration.** Legacy accounts keep their data but can no longer sign in: they have no `clerk_user_id`, and no automatic linking by e-mail is done, so no account is migrated.
- An explicit command, `python -m app.ops purge_unlinked_accounts`, dry run by default, erases them when the owner decides.

CI checks the usual `upgrade → downgrade base → upgrade → alembic check`.

### 9. Configuration and secrets

Only names appear in the repository. Values live in `.env`, which is never read, displayed or committed, or in GitHub secrets.

| Variable | Used by | Where it comes from |
|---|---|---|
| `CLERK_PUBLISHABLE_KEY` | frontend (runtime config file written at container start, not baked into the image), backend (Frontend API host) | Clerk dashboard → API keys |
| `CLERK_SECRET_KEY` | backend (Backend API: read e-mail, delete user, reconciliation), E2E (testing tokens) | Clerk dashboard → API keys |
| `CLERK_JWT_KEY` | backend (networkless verification) | Clerk dashboard → API keys → JWKS public key (PEM); optional, otherwise the JWKS is fetched |
| `CLERK_WEBHOOK_SIGNING_SECRET` | backend (`whsec_…`) | Clerk dashboard → Webhooks, once an endpoint URL exists |
| `CLERK_AUTHORIZED_PARTIES` | backend | not secret: `http://localhost:5173` locally |

### 10. Tests

- **Backend.** The tests never call Clerk. They generate an RSA key pair, sign their own tokens and use a test `whsec_` secret. They cover:
  - a valid token;
  - an expired token, a not-yet-valid token, a wrong signature, the `none` or HS256 algorithm, a wrong `iss` and a missing or foreign `azp`;
  - onboarding missing, role missing or wrong, and a recruiter without a verified second factor;
  - webhooks signed, unsigned, wrongly signed, stale and replayed;
  - deletion by webhook as a complete erasure, and reconciliation;
  - deletion with the Clerk API unreachable (outbox).
  - The authorization matrix and RLS isolation tests keep their assertions, with the new routes classified.
- **Frontend.** vitest with `@clerk/react` mocked covers onboarding, the role guard, the second-factor prompt, translations in three languages and RTL markup.
- **E2E.**
  - **Setup.** The development instance runs with **Test mode** on. Addresses are `…+clerk_test@example.com` and the code is `424242`, so no e-mail is sent. `@clerk/testing` provides testing tokens past bot protection.
  - **Second factor.** The recruiter's second factor is enrolled through the real `<UserProfile>` with our TOTP helper.
  - **Cleanup.** Every script deletes its users, both in our database and in Clerk.
  - The 17 scripts stay 17. The authentication script tests sign-up, onboarding, roles, the second factor and deletion.
- **CI.**
  - The existing jobs need no secret.
  - A new `clerk-contract` job runs only on pushes and same-repository PRs, never on forks. It creates a `+clerk_test` user on the **development** instance, gets a real session token, checks it with our verifier (so a change in Clerk's token format is caught) and deletes the user.
  - It needs two GitHub secrets from the development instance: `CLERK_TEST_PUBLISHABLE_KEY` and `CLERK_TEST_SECRET_KEY`. Never production keys.

### 11. Legal and privacy

- **Clerk becomes a processor outside Morocco.**
  - Clerk, Inc. hosts all customer data in the United States (Google Cloud, Cloudflare) and offers no region choice. Its DPA allows processing wherever Clerk or its subprocessors operate.
  - Under law 09-08, a transfer to a country without recognized adequate protection needs the CNDP's authorization or a legal ground. This is a new open point in `LEGAL_REVIEW.md`, together with the DPA, the subprocessor list and the transfer documentation.
- **Google** becomes an identity provider for those who choose it.
- **Privacy policy** (fr, en, ar), « Who processes your data »: Clerk (identity, sessions, second factor, bot protection), in the United States, with the data listed in §1; Google when chosen.
- **Not affected:** CVs and all business data stay in our database only, encrypted as today.

## Consequences

**Benefits:**

- no password storage, recovery or OAuth code of our own;
- Google sign-up and bot protection out of the box;
- a maintained second factor.

**Costs and risks:**

- **Local-first is weakened.** Signing in needs the Internet and Clerk's availability; a Clerk outage blocks sign-in, though not the demo. Token checks stay local (networkless).
- **CSP.** `style-src` gains `'unsafe-inline'`, and third-party hosts are added for bot protection.
- **Transfer of identity data to the United States** needs a legal decision before any real use.
- **Vendor dependency.** The internal user id stays the key of all our data, so leaving Clerk later means relinking identities, not migrating data.
- **Price.** A paid plan is needed for MFA in production.

## Alternatives considered

- **Keep the in-house authentication.** It is local and done, but adding Google, bot protection and recovery is costly and sensitive. Rejected by the owner's choice of a managed provider.
- **Self-hosted Keycloak or Ory.** Data could stay in Morocco and local-first would be kept, at the cost of operating it. Not retained here, but it remains the fallback if the CNDP transfer is refused.
- **Clerk with only our own forms (hooks, no prebuilt components).** CSP can stay strict and RTL is fully under control, but there is much more code to write. This is the fallback if the prebuilt components fail the RTL or accessibility checks.
- **Clerk Organizations and roles in Clerk metadata.** Rejected: authorization, anonymity and RLS must stay in the backend.

## Migration plan

Each step is one or more commits on `feat/clerk-auth`. The full suite runs at the end, then a PR, and I stop before the merge.

1. **Spike, checked before going further.** Embedded `<SignIn>`/`<SignUp>` with `arSA` in `dir="rtl"`, the CSP in the nginx container, self-hosted clerk-js, and an axe check. If RTL or accessibility fails, stop and decide.
2. **Backend, verification:**
   - the token verifier (`app/auth/clerk.py`), the new `current_user`, the second-factor rule from `fva`, and the removal of CSRF;
   - the authorization matrix updated;
   - token tests.
3. **Backend, lifecycle:**
   - onboarding, webhook (Svix), reconciliation, the Clerk deletion outbox, and deletion with reverification;
   - lifecycle tests.
4. **Migration `0008`** and removal of the old code (routes, models, templates, rate limits, `argon2-cffi`), with the lock updated the usual way.
5. **Frontend:**
   - `ClerkProvider`, the login and register pages, onboarding, security, bearer calls;
   - `appearance` from tokens, localizations with our overrides, RTL;
   - vitest.
6. **CSP and runtime configuration** (nginx template filled from the environment at start), Compose variables (names only).
7. **E2E** rewritten for test mode, plus the `clerk-contract` CI job.
8. **Documentation:**
   - this ADR marked accepted;
   - `accounts_phase6.md` and `security_compliance_phase11.md` updated;
   - `LEGAL_REVIEW.md`, the privacy policy, the README, the CHANGELOG (« Unreleased ») and `BACKUP_RUNBOOK.md` (the `talentflow_app` role is unchanged; sessions are no longer in backups).
9. **Validation:** ruff, pytest with the real restore, ESLint, tsc, vitest, build, the stack rebuilt, the 17 E2E, then the PR, a green CI, and a stop.

**Rollback.** Until the merge, `main` is untouched. After a merge, `alembic downgrade` to `0007` and the previous image bring the old authentication back, but accounts created through Clerk cannot sign in to it.
