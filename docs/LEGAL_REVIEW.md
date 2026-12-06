# Revue juridique à mener — TalentFlow AI v1 (phase 11)

> **Statut : rien de ce qui suit n'est validé juridiquement.** Ce document n'est pas un avis juridique.
> Il liste les points précis qu'un·e juriste (droit marocain, loi 09-08) doit examiner avant toute mise en
> production avec des données réelles, et indique pour chacun ce qui est déjà prêt dans le code.
> Tant que ces points ne sont pas tranchés par écrit, toute instance reste une **démonstration** (données
> fictives ou utilisateurs invités, avertissement visible), conformément à l'arbitrage A1 de
> [V1_DESIGN.md](V1_DESIGN.md).

Documents à transmettre au ou à la juriste :
- [V1_DESIGN.md](V1_DESIGN.md) : §5 (conformité), §6 (sécurité), §11 (décisions) ;
- les projets de conformité dans [compliance/](compliance/) : [AIPD](compliance/AIPD.md), [registre des traitements](compliance/REGISTRE.md), [éléments du dossier CNDP](compliance/CNDP_DOSSIER.md) ;
- les textes affichés dans l'application, en français, anglais et arabe :
  - `frontend/src/i18n/{fr,en,ar}.ts`, clés `legal.*`, `onboarding.terms`, `recruiter.ranking.*`, `candidate.coverage.notice`, `candidate.recommendations.notice` et `recruiter.import.attestation` ;
  - les e-mails dans `backend/app/auth/mailer.py` (le préavis d'inactivité ; les e-mails d'inscription et de connexion sont ceux de Clerk) ;
  - l'[ADR 0001](adr/0001-clerk-identity.md) : l'identité confiée à Clerk, prestataire établi aux États-Unis (points J-37 à J-41).

Chaque point porte un identifiant (`J-…`) à reprendre dans la réponse écrite. Pour chacun, la colonne « Prêt dans le code » dit ce qui existe déjà : ce n'est pas une affirmation de conformité.

---

## 1. Qualification du traitement et rôles (loi 09-08)

| # | Question précise | Prêt dans le code |
|---|---|---|
| J-1 | **Responsable du traitement.** Qui l'est pour les comptes candidats, pour les données des organisations et pour les CV **importés** par un recruteur ? L'exploitant de TalentFlow est-il responsable, co-responsable avec l'organisation, ou sous-traitant de celle-ci ? | Chaque donnée a un seul propriétaire en base (compte candidat ou organisation). Les organisations sont isolées par la RLS PostgreSQL (migration 0007). |
| J-2 | **Base légale de chaque finalité.** Le service rendu au candidat (`processing`) relève-t-il du consentement ou de l'exécution d'un contrat ? Les finalités suivantes relèvent-elles du consentement, et ce consentement est-il valablement recueilli ? `recruiter_visibility`, `notifications`, `marketing`, `model_assistance` (par envoi). | Consentements séparés, versionnés (`policy_version`), datés, retirables avec effet immédiat, jamais pré-cochés. Leur historique est visible dans « Mon espace ». |
| J-3 | **CV importés sans compte (arbitrage A2).** Quelle base légale fonde l'import ? L'attestation du recruteur, horodatée et journalisée, suffit-elle à prouver l'information préalable de l'article 9 ? Texte exact : « Les candidats ont été informés du traitement de leur CV. » Faut-il imposer un modèle d'information au recruteur ? | Attestation obligatoire (422 sans elle) et journalisée. Suppression automatique 90 jours après l'import. Lien de revendication à usage unique, qui permet de corriger ou de supprimer. |
| J-4 | **Données sensibles (article 21).** Un CV peut en contenir : photo, santé, religion, nationalité, situation familiale. La comparaison ne les utilise jamais : elle repose sur une projection « qualification seule ». Leur seule conservation, chiffrée, dans le CV impose-t-elle une **autorisation** de la CNDP plutôt qu'une déclaration ? Faut-il des mesures supplémentaires, comme un avertissement avant le dépôt ou un masquage ? | Projection « qualification seule » pour toute comparaison. CV chiffrés (AES-256-GCM, une clé par version). PDF original désactivé par défaut. |
| J-5 | **Décision automatisée (article 11).** Le classement trie, sans pourcentage, par critères documentés. Il n'entraîne aucune action : ni rejet, ni acceptation, ni e-mail. Est-ce un « traitement automatisé destiné à définir le profil ou à évaluer certains aspects de la personnalité » ? Les garanties en place suffisent-elles ? Elles sont détaillées au §5. | Aucune action liée au rang. Anonymat par défaut. Levée d'anonymat motivée et journalisée. Mentions permanentes. Preuves exactes pour chaque chiffre. |

