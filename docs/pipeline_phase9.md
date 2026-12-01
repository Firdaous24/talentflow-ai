# Phase 9 — Pipeline, comparaison, rapports (v0.11.0)

Quatrième phase de la plateforme v1 ([V1_DESIGN.md](V1_DESIGN.md), §4.3, §7.3 et §9). Sur chaque offre, un recruteur :
- suit les candidatures dans un **pipeline Kanban** aux étapes configurables, au glisser-déposer **ou au clavier** ;
- compare **deux profils côte à côte**, sans gagnant ;
- exporte le **rapport de preuves en PDF**, rendu par le worker ;
- lance une **revue guidée LangGraph** par correspondance, qui attend son accusé explicite et survit à un redémarrage.

La démo `/api/v1` reste publique et sans compte ; ses workflows LangGraph restent en mémoire, comme avant.

## Règles non négociables et leur mise en œuvre

| Règle | Où | Vérifiée par |
|---|---|---|
| Un **déplacement** entre colonnes est toujours une **action humaine explicite**, journalisée avec **l'auteur et l'heure** | `PATCH …/matches/{id}/stage` exige l'étape vue par la personne (`from_stage_id`) : sans elle, rien ne bouge (409 `stage_conflict`). Chaque déplacement écrit une ligne `pipeline_events` (auteur, heure, libellés des deux étapes à ce moment-là) et une entrée d'audit `pipeline.moved` (acteur pseudonymisé, identifiants d'étapes seulement). | API (historique, audit, conflit, étape inchangée, étape d'une autre organisation), vitest, E2E (historique relu après rechargement) |
| L'**entrée** dans le pipeline n'est pas un déplacement | Une correspondance créée entre dans la première étape, sans événement ni auteur. La migration fait de même pour les correspondances existantes. | API, test de migration |
| La colonne « **Décision** » ne déclenche **aucun e-mail ni aucune action** vers le candidat | Aucune route n'agit sur une étape : pas de statut, pas de message, pas d'e-mail, quel que soit le nom de l'étape. La vue du candidat ne montre aucune étape. Une mention le rappelle dans la colonne et au-dessus du tableau. | API (boîte d'envoi inchangée, candidature sans étape), vitest, E2E (compteur Mailpit inchangé après les déplacements) |
| Le glisser-déposer a une **alternative au clavier** complète | Chaque carte a un bouton de menu « Déplacer vers… ». Le menu s'ouvre au clic ou avec ↓. ↑/↓, Début et Fin naviguent, Entrée déplace, Échap ferme sans rien changer. Le focus suit la carte dans sa nouvelle colonne et une zone `role="status"` annonce le déplacement. | vitest, E2E (déplacement au clavier seul) |
| Étapes **configurables** et historique | Quatre étapes par défaut, traduites (« À examiner », « Présélection », « Entretien », « Décision »). On peut ajouter, renommer, réordonner et supprimer une étape : 12 au plus, 1 au moins. Une étape qui contient une candidature visible ne se supprime pas : personne n'est déplacé automatiquement. | API, vitest, E2E |
| La **comparaison** de deux profils **ne désigne pas de gagnant** | Le contrat n'a aucun champ de score, de rang ni de gagnant, et l'inversion A/B ne fait qu'échanger les colonnes. Dans l'interface, les profils sont proposés par alias, jamais dans l'ordre du classement, et rien n'est mis en avant. | API (contrat, symétrie), vitest, E2E |
| Le **PDF** reproduit les **extraits et offsets exacts** et reste **anonyme par défaut** | `services/report_pdf.py` : texte échappé, citations en `pre-wrap` et à chasse fixe (sans ligatures), « car. a–b » en points de code, mention de classement, statut de revue. Il contient l'identité (le nom seul) seulement si elle avait été révélée avant la demande, et jamais dans les métadonnées. | unitaires (texte extrait et comparé), API, E2E (PDF téléchargé, texte relu via les tables ToUnicode des polices) |
| L'interrupt et la reprise du **graphe survivent à un redémarrage** | `agents/durable.py` exporte, après chaque exécution, les checkpoints du fil LangGraph (sans pickle), scellés dans `workflow_runs`. La requête suivante, même dans un nouveau processus, les réimporte et reprend avec `Command(resume=...)` depuis le vrai `interrupt()`. | unitaires (export JSON, nouveau saver, reprise), API (état reconstruit depuis la base seule, nouveau client) |
| Revue humaine obligatoire, invalidée par tout changement | La reprise exige `acknowledged: true`, enregistré avec son auteur et son heure (`workflow.acknowledged`). Un changement des critères ou de version de CV rend la revue `stale` : elle ne reprend plus. | API, vitest, E2E |
| **CV chiffrés** | Le PDF et l'état de la revue (qui contiennent des extraits) sont scellés avec la clé de la version du CV. Supprimer la version les rend illisibles et les supprime en cascade. | API (aucun texte en clair en base) |
| **Isolation entre organisations** (404) | Chaque nouvelle route est classée dans la matrice. Chaque ressource (étape, correspondance, rapport, revue) est testée via l'autre organisation, via la sienne et avec un identifiant inconnu. | `test_v2_authorization.py` |

