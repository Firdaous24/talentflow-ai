# Phase 6 — Comptes, rôles et PostgreSQL (v0.8.0)

Première phase de la plateforme v1 ([V1_DESIGN.md](V1_DESIGN.md), §9). Elle livre les fondations : base obligatoire, comptes à rôle, consentements et pages publiques. La démo `/api/v1` reste publique et sans compte.

> **Identité avec Clerk ([ADR 0001](adr/0001-clerk-identity.md)).** Depuis la migration `0008`, l'inscription, la connexion, la vérification de l'adresse, les sessions et le second facteur sont confiés à Clerk ; le backend garde l'autorisation (rôles, organisations, RLS, audit, consentements, anonymat, rétention, effacement). Les mots de passe, sessions serveur, jetons CSRF et TOTP maison décrits dans les versions précédentes de ce document ont été retirés. Ce document décrit l'état actuel.

## Démarrer en local

1. Copier `.env.example` en `.env`, puis générer le secret :
   `python -c "import secrets; print(secrets.token_urlsafe(48))"` → `TALENTFLOW_SECRET_KEY`.
   Le backend refuse toute valeur de moins de 32 caractères ou commençant par `change-me`.
   Renseigner aussi `CLERK_PUBLISHABLE_KEY` et `CLERK_SECRET_KEY` d'une instance Clerk de **développement**
   (tableau de bord Clerk → API keys ; `VITE_CLERK_PUBLISHABLE_KEY` est accepté comme synonyme). Dans le tableau de bord :
   e-mail et mot de passe, **application d'authentification et codes de secours activés comme second facteur**,
   « Require multi-factor authentication » désactivé, mode test activé.