## 2. Déclaration ou autorisation CNDP

| # | Question précise | Prêt dans le code |
|---|---|---|
| J-6 | **Régime applicable** : simple déclaration préalable, ou autorisation préalable ? Les motifs possibles d'autorisation sont les données sensibles (J-4), le profilage (J-5) et les CV de tiers (J-3). | [CNDP_DOSSIER.md](compliance/CNDP_DOSSIER.md) rassemble les réponses techniques : finalités, catégories, destinataires, durées, mesures de sécurité, absence de transfert. |
| J-7 | **Cadre de référence CNDP pour le recrutement** : existe-t-il des délibérations, normes ou formulaires simplifiés qui s'appliquent au recrutement et à la gestion RH ? Faut-il un dossier par organisation cliente ou un seul dossier pour la plateforme ? | — (à identifier par le ou la juriste) |
| J-8 | **Identité de l'exploitant** : raison sociale, représentant, adresse, contact pour l'exercice des droits. Désigner un correspondant à la protection des données est-il requis ou recommandé ? | Champs laissés vides dans [CNDP_DOSSIER.md](compliance/CNDP_DOSSIER.md) et dans la politique de confidentialité. |
| J-9 | **Hébergement et transferts (articles 43 et 44)** : la v1 tourne en local. Un hébergement hors du Maroc, ou un fournisseur SMTP étranger, serait-il un transfert à autoriser ? Le fournisseur LLM optionnel (`model_assistance`, désactivé par défaut, consentement par envoi) en est-il un ? **Depuis l'ADR 0001, l'identité est traitée par Clerk aux États-Unis : voir J-37.** | Aucun appel externe sans configuration `LLM_*` **et** consentement par requête. Pas de fournisseur d'e-mail externe pour nos messages (Mailpit en local). |

## 3. Conditions d'utilisation (CGU)

Le texte actuel (`legal.terms`, cinq sections, fr/en/ar) est un **brouillon de démonstration**. Points à rédiger ou valider :

| # | Point |
|---|---|
| J-10 | Identité de l'exploitant, objet du service, caractère de démonstration tant que J-1 à J-9 ne sont pas tranchés. |
| J-11 | Clause de marché : la restriction au Maroc (A1) et le fait que le service ne soit pas proposé dans l'UE. Une mention suffit-elle, ou faut-il un contrôle technique ? Aucun blocage géographique n'est implémenté. |
| J-12 | Obligations du recruteur : information préalable des candidats importés (J-3), interdiction de critères discriminatoires dans les offres, confidentialité des profils, aucune décision fondée sur le seul classement, usage du second facteur. |
| J-13 | Responsabilité, suspension et fermeture de compte, âge minimum, droit applicable (marocain) et juridiction compétente. |
| J-14 | Versionnement et acceptation : le consentement `processing` enregistre la version de la politique. Comment notifier une nouvelle version et recueillir une nouvelle acceptation ? |
| J-15 | **Version arabe** : la traduction arabe des CGU et de la politique est complète, en arabe standard moderne. Quelle version fait foi ? La traduction doit-elle être relue par un traducteur juridique ? |

## 4. Politique de confidentialité

Le texte actuel (`legal.privacy`, quatre sections, fr/en/ar) est un **brouillon**. Points à rédiger ou valider :