## Parcours recruteur

1. **Pipeline** (onglet de l'offre). Toutes les candidatures visibles y sont, anonymes, avec leurs comptes « x/y requis · a/b souhaités · n à interpréter ».
   - Dans une colonne, les cartes suivent leur heure d'arrivée dans l'étape, jamais le classement. Cet ordre est signalé « non significatif ».
   - Le bouton « Historique » de chaque carte liste ses déplacements : auteur, heure, étape de départ et d'arrivée.
   - Le lien « Voir les preuves » ouvre le tiroir de preuves de la carte.
2. **Étapes du pipeline** : panneau repliable sous le tableau, commun à toutes les offres de l'organisation.
3. **Comparer deux profils** (onglet) : deux listes par alias, puis un tableau critère par critère, avec l'extrait de l'offre et les extraits de chaque CV.
4. **Tiroir de preuves**, deux outils ajoutés :
   - **Rapport de preuves (PDF)** : la demande est mise en file. Le worker rend le PDF, puis un lien de téléchargement apparaît. Le rapport est conservé 30 jours.
   - **Revue guidée (LangGraph)** : les sept étapes du graphe de la démo s'arrêtent sur « Revue humaine ». La case « J'ai examiné les preuves de chaque critère » est obligatoire avant « Accuser réception et terminer ». L'accusé apparaît ensuite dans le statut de revue des rapports suivants.

## API ajoutée (`/api/v2/orgs/{org}`)

| Route | Rôle |
|---|---|
| `GET/POST /pipeline-stages` · `PATCH/DELETE /pipeline-stages/{stage}` | Étapes de l'organisation (ordre, nom, suppression d'une étape vide) |
| `GET /jobs/{job}/pipeline` | Kanban de l'offre : colonnes et cartes anonymes |
| `PATCH /matches/{match}/stage` · `GET /matches/{match}/history` | Déplacement explicite (étape vue → étape cible), historique |
| `GET /jobs/{job}/compare?a=&b=` | Deux correspondances de l'offre, côte à côte |
| `POST/GET /matches/{match}/reports` · `GET /reports/{report}` · `GET /reports/{report}/pdf` | Rapport PDF : demande (202), suivi, téléchargement (`no-store`, audité) |
| `GET/POST /matches/{match}/workflow` · `POST …/workflow/resume` · `POST …/workflow/cancel` | Revue LangGraph persistée : état, lancement, accusé, annulation |

Migration `0004` (réversible) :
- tables `pipeline_stages`, `pipeline_events`, `evidence_reports` (file du worker) et `workflow_runs` ;
- `matches.pipeline_stage_id` et `stage_changed_at`.

Chaque organisation existante reçoit les quatre étapes par défaut, et chaque correspondance existante entre dans la première. Le `downgrade` supprime les nouvelles tables et colonnes.

Le worker rend les rapports en file (`FOR UPDATE SKIP LOCKED`, trois tentatives). Sa passe de rétention supprime les rapports 30 jours après leur demande (§5.4).

## Écarts assumés

