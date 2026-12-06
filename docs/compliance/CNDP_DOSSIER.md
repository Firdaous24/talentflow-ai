# Éléments pour le dossier CNDP — projet

> **Projet technique, non validé juridiquement.** Ce document rassemble les réponses techniques qu'un
> dossier de déclaration (ou de demande d'autorisation) auprès de la CNDP demandera. Il ne dit pas quel
> régime s'applique : déclaration ou autorisation, voir J-4 à J-6 dans [LEGAL_REVIEW.md](../LEGAL_REVIEW.md).
> Les formulaires officiels en vigueur font foi. Les rubriques ci-dessous sont à reporter dans ces formulaires.

## Identification (à compléter par l'exploitant)

- Responsable du traitement : raison sociale, forme, RC, ICE, adresse, représentant légal.
- Contact pour l'exercice des droits : adresse e-mail et postale dédiées (à créer, J-18).
- Sous-traitants : hébergeur, fournisseur SMTP (aucun en v1, J-9).

## Dénomination et finalités

- Dénomination proposée : « TalentFlow AI : aide au recrutement fondée sur les preuves documentaires ».
- Finalité principale : permettre à des candidat·es de mesurer la couverture d'offres par leur CV, et à des recruteurs d'organiser des candidatures selon cette couverture, avec une décision toujours humaine.
- Finalités secondaires (consentements distincts) :
  - visibilité auprès des recruteurs ;
  - notifications dans l'application ;
  - nouvelles du produit ;
  - assistance par modèle externe, désactivée par défaut.

## Catégories de personnes et de données

Le détail par traitement est dans le [registre](REGISTRE.md). En résumé :
- **Candidat·es** : e-mail vérifié, identifiant Clerk, langue, consentements, CV (texte et profil, chiffrés), offres suivies, candidatures. Mot de passe, sessions et second facteur : chez Clerk (voir les transferts).
- **Candidat·es importé·es** : CV chiffré, lien avec l'offre et l'organisation.
- **Recruteurs** : e-mail vérifié, identifiant Clerk, langue, appartenance à une organisation, actions journalisées. Mot de passe, sessions et second facteur : chez Clerk.
- **Données sensibles** : non demandées, possibles dans un CV, jamais utilisées pour comparer, toujours chiffrées (J-4).

## Destinataires

- L'organisation du recrutement, pour les candidatures reçues, les imports et les profils découverts. La découverte ne concerne que les candidat·es qui ont activé leur visibilité, de façon anonyme par défaut.
- Aucun destinataire externe en v1. Le fournisseur LLM n'en devient un que sur configuration explicite et consentement par envoi.

## Durées de conservation

Elles sont fixées au §5.4 de [V1_DESIGN.md](../V1_DESIGN.md) et appliquées automatiquement par le worker :

| Donnée | Durée |
|---|---|
| Compte candidat inactif | 12 mois, avec un préavis par e-mail 30 jours avant |
| CV importé sans compte | 90 jours |
| Offre clôturée, avec tout ce qui s'y rattache | 6 mois |
| Rapport PDF | 30 jours |
| Notification | 90 jours |
| Journal d'audit | 12 mois |
| Sessions | 7 jours |
| Sauvegardes | 35 jours |

## Transferts à l'étranger

**Identité (ADR 0001)** : Clerk, Inc., sous-traitant établi aux États-Unis (hébergement Google Cloud et Cloudflare, sans choix de région), traite l'adresse e-mail, le nom saisi, le profil du fournisseur de connexion choisi (Google, GitHub ou LinkedIn), les secrets du second facteur et des métadonnées de session (adresse IP, appareil). Aucun CV, aucune offre, aucun rôle, aucun consentement ni résultat ne lui est transmis. Régime du transfert à trancher (J-37).

Pour le reste : hébergement local, Mailpit local. À réexaminer avant tout hébergement ou fournisseur hors du Maroc (J-9).

## Mesures de sécurité

Elles sont détaillées dans [security_compliance_phase11.md](../security_compliance_phase11.md) :
- **Chiffrement** : CV et secrets chiffrés en AES-256-GCM, une clé par version, enveloppée par une clé maître hors base.
- **Isolation** : sécurité au niveau des lignes de PostgreSQL entre organisations et candidat·es.
- **Accès** : identité chez Clerk ; second facteur obligatoire pour les recruteurs (application d'authentification enrôlée et vérifiée dans la session) ; limites de débit.
- **Sessions** : jeton de session Clerk d'une minute, vérifié localement à chaque requête ; aucun cookie comme preuve d'identité ; CSP stricte sans script en ligne.
- **Journal d'audit** : ajout seul, acteur pseudonymisé.
- **Sauvegardes** : chiffrées avec une clé distincte ; restauration testée.
- **CI** : analyse des dépendances (`pip-audit`, `npm audit`) et des secrets (`gitleaks`) à chaque modification.
- **Test d'intrusion externe** : préparé ([PENTEST_SCOPE.md](PENTEST_SCOPE.md)), pas encore réalisé.

## Droits des personnes

- **Accès** : export JSON depuis « Mon espace ».
- **Rectification** : revue du profil, nouvelle version de CV.
- **Opposition** : retrait de chaque consentement ; retrait d'une offre.
- **Suppression** : suppression complète immédiate depuis « Mon espace », ou par le lien reçu pour un CV importé.
- Il manque encore un délai de réponse et un canal de contact hors application (J-18).