| # | Point | Prêt dans le code |
|---|---|---|
| J-16 | Mentions obligatoires de l'article 9 : identité du responsable, finalités, destinataires, caractère obligatoire ou facultatif des réponses, droits et modalités d'exercice, transferts. | Textes à compléter avec J-1, J-2 et J-8. |
| J-17 | **Durées de conservation** : faire valider chacune d'elles et son point de départ. En particulier, aucune durée n'est fixée pour les **comptes recruteurs inactifs** : faut-il en fixer une ? | Purges automatiques testées avec une horloge simulée. Compte candidat : préavis par e-mail au 11ᵉ mois d'inactivité, puis suppression complète à 12 mois et au moins 30 jours après ce préavis, jamais sans lui. Offre clôturée : 6 mois. CV importé : 90 jours. Rapport PDF : 30 jours. Notification : 90 jours. Journal d'audit : 12 mois. Sessions : 7 jours. Sauvegardes : 35 jours ([BACKUP_RUNBOOK.md](BACKUP_RUNBOOK.md)). |
| J-18 | **Droits des personnes** : un délai de réponse doit être fixé. Pour les demandes reçues hors de l'application, il faut une procédure et une preuve d'identité. Un canal de contact est à créer : il n'existe pas aujourd'hui. Il faut aussi mentionner le droit de saisir la CNDP. | Export JSON (accès). Revue et correction du profil (rectification). Retrait des consentements et retrait d'une offre (opposition). Suppression complète immédiate, y compris par le lien de revendication pour un CV importé. |
| J-19 | **Cookies et stockage du navigateur** : depuis l'ADR 0001, les cookies et le stockage de session sont ceux de Clerk (session, appareil connu), posés par son SDK ; aucun traceur de notre part. La langue et le thème ne sont écrits dans `localStorage` que sur un choix explicite. La protection anti-robots de Clerk (Cloudflare Turnstile) lit des signaux du navigateur. Une information suffit-elle, ou faut-il une bannière ? | Aucun traceur de notre part, aucun CDN pour notre code (clerk-js est servi depuis notre origine), polices auto-hébergées. |
| J-20 | **Journal d'audit** : il contient l'acteur pseudonymisé (HMAC à clé secrète), l'action et l'heure, jamais d'e-mail ni de contenu. Ces entrées sont-elles des données personnelles pseudonymisées ou des données anonymes ? Conserver `account.deleted` pendant 12 mois après une suppression est-il justifié ? | Journal en ajout seul : déclencheur PostgreSQL, et le rôle applicatif n'a ni `UPDATE` ni `DELETE`. |
| J-21 | **Sauvegardes** : un compte supprimé reste présent jusqu'à 35 jours dans les sauvegardes chiffrées. Ses CV y sont illisibles, puisque leurs clés de données sont détruites à la suppression. Faut-il le mentionner ? | Chiffrement de flux AES-256-GCM avec une clé distincte de la clé de données. Restauration testée. |

## 5. Mentions sur le classement et la comparaison

Textes affichés en permanence. Ils sont traduits à l'identique en anglais et en arabe. Il faut valider leur suffisance au regard de J-5 et de l'obligation de transparence :

| # | Où | Texte (français) |
|---|---|---|
| J-22 | Classement recruteur (`recruiter.ranking.notice`) | « Classement par couverture documentaire. Il n'évalue pas la compétence réelle. La décision appartient au recruteur. » |
| J-23 | Classement recruteur (`recruiter.ranking.noAction`) | « Aucune action automatique : ni rejet, ni acceptation, ni e-mail aux candidats. » |
| J-24 | Classement recruteur (`recruiter.ranking.sortKey`, `group`) | « Tri : requis documentés, puis souhaités documentés, puis le moins d'éléments à interpréter. Aucun score. » / « Même couverture · ordre d'arrivée, non significatif » |
| J-25 | Couverture candidat (`candidate.coverage.notice`) | « Couverture documentaire par votre CV confirmé (version n). Ce n'est pas une évaluation de votre compétence : « non documenté » ne veut pas dire « incompétent ». » |
| J-26 | Recommandations (`candidate.recommendations.notice`) | « Couverture documentaire, pas une évaluation : aucun score ni pourcentage. Le tri compte les critères que chaque offre laisse non couverts […] » |
| J-27 | Pipeline (`recruiter.pipeline.notice`) et comparaison (`recruiter.compare.notice`) | « Chaque déplacement est une action humaine explicite, journalisée […] » / « Comparaison côte à côte, sans gagnant : aucun profil n'est mis en avant. » |
| J-28 | Levée d'anonymat : motifs proposés | « Entretien planifié », « Vérification des références », « Demande du candidat », « Autre » (note libre). Ces motifs sont-ils adaptés ? Faut-il informer le candidat d'une levée ? Elle est aujourd'hui journalisée, mais il n'est pas prévenu. |
| J-29 | Risque de discrimination indirecte | Même sans critère protégé, le classement peut reproduire des biais d'écriture des CV (langue, style, longueur). Faut-il un suivi périodique agrégé, sans attribut protégé, comme le propose §10 de [V1_DESIGN.md](V1_DESIGN.md) ? |

## 6. E-mails et notifications

| # | Point |
|---|---|
| J-30 | Contenu des e-mails transactionnels (vérification, réinitialisation, tentative d'inscription sur une adresse existante, **préavis d'inactivité**) en fr/en/ar. Un préavis de 30 jours par un seul e-mail suffit-il avant la suppression ? |
| J-31 | Prospection (`marketing`) : consentement préalable, jamais pré-coché. Le libellé « Recevoir des nouvelles du produit (facultatif) » est-il conforme ? |
| J-32 | Notifications dans l'application, avec un consentement distinct et sans e-mail. Ce consentement est-il nécessaire, ou relève-t-il du service ? |

## 7. Sécurité et incidents

