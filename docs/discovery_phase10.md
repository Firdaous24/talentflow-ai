# Phase 10 — Découverte, recommandations, notifications (v0.12.0)

Cinquième phase de la plateforme v1 ([V1_DESIGN.md](V1_DESIGN.md), §2.3, §7.2 et §9).

- **Candidat·e** : les **recommandations** listent les offres ouvertes et publiques, avec la couverture documentaire de son CV confirmé. Elles sont triées selon ce que chaque offre laisse **non couvert**, pour ne pas favoriser les offres longues, et chaque offre s'affiche avec ses chiffres et ses preuves.
- **Recruteur** : la **découverte** montre, pour une offre ouverte et publique, les candidat·es inscrit·es qui ont activé « Visibilité auprès des recruteurs ». Les profils sont anonymes et triés de la même façon. Un profil n'entre dans le pipeline que par une action explicite.
- **Tout le monde** : des **notifications dans l'application**, seulement après un accord explicite et révocable. Aucun e-mail.

La démo `/api/v1` reste publique et sans compte.

## Règles non négociables et leur mise en œuvre

| Règle | Où | Vérifiée par |
|---|---|---|
| Une recommandation repose sur la **même couverture documentaire** et s'affiche avec ses **chiffres et ses preuves**. Jamais de « match à X % ». | `storage/discovery.py` garde une ligne `offer_coverages` par paire offre publique / candidat·e. Le worker la calcule avec `compare_job`, sur la projection limitée aux qualifications. Chaque compte est un lien vers les preuves filtrées. Le détail montre chaque critère côte à côte, puis les écarts. | API (comptes identiques à ceux de la découverte, preuves et offsets exacts), vitest, E2E |
| **Tri des recommandations** (décision du 2026-12-01) : entre offres, les totaux diffèrent ; compter les critères documentés favoriserait les offres longues. | `services/ranking.GapKey` : requis non couverts (total − documentés) croissant, puis souhaités non couverts croissant, puis éléments « à interpréter » croissant ; ex æquo groupés en ordre de publication, « non significatif ». Aucun rapport ni pourcentage. La découverte côté recruteur garde la clé du classement de la phase 8 (même offre, mêmes totaux). | Propriétés du tri (400 jeux générés ; 300 jeux où l'on ajoute à chaque offre des critères documentés, sans changer l'ordre), API (1/1 passe avant 2/3 ; ex æquo), vitest, E2E |
| Un·e candidat·e n'apparaît dans les **recherches d'un recruteur** que s'il ou elle a donné le consentement « visible par les recruteurs », et y reste **anonyme par défaut**. | `discoverable()` applique à chaque requête la règle unique `matching.visible_profile()`, sans la recopier. Le libellé « Profil D-n » n'est attribué qu'au premier affichage, si bien que les numéros ne trahissent personne d'autre. Le contrat n'a aucun champ d'identité. L'identité ne se lève qu'après l'ajout au pipeline, par le mécanisme existant (motif, audit). | API (profil sans consentement absent ; retrait immédiat de la liste, des preuves et de l'ajout ; retour quand le consentement est rendu), matrice d'autorisation, vitest, E2E |
| **Aucune notification automatique** au candidat sans **opt-in explicite et révocable**. | Nouvelle finalité de consentement `notifications` : versionnée, datée, journalisée, jamais pré-cochée. `storage/notifications.notify()` est le seul point de création ; il vérifie l'accord dans la même transaction. Une offre n'est annoncée qu'une fois, et seulement si elle a été publiée après l'accord. Le retrait arrête tout immédiatement. | API (rien sans accord, retrait immédiat, une seule annonce même après un recalcul), vitest, E2E |
| Les **e-mails**, si le document en prévoit, passent par Mailpit et chaque envoi est journalisé. | Pour la phase 10, le document ne prévoit que des **notifications dans l'application**. Aucune de ces fonctions n'envoie d'e-mail. | API (la boîte d'envoi ne contient que les e-mails de vérification), E2E (compteur Mailpit inchangé du début à la fin) |
| **Aucune action automatique**. | Ajouter un profil découvert au pipeline est une requête explicite, profil par profil, journalisée `discovery.added` avec le seul identifiant de la correspondance. Pas de seuil, pas de « top N », pas d'ajout groupé. Le profil entre dans la première étape sans événement, comme les autres sources. | API, vitest, E2E |
| Le **retrait** d'un·e candidat·e est respecté. | Qui se retire d'une offre (candidature ou ajout par l'organisation) n'est plus proposé·e par la découverte de cette offre, sauf s'il ou elle y postule de nouveau. | API |
| **CV chiffrés**. | Les comparaisons des couvertures sont scellées avec la clé de la version du CV ; seuls les comptes sont en clair. Une notification ne contient que des références ; son texte est relu à l'affichage. | API (aucun texte de CV en clair dans `offer_coverages`) |
| **Isolation** (404). | Les 10 nouvelles opérations sont dans la matrice. La découverte d'une autre organisation et la notification d'un autre compte répondent 404, comme un identifiant inconnu. | `test_v2_authorization.py` |

## Parcours

**Candidat·e**
1. **Recommandations** (nouvel onglet). Chaque offre publique affiche « x/y requis · a/b souhaités · n à interpréter ».
   - Les ex æquo sont groupés, en ordre de publication, signalé « non significatif ».
   - L'ordre : d'abord le moins de critères requis non couverts, puis le moins de souhaités non couverts, puis le moins d'éléments à interpréter.
   - Une mention permanente rappelle que ce n'est pas une évaluation, et que le tri compte ce que chaque offre laisse non couvert pour ne pas favoriser les offres longues.
   - Tant qu'aucune version du CV n'est confirmée, la page renvoie vers « Mon CV ». Si une version plus récente attend sa confirmation, la page le signale.
2. **Détail d'une recommandation**. Le texte de l'offre, la couverture critère par critère (filtrée sur le compte cliqué), les écarts, et la candidature : « Postuler à cette offre », ou l'état actuel avec « Me retirer de cette offre ».
3. **Notifications** (cloche dans l'en-tête, avec le nombre de non lues). L'interrupteur d'accord, puis la liste : marquer comme lue, supprimer, tout marquer, tout supprimer. L'accord figure aussi dans le panneau « Consentements ».

**Recruteur**
1. **Découvrir des profils** (nouvel onglet de l'offre). Les profils anonymes, triés comme le classement, avec la mention permanente. Sur une offre privée ou fermée, la page explique qu'il faut l'ouvrir et la publier.
2. **Preuves d'un profil découvert**, puis « Ajouter au pipeline de l'offre » : le profil devient « Candidat·e A-n » dans la première étape, avec la source « Découverte ».
3. **Notifications** : les nouvelles candidatures sur les offres de l'organisation, anonymes. Elles n'apparaissent que tant que la personne reste visible.

## API ajoutée (`/api/v2`)

| Route | Rôle |
|---|---|
| `GET /me/recommendations` | Offres publiques triées par la couverture du CV confirmé, groupes d'ex æquo, offres en cours de calcul |
| `GET /me/recommendations/{job}` | Couverture critère par critère, écarts et état de la candidature (409 `cv_missing`, `cv_review_required` ou `coverage_pending`) |
| `GET /orgs/{org}/jobs/{job}/discovery` | Profils visibles pour une offre ouverte et publique (409 `offer_not_public` sinon) |
| `GET /orgs/{org}/discovery/{coverage}` · `POST …/add` | Preuves anonymes d'un profil ; ajout explicite au pipeline (201, audité) |
| `GET /me/notifications` · `POST /me/notifications/read-all` · `DELETE /me/notifications` | Notifications du compte, accord actif ou non ; tout marquer comme lu ; tout supprimer |
| `POST /me/notifications/{id}/read` · `DELETE /me/notifications/{id}` | Une notification du compte (404 pour celle d'un autre) |
| `PUT /me/consents/notifications` | Route existante, nouvelle finalité, ouverte à tous les rôles |

Migration `0005`, réversible :
- tables `offer_coverages`, `discovery_opt_outs` et `notifications` ;
- `job_offers.published_at`, renseignée pour les offres déjà ouvertes et publiques ;
- nouvelles valeurs `discovery` pour `matches.source` et `notifications` pour `consents.purpose`.

Le `downgrade` supprime ce que l'ancien schéma ne peut pas contenir : les correspondances ajoutées par découverte et les consentements `notifications`.

Le worker tient les couvertures à jour à chaque passage. Il crée les lignes manquantes, recalcule celles dont le CV ou les critères ont changé, et supprime celles d'offres qui ne sont plus publiques. Il annonce, une seule fois, une offre nouvellement publiée. Sa passe de rétention supprime les notifications 90 jours après leur création.

## Écarts et choix

| Point du document | Livré | Raison |
|---|---|---|
| Recommandations « triées par la même clé lexicographique » (§7.2) | Tri sur les critères **non couverts** : requis, puis souhaités, puis « à interpréter », croissants | Décision du 2026-12-01 : entre offres différentes, les totaux diffèrent, et la clé du §3.3 favoriserait les offres longues (2/3 passerait devant 1/1). Aucun pourcentage ; l'affichage « x/y requis · a/b souhaités · n à interpréter » est inchangé. La découverte garde la clé du §3.3. |
| Découverte « des profils opt-in » | Limitée aux offres **ouvertes et publiques** de l'organisation | Un·e candidat·e voit dans ses recommandations toutes les offres pour lesquelles un recruteur peut le ou la découvrir, avec exactement les mêmes chiffres. Aucune recherche sur une offre qu'il ou elle ne verrait pas. |
| Visibilité : opt-in **et** consentement à être proposé·e (§2.3) | Une seule finalité, `recruiter_visibility`, comme en phase 8 | Ce consentement couvre déjà le fait d'être proposé·e ; un second interrupteur serait redondant. |
| « Notifications in-app » | Trois types : nouvelle offre publique et ajout par une organisation (candidat·e) ; nouvelle candidature (recruteur) | Le même accord `notifications` vaut pour tous les rôles. Aucune notification n'est liée à un rang, et aucune n'est envoyée par e-mail. |
| Rétention des notifications | 90 jours après leur création | Le §5.4 ne la fixe pas ; durée courte pour des données éphémères. |
| Calcul des couvertures | Pour chaque candidat·e au CV confirmé (finalité `processing`), lisible par lui ou elle seul·e | Un recruteur ne lit une ligne que sous la règle de visibilité. Le consentement donné rend un profil découvrable sans attendre de calcul, et son retrait le cache aussitôt. |
| Version du CV | La dernière version **confirmée** | Comme les candidatures de la phase 8. L'écran signale une version plus récente à confirmer. |
| Cloche des notifications | Rafraîchie à chaque navigation | Pas de requêtes périodiques, rien d'écrit dans le navigateur. |

## Limites connues

- Les recommandations ne sont pas paginées ; c'est suffisant pour la démo.
- Chaque e-mail envoyé (vérification, mot de passe, tentative d'inscription sur une adresse existante) est désormais journalisé : une entrée `email.sent` avec le type de modèle et l'heure, le destinataire pseudonymisé, jamais l'adresse ni le contenu.

## Tests

| Niveau | Fichier | Contenu |
|---|---|---|
| Unitaire | `tests/test_recommendation_order.py` | Propriétés du tri sur des offres générées : clé lexicographique stricte sur les critères non couverts, ex æquo en ordre de publication, ajouter des critères documentés à une offre ne change rien (pas de prime à la longueur), 1/1 avant 2/3, 0/1 et 9/10 à égalité sur les requis (aucune proportion), indépendance de l'ordre d'entrée |
| API | `tests/test_v2_discovery.py` | Recommandations (ordre, ex æquo, comptes, preuves et offsets exacts, écarts, offres privées absentes, fermeture immédiate), états du CV et suivi de la dernière version confirmée, découverte limitée aux candidat·es visibles et anonyme, retrait et rétablissement immédiats, offre non publique, chiffrement, ajout explicite audité, entrée dans la première étape sans événement, retrait du candidat et nouvelle candidature, aucun e-mail |
| API | `tests/test_v2_notifications.py` | Rien sans accord et aucun e-mail ; une seule annonce pour les offres publiées après l'accord, avec les comptes de la recommandation ; lecture, suppression, offre retirée ; retrait immédiat de l'accord ; notification de candidature visible seulement tant que la personne l'est ; ajout par une organisation ; export ; rétention à 90 jours ; suppression du compte ; accord ouvert à tous les rôles |
| Migration | `tests/test_v2_migrations.py` | Date de publication des offres publiques existantes ; retour à `0004` avec suppression des lignes de phase 10, puis refus de la nouvelle finalité |
| Autorisation | `tests/test_v2_authorization.py` | Les 10 nouvelles opérations classées ; isolation de la découverte (404) et des notifications d'un autre compte (404) |
| Frontend | `src/test/discovery.test.tsx` | Ordre de l'API respecté, comptes et liens de preuve, mention ; CV à confirmer ; détail filtré, écarts, candidature et consentement requis ; accord de notifications, liste, lecture, suppression, cloche ; panneau des consentements ; découverte anonyme, preuves, ajout explicite, offre non publique |
| E2E | `e2e/discovery-smoke.mjs` | Recruteur et trois candidat·es fictifs. Recommandations dans l'ordre des critères non couverts (1/1 avant 2/3), preuves filtrées ; une seule notification (offre publiée après l'accord) ; découverte des deux profils visibles seulement, anonyme ; retrait et retour immédiats ; ajout explicite vers « À examiner » avec la source « Découverte » ; notification de l'ajout pour la personne qui a donné son accord, rien pour l'autre ; aucun e-mail (Mailpit) ; retrait de l'accord sans nouvelle notification ; suppression des comptes |