2. `docker compose up -d --build --wait`. Services lancés :
   - `db` ;
   - `migrate` (exécute `alembic upgrade head` puis s'arrête) ;
   - `backend` ;
   - `worker` ;
   - `mailpit` ;
   - `frontend`.
3. Les pages publiques :
   - accueil : http://localhost:5173/welcome ;
   - démo : http://localhost:5173/ ;
   - e-mails capturés : http://localhost:8025 (Mailpit, aucun envoi externe).

Ouvrir l'interface exactement à l'adresse `APP_BASE_URL` (`http://localhost:5173`) : seuls les jetons émis pour cette origine
(`azp`) sont acceptés, sauf ajout explicite dans `CLERK_AUTHORIZED_PARTIES`.

## API `/api/v2`

Chaque requête porte `Authorization: Bearer <jeton de session Clerk>` ; aucun cookie n'est une preuve d'identité, il n'y a donc plus de jeton CSRF.

| Route | Accès | Rôle |
|---|---|---|
| `GET /me/account` | jeton Clerk valide | Le compte local (rôle, organisations, état du second facteur) ; `403 onboarding_required` tant que l'inscription n'est pas finalisée |
| `POST /onboarding` | jeton Clerk valide | Finalise le compte : `{role, locale, accept_terms, marketing}` ; l'adresse vérifiée est lue chez Clerk (API Backend) ; 10 par heure et par client |
| `POST /webhooks/clerk` | public (signature Svix) | Événements utilisateur de Clerk : `user.updated` (adresse), `user.deleted` (effacement complet) ; chaque livraison traitée une fois |
| `PATCH /me` · `DELETE /me` | connecté | Langue ; suppression du compte, ici puis chez Clerk (premier facteur vérifié depuis moins de 10 minutes : revérification Clerk) |
| `GET /me/consents` · `PUT /me/consents/{purpose}` | connecté | Consentements séparés, datés, versionnés, retirables |
| `POST/GET /orgs` · `GET /orgs/{id}` · `/orgs/{id}/members` | recruteur | Organisations minimales, filtrées par adhésion |
| `GET /candidate/overview` | candidat | Espace candidat |

Erreurs au format `{"detail": {"code", "message"}}` :

| Code | Statut | Cas |
|---|---|---|
| `not_authenticated` | 401 | Jeton absent, mal formé, expiré, mal signé, d'une autre origine (`azp`) ou d'une session Clerk « pending » |
| `onboarding_required` | 403 | Utilisateur Clerk sans compte local (rôle non choisi) |
| `already_onboarded` · `email_not_verified` · `email_in_use` | 409 | Inscription déjà finalisée ; adresse non vérifiée chez Clerk ; adresse d'un autre compte (jamais de liaison silencieuse) |
| `mfa_required` | 403 | Recruteur sans application d'authentification enrôlée **et** vérifiée dans la session |
| `reverification_required` | 403 | Suppression du compte sans premier facteur récent |
| `forbidden_role` | 403 | La route est réservée à un autre rôle |
| `not_found` | 404 | Ressource d'une autre organisation, ou inexistante (même réponse) |
| `too_many_attempts` | 429 | Limite atteinte, avec l'en-tête `Retry-After` |
| `validation_error` | 422 | Champs invalides ; les valeurs soumises ne sont jamais renvoyées |
| `identity_unavailable` | 503 | Clerk injoignable (clés JWKS ou API Backend) |
| `service_not_configured` | 503 | Variables d'environnement absentes ou dangereuses ; `/api/v1` continue de répondre |

## Sécurité

- **Jetons de session** (`app/auth/clerk.py`) :
  - RS256 uniquement, clé tirée de la JWKS de l'instance (hôte déduit de la clé publiable), mise en cache une heure et relue si Clerk change de clé ;
  - `iss` = l'API Frontend de l'instance ; `azp` dans `CLERK_AUTHORIZED_PARTIES` (défaut : `APP_BASE_URL`) ; `exp` et `nbf` à 5 s près ; `sub` et `sid` bien formés ;
  - une session « pending » (tâche Clerk à terminer) est refusée.
- **Second facteur des recruteurs** (décision D11, `REQUIRE_RECRUITER_MFA`, activé par défaut) : application d'authentification enrôlée chez Clerk
  **et** second facteur vérifié dans la session (`fva`). Le code e-mail que Clerk demande sur un nouveau navigateur compte dans `fva`
  mais n'est pas une application d'authentification : d'où la double condition. Limite documentée : en production, la MFA de Clerk
  demande une offre payante ; `REQUIRE_RECRUITER_MFA=false` lève la règle tant qu'elle n'est pas souscrite.
- **Limites de débit** (en mémoire, un seul worker uvicorn, décision D16) :
  - finalisation du compte : 10 par heure par client (`RATE_LIMIT_ONBOARDINGS_PER_CLIENT`) ;
  - inscription, connexion et second facteur : limités par Clerk ;
  - chaque politique se règle par une variable `RATE_LIMIT_<NOM>` (plusieurs fenêtres séparées par des virgules) ; une valeur invalide
    empêche le démarrage. Seul l'override `compose.e2e.yaml`, réservé aux E2E locaux, relève la limite de finalisation : la configuration
    Compose par défaut n'en définit aucune (vérifié par un test).
- **Frontière locale** : le contrôle `Host`/`Origin` et la limite JSON de 1 Mio s'appliquent aussi à `/api/v2`. Un nom d'hôte en ligne ne s'ajoute qu'explicitement, via `TALENTFLOW_ALLOWED_HOSTS`.
- **En-têtes** :
  - `/api/v2` : `no-store`, `no-referrer`, `nosniff`, `DENY`, CSP qui interdit tout contenu ;
  - frontend : CSP stricte côté scripts (`script-src 'self'` plus la protection anti-robots de Clerk), `style-src 'unsafe-inline'` (risque accepté, ADR 0001 §6).
- **Journal d'audit** :
  - acteur pseudonymisé par HMAC, sans e-mail, mot de passe ni contenu ; jamais l'identifiant Clerk ;
  - chaque e-mail envoyé y laisse une entrée `email.sent` : le type de modèle et l'heure, le destinataire pseudonymisé ;
  - un déclencheur PostgreSQL interdit `UPDATE` et n'autorise `DELETE` qu'au-delà de 12 mois (rétention A3).
- **Suppression du compte** :
  - premier facteur vérifié depuis moins de 10 minutes (Clerk le redemande au besoin) ; jamais bloquée par le second facteur ;
  - efface l'utilisateur, ses consentements et adhésions, son CV chiffré et ses clés ; une organisation sans autre membre est supprimée,
    sinon la propriété passe au membre suivant ;
  - l'utilisateur Clerk est supprimé ensuite ; si Clerk est injoignable, seul son identifiant attend dans `clerk_deletions` et le worker réessaie ;
  - il ne reste qu'une entrée d'audit `account.deleted` pseudonymisée.

## Worker

`python -m app.worker` effectue une passe de rétention toutes les heures (`WORKER_INTERVAL_SECONDS`) :
- identifiants de livraison du webhook de plus de 24 heures ;
- entrées d'audit de plus de 12 mois ;
- suppressions Clerk en attente (`clerk_deletions`).

Et, chaque jour (`WORKER_RECONCILE_SECONDS`), la **réconciliation** avec Clerk : les comptes dont l'utilisateur Clerk n'existe plus sont
effacés complètement. La pile locale n'est pas joignable depuis Internet ; c'est donc la garantie, le webhook signé ne fait qu'accélérer
une fois déployé. Si plus de la moitié des comptes liés (au-delà de cinq) semblent absents à la fois, la réconciliation refuse et le
journalise (une clé secrète d'une autre instance répondrait « aucun utilisateur »).

Seuls des compteurs sont journalisés.

## Tests

| Niveau | Fichier | Contenu |
|---|---|---|
| Unitaire | `tests/test_clerk.py` | Jetons valides, expirés, pas encore valides, mal signés, `none`/HS256, mauvais `iss`, `azp` absent ou étranger, session « pending » ; cache JWKS et rotation ; signature Svix (exemple publié) ; client de l'API Backend |
| Unitaire | `tests/test_v2_security.py` | Jetons de revendication, pseudonymes, limiteur (horloge simulée), configuration, UUID v7, aucun cookie posé, frontière locale, 503 sans configuration |
| Migrations | `tests/test_v2_migrations.py` | `upgrade` → `downgrade` → `upgrade`, `0008` réversible sans perte de compte, absence de dérive modèles/migration, audit en ajout seul, contraintes |
| API | `tests/test_v2_identity.py` | Finalisation, adresse vérifiée, liaison jamais silencieuse, second facteur des recruteurs, revérification, suppression ici et chez Clerk (avec file d'attente), webhook signé/non signé/rejoué, réconciliation et garde-fou, purge des comptes non liés, consentements |
| Autorisation | `tests/test_v2_authorization.py` | Matrice générée à partir de l'OpenAPI : chaque opération doit avoir une politique ; anonyme ou jeton invalide → 401, sans finalisation → 403, sans second facteur → 403, mauvais rôle → 403, autre organisation → 404 |
| Worker | `tests/test_v2_worker.py` | Purges de rétention |
| Frontend | `src/test/auth.test.tsx`, `src/test/secondFactor.test.tsx` | Formulaires Clerk sous nos titres, finalisation, jeton porteur sans cookie ni CSRF, suppression avec revérification, second facteur, lien de revendication, textes Clerk complétés en français et en arabe |
| E2E | `e2e/auth-smoke.mjs` | Mode test de Clerk : candidat FR et recruteur EN, inscription dans le formulaire Clerk (code 424242), finalisation, enrôlement TOTP dans `<UserProfile>`, revérification, connexion, déconnexion, suppression ici et chez Clerk ; CSP sans violation ; démo sans compte |

Les tests qui utilisent la base demandent `TEST_DATABASE_URL`, qui doit pointer vers une base **jetable** : les fixtures la migrent et la vident.
- Sans cette variable, ils sont ignorés en local.
- En CI, `REQUIRE_DATABASE_TESTS=1` interdit qu'ils soient ignorés.
- `compose.test.yaml` fournit un service `test-db` en tmpfs, distinct de `postgres_data`.

```bash
# Base de test jetable (aucun volume nommé), puis tests backend
docker run -d --rm --name tf-test-pg -p 127.0.0.1:55432:5432 -e POSTGRES_DB=talentflow_test \
  -e POSTGRES_USER=talentflow_test -e POSTGRES_PASSWORD=test-only-local postgres:17.11-bookworm
cd backend && TEST_DATABASE_URL=postgresql+psycopg://talentflow_test:test-only-local@127.0.0.1:55432/talentflow_test \
  .venv/Scripts/python.exe -m pytest -p no:cacheprovider -q

# E2E comptes (stack démarrée avec compose.e2e.yaml ; la clé secrète Clerk vient de .env, jamais affichée)
docker build -t talentflow-ai-browser-test:local frontend/e2e
docker run --rm --ipc=host --add-host=host.docker.internal:host-gateway --env-file .env talentflow-ai-browser-test:local node auth-smoke.mjs
```