| Point du document | Livré | Raison |
|---|---|---|
| PDF avec WeasyPrint (décision D9) | **PyMuPDF** (`Story`, HTML et CSS), polices sous-ensemblées | Aucune dépendance nouvelle : PyMuPDF analyse déjà les CV. WeasyPrint exige Pango et GTK, donc une installation système (le runtime GTK sous Windows) qui n'était pas autorisée. Le principe reste le même : du HTML et du CSS rendus dans le worker. |
| Checkpointer Postgres (`langgraph-checkpoint-postgres`) | Saver LangGraph standard ; ses checkpoints sont exportés après chaque exécution et scellés dans `workflow_runs` | L'état contient des extraits de CV : il doit être chiffré, et ses tables doivent passer par Alembic. Aucune dépendance nouvelle. Contrepartie : la sauvegarde a lieu à la fin de chaque exécution (lancement jusqu'à l'interrupt, puis reprise jusqu'au rapport), pas après chaque nœud. Un arrêt brutal pendant une exécution ramène au dernier état enregistré. |
| Écran « Organisation » (membres, étapes, rétention, journal) | Réglage des étapes dans la page Pipeline | Les invitations de membres restent reportées (pas de fournisseur d'e-mail, D8). |
| Graphe animé de la page AI Agents dans le tiroir | Liste accessible des sept étapes, avec leur statut réel | Même trace, issue du graphe lui-même. L'animation reste propre à la démo. |
| Routes `/api/v2/compare` et `/reports/{id}.pdf` | `/orgs/{org}/jobs/{job}/compare` et `/orgs/{org}/reports/{id}/pdf` | Toujours sous l'organisation : même contrôle d'adhésion, même 404. |
| Note libre à chaque déplacement | Non conservée | Évite du texte libre sur les candidats : l'auteur et l'heure suffisent à l'historique. |
| Candidature masquée (consentement retiré) dans une étape supprimée | Rattachée sans événement à la première étape restante | La personne n'apparaît nulle part pour le recruteur. Elle réapparaît dans cette étape si le consentement est rendu. Ce n'est ni un déplacement ni une décision. |

## Limites de débit configurables (outillage)

Chaque limite en mémoire se règle par `RATE_LIMIT_<NOM>` (par exemple `10/3600`), sans changer les valeurs par défaut. Seul l'override `compose.e2e.yaml` relève les inscriptions et les connexions par client, pour enchaîner les E2E sans redémarrer `backend` ; un test vérifie que la configuration Compose par défaut n'en définit aucune. Détails : [accounts_phase6.md](accounts_phase6.md).

## Tests

| Niveau | Fichier | Contenu |
|---|---|---|
| Unitaire | `tests/test_report_pdf.py` | Texte du PDF extrait et comparé : citations et offsets exacts, accents et ponctuation typographique, anonymat, métadonnées sans identité, échappement, aucun score dans les deux langues |
| Unitaire | `tests/test_durable_checkpoints.py` | Export JSON d'un fil interrompu, import dans un nouveau saver, reprise jusqu'à la fin ; isolation des fils ; statuts des étapes issus de la trace |
| API | `tests/test_v2_pipeline.py` | Étapes par défaut, entrée sans événement, déplacements avec auteur et heure, audit, conflits, « Décision » sans e-mail ni trace côté candidat, configuration des étapes (12 au plus, 1 au moins, suppression d'une étape vide seulement), retrait du consentement |
| API | `tests/test_v2_evidence_tools.py` | Comparaison sans gagnant et symétrique, rapport rendu par le worker (exact, anonyme, nommé après une levée, scellé, échec explicite si la comparaison change, expiration à 30 jours), revue persistée : vrai interrupt reconstruit depuis la base, reprise par un nouveau client, accusé enregistré, revue périmée, annulation |
| Migration | `tests/test_v2_migrations.py` | Étapes par défaut créées pour une organisation existante, correspondance existante placée sans événement, retour à `0003` |
| Autorisation | `tests/test_v2_authorization.py` | Les 16 nouvelles opérations classées ; isolation sur chaque étape, rapport et revue |
| Frontend | `src/test/pipeline.test.tsx` | Colonnes et cartes anonymes, mention, déplacement au clavier avec annonce et focus, glisser-déposer et conflit, historique, comparaison par alias sans gagnant, rapport et revue guidée |
| E2E | `e2e/pipeline-smoke.mjs` | Import de 4 PDF générés, déplacement à la souris et au clavier, aucun e-mail (Mailpit), historique après rechargement, étapes, comparaison, revue accusée, PDF téléchargé et inspecté (en-tête, titre, texte via ToUnicode : mention, comptes, offsets, anonymat), nettoyage du compte |
