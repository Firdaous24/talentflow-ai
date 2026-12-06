# Phase 11 — Conformité, durcissement, arabe (v1.0.0-rc.1)

Sixième phase de la plateforme v1 ([V1_DESIGN.md](V1_DESIGN.md), §5, §6 et §9). Elle prépare tout ce qui est technique pour une v1 conforme. **Rien n'y est validé juridiquement** : la revue à mener est listée dans [LEGAL_REVIEW.md](LEGAL_REVIEW.md).

Deux critères d'acceptation de la phase restent ouverts, car ils ne dépendent pas du code :
- la validation juridique ;
- l'absence de constat critique ou élevé à un test d'intrusion externe.

C'est pourquoi la version est une **pré-version** (`1.0.0-rc.1`) et non `1.0.0`.

> **Depuis l'[ADR 0001](adr/0001-clerk-identity.md) (Clerk)** : le second facteur maison (TOTP, codes de récupération, routes `/auth/mfa/*`)
> est remplacé par celui de Clerk, et la CSP des pages s'ouvre à Clerk. Les lignes concernées ci-dessous sont mises à jour ; le reste de la phase est inchangé.

## Ce que livre la phase

| Sujet | Mise en œuvre | Vérifié par |
|---|---|---|
| **Arabe et RTL** | `src/i18n/ar.ts` : traduction complète en arabe standard moderne, typée clé par clé sur `fr.ts`, avec les six formes du pluriel. `<html lang="ar" dir="rtl">` est posé avant le premier rendu (`theme-init.js`) puis à chaque changement de langue. Les propriétés CSS sont logiques (`scripts/logical-css.mjs --check`). Les flèches et chevrons sont inversés ; le logo, les extraits de CV et d'offres ne le sont jamais. Les contenus utilisateur passent par `<bdi>` ou `dir="auto"`. Chiffres occidentaux (`ar-u-nu-latn`). Polices auto-hébergées IBM Plex Sans Arabic et Noto Naskh Arabic. L'atelier démo reste en anglais, de gauche à droite. E-mails en arabe pour les comptes `ar`. | vitest (`arabic.test.tsx`, `secondFactor.test.tsx`), E2E `rtl-smoke.mjs`, 20 captures |
| **Second facteur des recruteurs** (D11) | Depuis l'ADR 0001 : enrôlé et vérifié par Clerk (application d'authentification et codes de secours, dans `<UserProfile>` intégré). Le backend garde la règle : toute route de données répond 403 `mfa_required` tant que le recruteur n'a pas **une application d'authentification enrôlée** (API Backend de Clerk, réponse positive gardée 5 minutes) **et** un second facteur vérifié dans la session (`fva` du jeton). La double condition écarte le code e-mail que Clerk demande sur un nouveau navigateur, qui compte dans `fva`. Règle configurable (`REQUIRE_RECRUITER_MFA`, activée par défaut) : en production, la MFA de Clerk demande une offre payante (limite documentée). | `test_v2_identity.py`, matrice d'autorisation (chaque route, `mfa_required`) ; vitest ; E2E (enrôlement dans `<UserProfile>`, revérification, connexion avec le code) |
| **Rétention automatisée** (§5.4) | `app/retention.py`, appelé par la passe de rétention du worker. Compte candidat inactif : e-mail de préavis au 11ᵉ mois, puis suppression complète à 12 mois, au moins 30 jours après le préavis. Une nouvelle activité annule le préavis, et un compte n'est jamais supprimé sans lui. Offre clôturée depuis 6 mois : supprimée avec tout ce qui s'y rattache. Chaque passe qui a supprimé quelque chose laisse une entrée `retention.purged` qui ne contient que des comptes. La suppression complète est partagée avec `DELETE /me` (`storage/accounts.py`). | 10 tests avec horloge simulée, dont serveur SMTP indisponible et mois calendaires |
| **RLS PostgreSQL** | Migration `0007` : rôle `talentflow_app`, qui ne se connecte pas, ne contourne pas la RLS et ne possède aucune table. L'application y bascule à chaque connexion (`db/rls.py`). Seize tables sont protégées par des politiques. Le contexte est fixé par transaction (`set_config(..., true)`) : `app.user_id` après le contrôle de session, `app.org_id` après le contrôle d'appartenance. `app.org_id` ne fait que **restreindre** : l'appartenance est vérifiée par la base elle-même, donc une valeur falsifiée n'ouvre rien. Le worker et quelques étapes inter-locataires prévues par la conception passent par un `system_scope()` explicite : liens de revendication, notifications à un autre compte, suppression complète d'un compte, entrée d'une candidature dans le pipeline. Le journal d'audit est en ajout seul pour le rôle applicatif : la purge à 12 mois passe par `audit_log_purge()`. | `test_v2_rls.py` : **une requête sans contexte ne voit rien** ; un `app.org_id` falsifié n'ouvre rien ; écritures refusées ; le contexte ne survit pas à sa transaction ; chaque table est classée. Toute la suite tourne sous RLS. |
| **CSP stricte** | Pages : `script-src 'self'` plus la protection anti-robots de Clerk (`challenges.cloudflare.com`, `*.protect.clerk.com`) ; `connect-src` ajoute l'API Frontend de l'instance (déduite de la clé publiable au démarrage du conteneur) ; `img-src` ajoute `img.clerk.com` ; `style-src 'self' 'unsafe-inline'` depuis l'ADR 0001 (**risque accepté** : les composants de Clerk injectent leurs styles). clerk-js et son interface sont servis depuis notre origine, jamais depuis un CDN. Réponses de l'API (`/api/v2` et démo) : `default-src 'none'; frame-ancestors 'none'`, inchangé. | `test_v2_security.py`, écoute des violations CSP dans chaque E2E |
| **CI de sécurité** | Nouveau job : `pip-audit` sur le verrou Python, `npm audit --audit-level=high`, `gitleaks` sur tout l'historique (image épinglée par digest, résultats masqués, faux positifs ignorés par empreinte dans `.gitleaksignore`). Propositions Dependabot hebdomadaires. | CI |
| **Sauvegardes chiffrées** | `app/backup.py` : flux AES-256-GCM par blocs, clé `TALENTFLOW_BACKUP_KEY` distincte de la clé de données, dérivée par fichier. Toute modification, troncature ou réorganisation est détectée. Scripts `ops/backup.sh` et `ops/restore-drill.sh` ; procédure dans [BACKUP_RUNBOOK.md](BACKUP_RUNBOOK.md). | `test_backup.py` : format, plus une **vraie restauration** `pg_dump` → chiffrement → `pg_restore` dans une base neuve, où chaque CV est rouvert avec sa clé (obligatoire en CI) ; exercice sur la pile Compose |
| **Accessibilité** | axe-core (règles WCAG 2.2 A et AA) sur tous les écrans : publics, candidat, recruteur (second facteur compris) et démo, en français et en arabe, clair et sombre. | E2E `a11y-smoke.mjs` : 120 écrans, aucune violation |
| **Conformité (documents)** | Projets d'[AIPD](compliance/AIPD.md), de [registre](compliance/REGISTRE.md) et d'[éléments du dossier CNDP](compliance/CNDP_DOSSIER.md) ; [périmètre du test d'intrusion](compliance/PENTEST_SCOPE.md) ; [revue juridique](LEGAL_REVIEW.md) en 36 points. | — |

## API (`/api/v2`)

Les routes `/auth/mfa/{setup,enable,verify}` de la phase 11 sont retirées (ADR 0001). `GET /me/account` expose `mfa {required, verified}` ;
`users.locale` accepte `ar` ; les rapports PDF restent en `fr` ou `en`.

## Écarts et choix

- **Rapports PDF** : ils restent en français ou en anglais. L'interface arabe propose le français par défaut. Rendre un PDF en arabe demanderait la mise en forme bidirectionnelle dans PyMuPDF et des polices arabes embarquées : à réévaluer.
- **Enrôlement du second facteur** : dans la section sécurité de Clerk (`<UserProfile>`), QR code et clé compris, depuis l'ADR 0001.
- **Comptes recruteurs inactifs** : aucune durée n'est fixée par la conception, donc aucune purge (J-17).
- **RLS** : `users`, les consentements et le journal d'audit ne sont pas sous politique. Ils sont lus avant tout contexte et ne portent pas de données d'organisation. Le rôle applicatif ne peut qu'ajouter au journal. Depuis l'ADR 0001, `webhook_events` et `clerk_deletions` sont sous une politique « portée système seulement ».
- **Dépendances** : `react-router-dom` 7.18.7 et Tailwind 4.3.5, pour corriger des vulnérabilités élevées, dont `tar` en dépendance de développement. `certifi` et `opentelemetry-api` remontés dans le verrou Python.
- **Test vitest** : une requête a été adaptée, car le nom d'organisation est désormais isolé dans `<bdi>`. Le texte visible n'a pas changé.

## Limites connues

- Validation juridique et test d'intrusion : à obtenir ou à mener.
- Pas de bannière de cookies : seuls des cookies strictement nécessaires sont posés, ceux de la session Clerk depuis l'ADR 0001 (J-19, à revoir).
- Perte du second facteur sans code de secours : procédure à définir côté Clerk (tableau de bord : retrait du facteur), J-35.
- HSTS et TLS : à poser au niveau du proxy de production.

## Tests

Les chiffres sont relevés sur la branche `feat/v1-phase11` :
- backend : **1224 tests**, PostgreSQL et RLS compris, avec `TEST_DATABASE_URL` et les outils clients ; 760 sans base ;
- frontend : **139 tests** ;
- ruff, ESLint, TypeScript strict, `logical-css --check` ;
- migrations `upgrade` → `downgrade base` → `upgrade` → `alembic check` ;
- **17 parcours Chromium** sur la pile Compose reconstruite : les 15 existants, avec le second facteur, plus `rtl-smoke.mjs` et `a11y-smoke.mjs`.
