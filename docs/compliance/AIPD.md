# Analyse d'impact relative à la protection des données (AIPD) — projet

> **Projet technique, non validé juridiquement.** L'analyse de risques ci-dessous est celle de l'équipe
> technique. Le niveau de risque résiduel et l'acceptabilité du traitement doivent être arrêtés par
> l'exploitant après la revue juridique ([LEGAL_REVIEW.md](../LEGAL_REVIEW.md)).

## 1. Description

TalentFlow AI aide au recrutement en mesurant la **couverture documentaire** des critères d'une offre par un CV : quels critères le CV documente, avec l'extrait exact comme preuve. Il ne calcule ni score, ni pourcentage, ni recommandation d'embauche. Toute décision reste humaine.

Traitements : voir le [registre](REGISTRE.md) (T1 à T13).

Volumes visés par la v1 : une démonstration, puis quelques organisations marocaines. Imports par lots de 200 CV au plus.

## 2. Nécessité et proportionnalité

| Principe | Mesure en place |
|---|---|
| Minimisation | La comparaison ne lit qu'une projection « qualification seule » : jamais l'identité, le contact, l'employeur, le lieu, les dates, la photo ni une caractéristique protégée. Le PDF original n'est pas conservé par défaut. |
| Finalités séparées | Cinq consentements distincts, versionnés et retirables avec effet immédiat. |
| Exactitude | Revue humaine obligatoire du profil extrait **et** des critères de l'offre avant toute comparaison. Toute modification invalide les résultats. |
| Durées | Purges automatiques du §5.4 de [V1_DESIGN.md](../V1_DESIGN.md), testées avec une horloge simulée. |
| Droits | Export JSON, correction, retrait, suppression complète (crypto-effacement des clés de données). CV importé : lien de revendication. |
| Transparence | Mentions permanentes sous le classement, la couverture et les recommandations (J-22 à J-27). Preuves pour chaque chiffre. |

## 3. Risques pour les personnes

Échelle : 1 négligeable · 2 limitée · 3 importante · 4 maximale.

| Risque | Source | Vraisemblance avant / après | Gravité | Mesures | Résiduel |
|---|---|---|---|---|---|
| **Accès illégitime à des CV** | Fuite de base, compte recruteur compromis, erreur d'isolation | 3 / 1 | 4 | Chiffrement par enveloppe, clé maître hors base. RLS PostgreSQL : sans contexte, une requête ne voit rien, et l'appartenance est vérifiée par la base. Second facteur obligatoire pour les recruteurs (application d'authentification chez Clerk, vérifiée dans la session). Matrice d'autorisation générée. Jetons de session courts vérifiés localement, aucun cookie comme preuve d'identité, CSP stricte côté scripts. | Limité, à confirmer par le test d'intrusion |
| **Discrimination ou décision automatisée** | Le classement influence le recruteur ; biais d'écriture des CV | 3 / 2 | 3 | Aucun score. Tri lexicographique sur des critères revus. Anonymat par défaut. Aucune action liée au rang. Levée d'anonymat motivée et journalisée. Mentions permanentes. | **Important** : dépend des usages ; suivi agrégé proposé (J-29) |
| **Traitement de données sensibles** | Contenu libre des CV | 3 / 2 | 3 | Jamais utilisées pour comparer. Chiffrées. Original non conservé par défaut. | À trancher (J-4) |
| **CV importés sans information** | Attestation inexacte du recruteur | 2 / 2 | 3 | Attestation obligatoire et journalisée. Suppression à 90 jours. Lien de revendication et de suppression. | À trancher (J-3) |
| **Conservation excessive** | Comptes oubliés, offres closes | 3 / 1 | 2 | Préavis à 11 mois et suppression à 12 mois. Offres closes supprimées à 6 mois. Purges journalisées (`retention.purged`). | Faible ; comptes recruteurs inactifs non couverts (J-17) |
| **Perte de données** | Panne, erreur d'exploitation | 2 / 1 | 3 | Sauvegardes chiffrées quotidiennes (procédure), restauration testée automatiquement (pytest) et manuellement (exercice). | Faible |
| **Transfert hors Maroc** | Identité chez Clerk (États-Unis), LLM externe, hébergeur | 3 / 2 | 3 | Clerk ne reçoit que l'identité (adresse, nom saisi, profil du fournisseur de connexion choisi, second facteur, métadonnées de session), jamais un CV ni un résultat. Aucun appel LLM sans configuration **et** consentement par requête. Hébergement local en v1. | **À trancher** : transfert de l'identité vers les États-Unis, risque accepté pour la démonstration (J-37) |
| **Interception** | Réseau | 2 / 1 | 3 | Boucle locale en v1. En production : TLS et HSTS à configurer au niveau du proxy ([BACKUP_RUNBOOK.md](../BACKUP_RUNBOOK.md), §Production). | À vérifier au déploiement |

## 4. Plan d'action avant toute donnée réelle

1. Revue juridique J-1 à J-36 et dossier CNDP ([CNDP_DOSSIER.md](CNDP_DOSSIER.md)).
2. Test d'intrusion externe ([PENTEST_SCOPE.md](PENTEST_SCOPE.md)) : aucun constat critique ou élevé ouvert.
3. Procédure de violation de données (J-34) et de perte du second facteur (J-35).
4. Hébergement de production : TLS, HSTS, sauvegardes hors site, rotation des clés.
5. Revue de cette AIPD après le premier trimestre d'usage réel.
