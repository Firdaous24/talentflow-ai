# TalentFlow AI — guide pour agents

Assistant de recrutement local-first fondé sur les preuves documentaires, la revue humaine et la traçabilité.
React 19 / TypeScript / Vite → FastAPI / Pydantic → services déterministes (PyMuPDF, analyse d'offre FR/EN,
comparaison par preuves) + orchestration LangGraph locale avec interrupt/resume (Phase 5). Dernier jalon : `v1.0.0-rc.1` (pré-version : fonctionnellement complète, non validée juridiquement, sans test d'intrusion).
Plateforme v1 en cours ([docs/V1_DESIGN.md](docs/V1_DESIGN.md), décisions §11) : la phase 6 (`v0.8.0`) rend
**PostgreSQL obligatoire** (SQLAlchemy 2 + Alembic) et ajoute les comptes à rôle sous `/api/v2` ([docs/accounts_phase6.md](docs/accounts_phase6.md)) ;
la phase 7 (`v0.9.0`) ajoute l'espace candidat : CV versionnés **chiffrés**, offres, couverture et écarts
([docs/candidate_space_phase7.md](docs/candidate_space_phase7.md)) ; la phase 8 (`v0.10.0`) ajoute l'espace
recruteur : import en masse attesté, file Postgres traitée par le worker, **classement anonyme lexicographique**, levée d'anonymat
motivée ([docs/recruiter_space_phase8.md](docs/recruiter_space_phase8.md)) ; la phase 9 (`v0.11.0`) ajoute le
**pipeline Kanban** (déplacements explicites et journalisés, alternative clavier), la comparaison de deux profils, le **rapport PDF**
rendu par le worker et la revue LangGraph **persistée** par correspondance ([docs/pipeline_phase9.md](docs/pipeline_phase9.md)) ;
la phase 10 (`v0.12.0`) ajoute les **recommandations** (offres publiques triées par critères non couverts,
avec chiffres et preuves), la **découverte anonyme** des candidat·es qui ont activé la visibilité et les **notifications dans
l'application**, sur accord explicite et sans e-mail ([docs/discovery_phase10.md](docs/discovery_phase10.md)) ; la phase 11 (`v1.0.0-rc.1`) ajoute l'**arabe RTL**, le **second facteur obligatoire des recruteurs**, la **rétention automatisée**, la **RLS
PostgreSQL**, la CSP stricte, la CI de sécurité et les **sauvegardes chiffrées** ([docs/security_compliance_phase11.md](docs/security_compliance_phase11.md)).
Rien n'est validé juridiquement : points à trancher dans [docs/LEGAL_REVIEW.md](docs/LEGAL_REVIEW.md).
`/api/v1` reste la démo publique, sans compte.

## Commandes validées sous Windows (Git Bash)

Node.js est installé dans `C:\Program Files\nodejs` ; si `node` est introuvable dans une session déjà ouverte,
préfixer avec `export PATH="/c/Program Files/nodejs:$PATH" &&`. Enchaîner les commandes dépendantes avec `&&`.

### Backend (Python 3.11, venv `backend/.venv`)
- Tests : `cd backend && PYTHONDONTWRITEBYTECODE=1 .venv/Scripts/python.exe -m pytest -p no:cacheprovider -q`
  (référence phase 11 : **1224 passés** avec `TEST_DATABASE_URL` et les outils PostgreSQL ; sans base, 760 passent et les 464 tests sur base sont ignorés).
  La restauration réelle (`tests/test_backup.py`) demande `pg_dump`/`pg_restore` 17 : en local, `BACKUP_TEST_PG_TOOLS="docker exec -i tf-test-pg"`
  et `BACKUP_TEST_PG_URL=postgresql://talentflow_test:test-only-local@localhost:5432` (obligatoire en CI : `REQUIRE_BACKUP_TESTS=1`).
  `TEST_DATABASE_URL` doit viser une base **jetable** (les fixtures font `downgrade base` puis `TRUNCATE`) : jamais la base Compose.
  Exemple : `docker run -d --rm --name tf-test-pg -p 127.0.0.1:55432:5432 -e POSTGRES_DB=talentflow_test -e POSTGRES_USER=talentflow_test -e POSTGRES_PASSWORD=test-only-local postgres:17.11-bookworm`
- Migrations : `.venv/Scripts/python.exe -m alembic upgrade head` (URL via `DATABASE_URL` ou `POSTGRES_*`) ; toute migration est réversible
  et vérifiée en CI (`upgrade` → `downgrade base` → `upgrade` → `alembic check`).
- Un fichier : `... -m pytest -p no:cacheprovider -q tests/test_jobs.py`
- Serveur local : `cd backend && .venv/Scripts/python.exe -m uvicorn app.main:app --reload --port 8000`
- Lint : `.venv/Scripts/python.exe -m ruff check app tests migrations *.py` (config `backend/ruff.toml`, outils dev dans
  `requirements-dev.txt`). Pas de reformatage massif : corriger, ou ignorer de façon ciblée et justifiée.
- Pas de vérification de types Python (mypy non configuré).

### Frontend (`frontend/`)
- Installation : `npm ci` (le `node_modules` doit être installé avec le Node Windows, pas dans Docker)
- Tests : `npx vitest run` (référence : **139 passés**, 17 fichiers ; délai `asyncUtilTimeout` de 5 s pour les pages chargées à la demande, `src/test/setup.ts`). Node local = **22 LTS** (winget `OpenJS.NodeJS.22`), comme l'image Docker.
  **Lancer depuis un chemin en `C:` majuscule** (`cd "C:/Users/MSI/Desktop/talentflow-ai/frontend"`) : si le dossier courant s'écrit `c:`
  en minuscule (terminal VS Code), vitest charge deux instances et échoue au chargement (« failed to find the current suite »),
  quelle que soit la version de Node. En cas de doute, l'image Docker fait référence : `docker build --target test -t talentflow-ai-frontend-test:local frontend && docker run --rm talentflow-ai-frontend-test:local npx vitest run`.
- Types : `npx tsc --noEmit` (0 erreur attendue, mode strict)
- Build : `npm run build`
- Lint : `npm run lint` (ESLint flat config, typescript-eslint, règles react-hooks classiques ; 0 erreur attendue).
- CSS logique (RTL) : `node scripts/logical-css.mjs --check` ; sans `--check`, convertit les propriétés physiques (`margin-left`…) en propriétés logiques.

### Docker
- Valider : `docker compose config --quiet` (ne jamais afficher la config complète : mots de passe résolus)
- Démarrer : `docker compose up -d --build --wait` (db, migrate, backend, worker, mailpit, frontend). `.env` est **requis**
  (`POSTGRES_*`, `TALENTFLOW_SECRET_KEY` et `TALENTFLOW_DATA_KEY` générés, `SESSION_COOKIE_SECURE=false` en HTTP local) ; ne jamais le lire ni l'afficher.
  Pour ajouter des clés sans toucher `.env` : `--env-file .env --env-file <fichier hors dépôt>`.
  Puis `curl http://127.0.0.1:8000/api/v1/health`, http://localhost:5173 (démo), /welcome (accueil public), http://localhost:8025 (Mailpit).
  Les ports 127.0.0.1:8000, :5173 et :8025 doivent être libres. Le volume `postgres_data` ne doit jamais être supprimé.
- Tests backend conteneur : `docker compose -f docker-compose.yml -f compose.test.yaml run --rm backend` (base `test-db` en tmpfs, distincte de `postgres_data`)
- Tests frontend conteneur : `docker build --target test -t talentflow-ai-frontend-test:local frontend && docker run --rm talentflow-ai-frontend-test:local npm test`
- E2E Chromium (17 scripts, dont `demo-smoke.mjs`, `auth-smoke.mjs`, `candidate-smoke.mjs`, `recruiter-smoke.mjs`, `pipeline-smoke.mjs`, `discovery-smoke.mjs`,
  `rtl-smoke.mjs` (arabe RTL) et `a11y-smoke.mjs` (axe-core, WCAG 2.2 A/AA, tous les écrans en fr/ar, clair et sombre), aidés de `mfa.mjs` (TOTP des recruteurs)
  et `platform.mjs` (comptes fictifs via l'API),
  qui attendent le worker) : voir `docs/agent_workflow_testing.md` (certains scripts exigent un montage `/fixtures` du dossier
  `backend/tests/fixtures` ; `comparison-workflow-smoke.mjs` avec `-e NATIVE_MOUSE=1`). `auth-smoke.mjs`, `pipeline-smoke.mjs` et `discovery-smoke.mjs` lisent Mailpit ;
  `pipeline-smoke.mjs` relit le texte du PDF téléchargé (tables ToUnicode, zlib de Node, sans dépendance).
  Captures : `screenshots-phase6.mjs` (écrans publics), `screenshots-phase7.mjs` (espace candidat), `screenshots-phase8.mjs`
  (espace recruteur), `screenshots-phase9.mjs` (pipeline, comparaison, revue, rapport), `screenshots-phase10.mjs` (recommandations,
  découverte, notifications) et `screenshots-phase11.mjs` (20 captures en arabe) avec `-v <dossier>:/out`. Les E2E et captures suppriment les comptes fictifs qu'ils créent.
  Glisser-déposer Playwright : viser une cible visible sans défilement (`targetPosition`), sinon Chromium prend la carte sous le pointeur après le défilement.
  L'inscription est limitée à 10 par heure et par client (en mémoire). Pour enchaîner les scripts, démarrer `backend` avec l'override
  dédié : `docker compose -f docker-compose.yml -f compose.e2e.yaml up -d --wait backend`, puis revenir aux valeurs par défaut avec
  `docker compose up -d --wait backend`. Les limites se règlent par `RATE_LIMIT_<NOM>` (ex. `10/3600`) : jamais dans `docker-compose.yml`.
  Sous Git Bash, préfixer `MSYS_NO_PATHCONV=1` dès qu'un argument est un chemin Linux (`-v …:/out`, `--build-arg LOCK_FILE=/dev/null`).
- **Interdit sans accord explicite** : `docker compose down --volumes`, tout `prune`, toute suppression de volume.

### Sauvegardes
- `ops/backup.sh <dossier>` et `ops/restore-drill.sh <fichier.tfbak>` (clé `TALENTFLOW_BACKUP_KEY` dans l'environnement de l'appelant, jamais dans `.env`) ;
  l'exercice restaure dans une base temporaire `talentflow_restore_drill`, jamais dans la base active. Procédure : [docs/BACKUP_RUNBOOK.md](docs/BACKUP_RUNBOOK.md).

### Mise à jour des dépendances (manuelle, rien n'est automatisé)
- Politique (`.github/dependabot.yml`) : aucune montée majeure ; Python 3.11 et Node 22 épinglés dans les images ; FastAPI (0.x) sans
  montée mineure ; mineures et correctifs groupés par écosystème, une fois par mois. Une PR Dependabot ne se fusionne pas telle quelle :
  elle ne met pas à jour `backend/requirements.lock` et peut séparer des paquets couplés (`react`/`react-dom`).
- **Une seule branche** (`chore/deps-…`) depuis `main` pour toutes les montées retenues.
- Backend : changer les épingles de `requirements.txt`, puis régénérer le verrou **dans l'image de base exacte** du `backend/Dockerfile`
  (même digest). Retirer des contraintes les seuls paquets montés (et ceux qu'ils épinglent, ex. `pydantic_core`), **garder toutes les
  autres contraintes**, résoudre puis reporter seulement les lignes changées dans `requirements.lock` (l'ensemble des paquets doit rester
  identique). Jamais de `pip freeze` du venv Windows. Exemple, avec l'image du `FROM` actuel (à reporter ici à chaque montée de l'image) :
  `MSYS_NO_PATHCONV=1 docker run --rm -v <dossier>:/lock python:3.11.18-slim-bookworm@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1 sh -c
  "python -m pip install --only-binary=:all: -r /lock/requirements.txt -c /lock/constraints.txt && python -m pip check && python -m pip freeze > /lock/freeze.txt"`.
  Aligner ensuite le venv local sur les mêmes versions.
- Frontend : `npm install --save-exact <paquet>@<version>` (paquets couplés ensemble) ; vérifier que `package-lock.json` ne change que
  pour eux ; `npm audit --audit-level=high`.
- **Tests complets** avant de pousser : ruff, pytest (avec `TEST_DATABASE_URL` et la restauration réelle), ESLint, tsc, vitest, build,
  pile reconstruite avec `compose.e2e.yaml` et les 17 E2E. Une montée qui casse est retirée, avec la raison dans le commit.
- PR, CI verte, fusion avec un commit de fusion ; les PR Dependabot remplacées sont fermées en renvoyant vers elle.

## CI
- `.github/workflows/ci.yml` (push sur toute branche et PR sur `main`) : backend (service Postgres jetable, ruff, migrations
  réversibles, pytest avec `REQUIRE_DATABASE_TESTS=1`, install contrainte par `requirements.lock`), frontend (Node 22 : lint, tsc, vitest, build), compose (`config --quiet` avec un `.env`
  généré depuis `.env.example`), security (`pip-audit` sur le verrou, `npm audit --audit-level=high`, `gitleaks` sur tout l'historique ;
  faux positifs ignorés par empreinte dans `.gitleaksignore`, jamais un vrai secret). Aucun secret, aucun déploiement. Suivi : `gh run list` / `gh run watch`.

## Sécurité réseau
- Toutes les routes `/api/v1` et `/api/v2` refusent un `Host`/`Origin` non local (403 `local_requests_only`) et limitent le
  corps JSON à 1 MiB ; l'upload CV reste à 5 MiB, les workflows agents à 512 KiB. Hôtes supplémentaires : `TALENTFLOW_ALLOWED_HOSTS` uniquement.
- `/api/v2` : session par cookie `HttpOnly` (`__Host-`/`Secure` par défaut), CSRF obligatoire sur toute méthode non sûre (403 `csrf_failed`),
  second facteur obligatoire pour les recruteurs (403 `mfa_required` sur toute route de données tant qu'il n'est pas confirmé pour la session),
  401 sans session, 403 `forbidden_role`, 404 pour une autre organisation ou la ressource d'un autre candidat. Toute nouvelle route doit être classée dans la matrice
  `backend/tests/test_v2_authorization.py` (sinon le test échoue). Les tests utilisent
  `TestClient(app, base_url="http://localhost")` : ne jamais réintroduire `testserver` dans les hôtes autorisés.

## Design system (frontend)
- Toutes les valeurs (couleurs, tailles, espacements, rayons, ombres, durées) viennent de `src/theme/tokens.css` ;
  aucune couleur en dur ailleurs. Polices via `@fontsource` uniquement, aucun CDN.
- `not_documented` est une absence neutre (gris, marqueur en pointillés), jamais rouge ; le rouge est réservé aux erreurs système.
- Ne jamais changer un nom accessible, label ou texte utilisé par les tests ; les E2E lisent les blockquotes de preuve
  (le passage surligné doit rester le seul texte de la citation) et les compteurs (valeur finale toujours dans le DOM).
- Respecter `prefers-reduced-motion` ; le stockage navigateur n'est écrit que sur action explicite (thème, langue).
- Pages publiques et espaces connectés (`src/public/`) : aucun texte en dur, tout passe par i18next (`src/i18n/fr.ts` par défaut,
  `en.ts` typé à l'identique) et les propriétés CSS logiques (RTL prévu). L'atelier démo reste en anglais : les E2E lisent ses libellés.
- L'atelier démo n'appelle jamais `/api/v2` (`AuthProvider` n'est monté que sous les chemins publics, cf. `isPublicPath`).

## Pièges connus
- `core.autocrlf=true` sur ce poste ; `.gitattributes` impose LF. Des fixtures sont figées par hash SHA-256 des
  octets bruts (`test_comparison_accuracy_corpus_is_frozen_and_independent`) : une copie en CRLF fait échouer ce
  test sans que le contenu commité soit en cause. Vérifier avec `git ls-files --eol`.
- **RLS (migration 0007)** : l'application bascule chaque connexion sur le rôle `talentflow_app` (`db/rls.py`) ; le contexte
  (`app.user_id`, `app.org_id`, `app.scope`) est posé par transaction. Une requête sans contexte ne voit rien. Toute nouvelle table doit être
  classée dans `tests/test_v2_rls.py` et recevoir sa politique dans une migration. Une étape inter-locataires passe par `rls.system_scope()`,
  explicite et commentée, jamais pour masquer un contexte manquant ; le worker est entièrement en portée système. Les tests qui créent
  leur propre moteur (`create_engine`) se connectent en superutilisateur et contournent la RLS.
- Les workflows LangGraph de la démo (`/api/v1`) vivent en mémoire du processus : un seul worker uvicorn, perte au redémarrage.
  Les revues par correspondance (`/api/v2`) sont persistées : checkpoints exportés après chaque exécution (`agents/durable.py`),
  scellés avec la clé de la version du CV dans `workflow_runs` (`storage/workflows.py`).
- Rapports PDF : rendus par PyMuPDF (`services/report_pdf.py`, pas de WeasyPrint) dans le worker ; citations en police à chasse fixe
  pour éviter les ligatures (le texte extrait doit égaler la source).
- `rowcount` d'un `INSERT … SELECT` (psycopg) : non fiable (-1) ; compter les lignes via `RETURNING` (cf. `discovery.sync`).
  L'horloge simulée de `run_once` purge aussi les sessions : se reconnecter dans le test après une rétention.
- Node local (22 LTS, Windows) et image Docker (`node:22-alpine`) ont la même version majeure ; en cas d'écart de comportement, la référence est Docker.

## Conventions
- Routes sous `/api/v1` ; schémas Pydantic hérités de `Schema` (`extra="forbid"`) ;
  erreurs au format `{"detail": {"code": ..., "message": ...}}`.
- Les preuves source gardent des offsets exacts en points de code Unicode (slicing Python).
- Logique métier déterministe dans `backend/app/services/` ; `backend/app/agents/` réutilise `compare_job`
  sans dupliquer ses règles.
- Toute modification de règle : test de régression + mise à jour des fixtures/évaluations concernées + doc dans `docs/`.
  Ne jamais ré-étiqueter une fixture figée pour faire passer un test.
- Git : Conventional Commits, une branche par chantier, tag par jalon (`vX.Y.Z`), pas de push sans accord.

## Garde-fous métier (non négociables)
- Aucun score, pourcentage, jauge ni numéro de rang. Statuts autorisés uniquement :
  `documented`, `not_documented`, `needs_review`. « Non documenté » ne signifie pas « incompétent ».
- Seul classement permis (V1_DESIGN §3.3, `app/services/ranking.py`) : tri **lexicographique strict** (requis documentés ↓,
  souhaités documentés ↓, « à interpréter » ↑), ex æquo groupés en ordre d'arrivée, **anonyme par défaut**, mention permanente
  sous la liste. La levée d'anonymat est volontaire, motivée et journalisée (jamais l'identité ni la note dans l'audit).
- Un candidat inscrit n'est visible d'un recruteur que tant que son consentement `recruiter_visibility` est actif :
  la règle vit dans `storage/matching.visible_profile()` et ne se recopie jamais.
- Recommandations et découverte (`storage/discovery.py`) : une seule couverture par offre publique et candidat·e, lue des deux côtés.
  Recommandations : tri sur les critères **non couverts** (`ranking.GapKey` : requis, puis souhaités, puis « à interpréter », croissants),
  pour ne pas favoriser les offres longues ; découverte : clé du classement (`CoverageKey`). Jamais une proportion. La découverte ne porte que sur les offres ouvertes et
  publiques, passe par `visible_profile()` et reste anonyme (« Profil D-n ») ; l'ajout au pipeline est explicite, profil par profil,
  et le retrait d'un·e candidat·e est respecté (`discovery_opt_outs`).
- Notifications : dans l'application seulement, jamais d'e-mail ; seul `storage/notifications.notify()` les crée, et seulement si le
  consentement `notifications` est actif. Aucune notification liée à un rang.
- Aucune décision ni recommandation automatique d'embauche ; aucune action liée au rang (rejet, acceptation, e-mail).
- Pipeline (`storage/pipeline.py`) : un déplacement entre étapes est toujours une action humaine explicite (étape vue → étape cible),
  journalisée avec l'auteur et l'heure (`pipeline_events` et audit). L'entrée dans la première étape n'est pas un déplacement.
  Aucune étape, « Décision » comprise, n'envoie d'e-mail ni n'agit envers le candidat ; une étape non vide ne se supprime pas.
  Le glisser-déposer garde toujours son alternative clavier (menu « Déplacer vers… »). Les cartes ne suivent jamais l'ordre du classement.
- Comparaison de deux profils : jamais de gagnant, de mise en avant ni de champ de score ; rapport PDF anonyme sauf levée préalable.
- Revue humaine obligatoire : comparaison et workflow bloqués tant que le profil CV **et** les critères de
  l'offre ne sont pas confirmés ; toute modification invalide les résultats et accusés précédents.
- Comparaison sur projection « qualification seule » : jamais identité, contact, employeur, lieu, dates,
  photo ni caractéristique protégée (âge, genre, nationalité, santé, situation familiale…).
- Aucun appel LLM ou API externe sans configuration explicite (`LLM_*`) **et** consentement par requête ;
  tracing tiers (LangSmith) désactivé.
- CV persistés **uniquement chiffrés** (AES-256-GCM, une clé de données par version, enveloppée par `TALENTFLOW_DATA_KEY`) ; PDF original
  désactivé par défaut (`CV_ORIGINAL_STORAGE`) ; jamais de contenu de CV en clair en base, sur disque, dans le navigateur, les logs ou l'audit.
  Tout code qui lit ou écrit un CV passe par `backend/app/storage/cv.py`.
- Marché v1 : Maroc uniquement (loi 09-08) ; toute instance en ligne est une démo avec avertissement visible. Rétention : V1_DESIGN §5.4,
  appliquée par `app/retention.py` (préavis à 11 mois, suppression à 12 mois et jamais moins de 30 jours après le préavis ; offres closes à 6 mois).
- Interface arabe : jamais de texte d'interface en dur ; contenu utilisateur isolé (`<bdi>`, `dir="auto"`), chiffres occidentaux (`intlLocale`),
  propriétés CSS logiques, icônes directionnelles seulement inversées. Les rapports PDF restent en `fr`/`en`.
- Journal d'audit : en ajout seul (déclencheur PostgreSQL ; le rôle applicatif n'a ni `UPDATE` ni `DELETE`, la purge passe par `audit_log_purge()`),
  acteur pseudonymisé, jamais d'e-mail, de mot de passe ni de contenu.
  Chaque e-mail envoyé passe par `auth.send_mail()` et laisse une entrée `email.sent` (modèle et heure seulement, destinataire pseudonymisé).

## Données et secrets
- Ne jamais lire, afficher ni commiter `.env`, clés, jetons ou CV réels. Aucun secret par défaut dans le code : tout passe par l'environnement. Fixtures : données fictives uniquement
  (domaines `example.*`).
- `.artifacts/` est ignoré : ne pas le commiter ni l'ouvrir sans raison.
- Exposition réseau : loopback uniquement ; `/api/v1` (démo) est sans authentification, `/api/v2` exige une session.