| # | Point | Prêt dans le code |
|---|---|---|
| J-33 | Les mesures de sécurité de l'article 23 sont-elles suffisantes au regard de la sensibilité des CV ? | Chiffrement des CV. RLS PostgreSQL. Second facteur obligatoire pour les recruteurs (voir la limite J-39). Jetons de session courts vérifiés localement, aucun cookie comme preuve d'identité. CSP stricte côté scripts. Limites de débit. Journal d'audit. Sauvegardes chiffrées. `pip-audit`, `npm audit` et `gitleaks` en CI. |
| J-34 | **Violation de données** : faut-il notifier la CNDP et les personnes ? Dans quels délais ? Quelle est la procédure interne ? Aucune n'est rédigée aujourd'hui. Y a-t-il des obligations au titre de la loi 05-20 sur la cybersécurité ? | Le journal d'audit et les sauvegardes permettent de reconstituer les faits. |
| J-35 | **Perte du second facteur** : un recruteur qui a perdu son appareil et ses codes de secours ne peut plus se connecter. Il faut définir la procédure de vérification d'identité avant que l'opérateur ne retire le facteur dans le tableau de bord de Clerk. | Codes de secours de Clerk, à usage unique. Aucune réinitialisation en libre-service de notre part. |
| J-36 | **Test d'intrusion externe** : faut-il un engagement contractuel, des règles d'engagement ou une autorisation écrite ? | Périmètre préparé : [compliance/PENTEST_SCOPE.md](compliance/PENTEST_SCOPE.md). |

## 8. Identité confiée à Clerk (ADR 0001)

| # | Point | Prêt dans le code |
|---|---|---|
| J-37 | **Transfert vers les États-Unis (articles 43 et 44).** Clerk, Inc. héberge les données d'identité aux États-Unis (Google Cloud, Cloudflare), sans choix de région ; son contrat de sous-traitance (DPA) permet le traitement partout où Clerk et ses sous-traitants opèrent. Le transfert demande-t-il une autorisation de la CNDP, ou une autre base (consentement exprès, garanties contractuelles) ? Quels documents réunir : DPA signé, liste des sous-traitants, description du transfert ? **Risque accepté par l'exploitant pour la démonstration (2026-12-06)**, à trancher avant toute donnée réelle. | La politique de confidentialité (fr, en, ar) nomme Clerk, les données traitées et le transfert. Clerk ne reçoit jamais de CV, d'offre, de rôle, de consentement ni de résultat : seuls l'identifiant Clerk et l'adresse vérifiée sont liés à nos données. Repli possible : un fournisseur d'identité auto-hébergé (Keycloak, Ory) au Maroc. |
| J-38 | **Fournisseurs de connexion** : Google, ainsi que GitHub et LinkedIn tant qu'ils sont activés dans le tableau de bord, deviennent destinataires de la connexion pour qui les choisit. Faut-il les nommer comme tels, et les limiter à Google ? | Activables ou désactivables dans le tableau de bord sans changement de code ; la politique les nomme. |
| J-39 | **Second facteur des recruteurs en production** : la MFA de Clerk demande une offre payante. Tant qu'elle n'est pas souscrite, `REQUIRE_RECRUITER_MFA=false` lève la règle D11 sur une instance de production. Cette limite, documentée, est-elle acceptable pour une démonstration en ligne ? | Règle active par défaut, en développement et en test : application d'authentification enrôlée **et** second facteur vérifié dans la session. |
| J-40 | **`style-src 'unsafe-inline'`** : les composants de Clerk injectent leurs styles, ce qui affaiblit la CSP des pages (pas celle des scripts). **Risque accepté par l'exploitant (2026-12-06).** | Scripts sans `'unsafe-inline'` ; CSP de l'API inchangée ; Clerk prévoit de retirer cette exigence. |
| J-41 | **Effacement chez Clerk** : la suppression d'un compte efface tout chez nous, puis l'utilisateur Clerk ; si Clerk est injoignable, son identifiant attend dans une file. Une suppression faite chez Clerk efface le compte chez nous au plus tard à la réconciliation quotidienne (ou par le webhook une fois déployé). Ces délais sont-ils acceptables au regard du droit à l'effacement ? | Effacement local immédiat ; file `clerk_deletions` relancée chaque heure ; réconciliation quotidienne avec garde-fou contre une suppression massive. |

---

## Ce qui reste exclu tant que la revue n'est pas faite

- Toute donnée réelle : seules des données fictives sont utilisées en démonstration, ou celles d'utilisateurs invités explicitement.
- Toute instance publique sans l'avertissement « Version de démonstration ».
- Toute ouverture hors du Maroc. Une ouverture à l'UE demanderait un nouvel avis (RGPD et AI Act) et une révision de [V1_DESIGN.md](V1_DESIGN.md).

Le critère d'acceptation « validation juridique obtenue » de la phase 11 n'est **pas atteint**. Il le sera avec une réponse écrite à chaque point J-1 à J-41.
