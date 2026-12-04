# Registre des traitements — projet (phase 11)

> **Projet technique, non validé juridiquement.** Ce document est rédigé à partir du code de la v1.
> Les cases « à compléter » relèvent de l'exploitant. Les qualifications (responsable, base légale) sont à
> trancher : voir [LEGAL_REVIEW.md](../LEGAL_REVIEW.md), points J-1 et J-2.

**Exploitant (responsable du traitement)** : à compléter (raison sociale, adresse, représentant, contact).
**Correspondant protection des données** : à compléter, ou « non désigné » (J-8).
**Hébergement** : local, Docker Compose. Aucun transfert hors du Maroc en v1 (J-9).

| # | Traitement | Finalité | Personnes | Données | Base légale (à valider) | Destinataires | Durée | Code |
|---|---|---|---|---|---|---|---|---|
| T1 | Comptes et authentification | Ouvrir et sécuriser un compte | Candidat·es, recruteurs | E-mail, mot de passe haché (argon2id), rôle, langue, sessions, second facteur des recruteurs (secret scellé, codes de récupération hachés) | Contrat ou consentement `processing` (J-2) | Personne d'autre | Compte candidat : 12 mois d'inactivité (préavis 30 jours) ; compte recruteur : à définir (J-17) ; sessions : 7 jours | `api/v2/auth.py`, `api/v2/mfa.py` |
| T2 | Consentements | Prouver les accords et leur retrait | Candidat·es, recruteurs | Finalité, version de politique, dates d'accord et de retrait | Obligation de preuve | Personne d'autre | Durée du compte | `api/v2/account.py` |
| T3 | CV des candidat·es inscrit·es | Profil structuré, couverture des offres suivies | Candidat·es | CV chiffré (texte extrait, profil analysé, profil revu ; PDF original désactivé par défaut) | Consentement `processing` (J-2) ; données sensibles possibles (J-4) | Organisations, seulement si `recruiter_visibility` est actif : qualifications seules, anonymes par défaut | Durée du compte ; suppression complète à la demande | `storage/cv.py` |
| T4 | CV importés par un recruteur | Classer les candidatures reçues hors plateforme | Candidat·es sans compte | CV chiffré, attestation d'information (horodatée, journalisée) | À déterminer (J-3) | L'organisation importatrice | 90 jours après l'import, sauf revendication | `storage/matching.py` |
| T5 | Offres et critères | Publier une offre, revoir ses critères | Recruteurs | Texte de l'offre, critères revus | Contrat | Candidat·es (offres publiques) | 6 mois après la clôture | `api/v2/recruiter.py`, `retention.py` |
| T6 | Couverture et classement | Trier par couverture documentaire, sans score | Candidat·es | Comptes « x/y requis · a/b souhaités · n à interpréter », comparaison scellée | À déterminer (J-5) | L'organisation, anonymement | Durée de l'offre ou de la candidature | `services/ranking.py`, `storage/discovery.py` |
| T7 | Pipeline, comparaison, rapports, revue | Suivre une candidature, décision humaine | Candidat·es | Étape, historique des déplacements (auteur et heure), rapports PDF scellés, état de revue scellé | Contrat ou intérêt légitime du recruteur (J-2) | L'organisation | Rapports : 30 jours ; le reste : durée de l'offre | `storage/pipeline.py`, `storage/reports.py` |
| T8 | Levée d'anonymat | Contacter un·e candidat·e | Candidat·es | Motif choisi (et note), auteur, heure ; jamais l'identité dans l'audit | Intérêt légitime ou consentement (J-28) | L'organisation | Durée de la correspondance | `api/v2/recruiter.py` |
| T9 | Notifications dans l'application | Informer, sur accord explicite | Candidat·es, recruteurs | Références (offre, correspondance) ; aucun contenu | Consentement `notifications` | Le ou la destinataire | 90 jours | `storage/notifications.py` |
| T10 | E-mails transactionnels | Vérification, réinitialisation, préavis d'inactivité | Candidat·es, recruteurs | Adresse (à l'envoi seulement), modèle et heure journalisés | Contrat ou obligation (J-30) | Serveur SMTP (Mailpit en local ; production à définir, J-9) | Journal : 12 mois | `auth/mailer.py` |
| T11 | Journal d'audit | Traçabilité et sécurité | Tous les comptes | Acteur pseudonymisé (HMAC), action, cible technique, heure ; jamais d'e-mail ni de contenu | Intérêt légitime ou obligation de sécurité (J-20) | Exploitant | 12 mois | `storage/audit.py` |
| T12 | Sauvegardes | Restaurer après incident | Tous | Copie chiffrée de la base (les CV y restent scellés par leurs propres clés) | Obligation de sécurité | Exploitant | 35 jours | `app/backup.py`, `ops/` |
| T13 | Assistance par modèle externe (optionnelle) | Aide à l'analyse, sur demande | Candidat·es, recruteurs | Texte envoyé à chaque requête | Consentement par envoi (`model_assistance`) | Fournisseur LLM configuré (transfert possible, J-9) | Aucune conservation côté TalentFlow | désactivée par défaut (`LLM_*`) |

## Mesures de sécurité communes

Elles sont détaillées dans [security_compliance_phase11.md](../security_compliance_phase11.md) :
- chiffrement AES-256-GCM par enveloppe des CV et des secrets de second facteur ;
- RLS PostgreSQL ;
- second facteur obligatoire pour les recruteurs ;
- CSRF, CSP stricte et limites de débit ;
- journal en ajout seul ;
- sauvegardes chiffrées avec restauration testée ;
- analyse des dépendances et des secrets en CI.
