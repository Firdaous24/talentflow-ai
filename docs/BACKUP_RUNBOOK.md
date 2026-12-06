# Sauvegardes chiffrées et restauration — procédure (phase 11)

Objectif (§5.3 et §5.5 de [V1_DESIGN.md](V1_DESIGN.md)) :
- des sauvegardes **toujours chiffrées**, avec une clé distincte de la clé de données ;
- une rétention de **35 jours** au plus ;
- une **restauration testée**.

## Ce que contient une sauvegarde

Une sauvegarde est la sortie `pg_dump --format=custom` de la base, chiffrée **en flux** par `python -m app.backup encrypt` (`backend/app/backup.py`). Aucun fichier de vidage en clair n'est jamais écrit.

| Élément | Détail |
|---|---|
| Format `TFBK` v1 | En-tête : magic, version, taille de bloc, identifiant de fichier aléatoire. Puis des blocs AES-256-GCM. |
| Clé de chaque fichier | Dérivée de `TALENTFLOW_BACKUP_KEY` et de l'identifiant du fichier (HKDF-SHA256). |
| Nonce de chaque bloc | Contient le compteur du bloc et un drapeau « dernier bloc ». |
| Altérations refusées | Une sauvegarde modifiée, réordonnée, tronquée ou prolongée est refusée au déchiffrement (tests dans `backend/tests/test_backup.py`). |
| CV | Ils restent scellés **à l'intérieur** de la sauvegarde par leurs propres clés de données (enveloppe). Sans `TALENTFLOW_DATA_KEY`, une sauvegarde restaurée ne livre aucun CV lisible. Un compte supprimé a perdu ses clés de données : ses CV sont illisibles même dans les sauvegardes encore conservées (crypto-effacement). |
| Identité (ADR 0001) | Mots de passe, sessions et second facteur sont chez Clerk, **hors** de nos sauvegardes. La base ne garde que le lien `users.clerk_user_id`, plus `webhook_events` (24 h) et la file `clerk_deletions`. Le rôle `talentflow_app` est inchangé. |

## Clés

| Clé | Rôle | Où la garder |
|---|---|---|
| `TALENTFLOW_DATA_KEY` | Clé maître des CV, des rapports et des revues scellés | Gestionnaire de secrets de l'exploitant. Jamais à côté des sauvegardes. |
| `TALENTFLOW_BACKUP_KEY` | Chiffrement des sauvegardes | Un autre emplacement que la clé de données et que les sauvegardes. Jamais dans `.env` ni dans le dépôt. |

Générer une clé de sauvegarde (32 octets aléatoires, base64url) :

```bash
python -c "import base64, secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip('='))"
```

Perdre `TALENTFLOW_BACKUP_KEY` rend les sauvegardes inutilisables. Perdre `TALENTFLOW_DATA_KEY` rend tous les CV illisibles, y compris dans les sauvegardes.

**Rotation de la clé de sauvegarde** : générer une nouvelle clé, l'utiliser pour les sauvegardes suivantes, garder l'ancienne jusqu'à l'expiration (35 jours) de la dernière sauvegarde qu'elle protège, puis la détruire.

## Sauvegarder (Compose)

```bash
export TALENTFLOW_BACKUP_KEY=...   # depuis le gestionnaire de secrets, pour la durée de la commande
ops/backup.sh /chemin/hors/depot/sauvegardes
```

Le script :
- lance `pg_dump` dans le conteneur `db` ;
- chiffre le flux avec l'image du backend ;
- écrit `talentflow-<horodatage UTC>.tfbak` et son empreinte `.sha256`.

**Fréquence recommandée** : quotidienne, avec une copie hors site.

**Rétention** : supprimer les fichiers de plus de 35 jours, par exemple :

```bash
find <dossier> -name 'talentflow-*.tfbak*' -mtime +35 -delete
```

## Exercice de restauration (Compose)

```bash
export TALENTFLOW_BACKUP_KEY=...
ops/restore-drill.sh /chemin/hors/depot/sauvegardes/talentflow-<horodatage>.tfbak
```

Le script vérifie l'empreinte, puis restaure la sauvegarde dans une base **temporaire** du serveur Compose (`talentflow_restore_drill`). Il ne touche jamais la base active. Il vérifie ensuite, sans rien afficher d'autre que des comptes :
- la version de schéma Alembic ;
- le nombre de lignes de chaque table ;
- les tables protégées par la RLS ;
- la présence du déclencheur d'ajout seul du journal d'audit ;
- l'ouverture de **chaque version de CV** avec sa clé de données.

Il supprime enfin la base temporaire. **Fréquence recommandée** : mensuelle, et après chaque montée de version de PostgreSQL.

**Exercice réalisé le 2026-12-04** sur la pile Compose, avec des données fictives : un·e candidat·e et un recruteur avec trois CV importés et classés.
- Sauvegarde de 196 Kio, chiffrée avec une clé éphémère ; le fichier commence par `TFBK` et ne contient aucun `PGDMP` en clair.
- Restauration et vérification réussies en 6 s : version de schéma `0007`, nombre de lignes relevé pour chacune des 23 tables, 16 tables sous RLS, déclencheur d'ajout seul présent, 4 versions de CV rouvertes avec leurs clés.
- Avec une autre clé, la sauvegarde est refusée.
- La base temporaire a été supprimée ; la base active n'a été que lue.

Le même parcours est automatisé dans `backend/tests/test_backup.py::test_an_encrypted_backup_restores_with_every_cv_readable` :
- `pg_dump` de la base de test ;
- chiffrement puis déchiffrement ;
- `pg_restore` dans une base neuve ;
- comptes identiques à la source et CV rouverts, puis refus attendu avec une mauvaise clé de données.

En CI, les outils clients PostgreSQL 17 sont installés et le test est obligatoire (`REQUIRE_BACKUP_TESTS=1`). En local, il passe par le conteneur jetable :

```bash
BACKUP_TEST_PG_TOOLS="docker exec -i tf-test-pg" \
BACKUP_TEST_PG_URL="postgresql://talentflow_test:test-only-local@localhost:5432" \
.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q tests/test_backup.py
```

## Restaurer sur un nouveau serveur (incident)

1. Installer la même version majeure de PostgreSQL (17) et créer la base vide.
2. Créer les **rôles de cluster**, qui ne sont pas dans la sauvegarde :
   - le propriétaire, c'est-à-dire l'utilisateur de migration ;
   - `CREATE ROLE talentflow_app NOLOGIN;`, le rôle de la RLS, auquel l'application bascule à chaque connexion.
3. Déchiffrer puis restaurer :

   ```bash
   python -m app.backup decrypt < talentflow-<horodatage>.tfbak | pg_restore --exit-on-error --dbname <base>
   ```
4. Vérifier : `python -m app.backup verify --database <base>` refuse la base configurée comme active ; sur un nouveau serveur, le lancer avant de pointer l'application sur la base.
5. Démarrer l'application avec la **même** `TALENTFLOW_DATA_KEY` et la même `TALENTFLOW_SECRET_KEY`. Sans la première, les CV restent illisibles ; avec une autre seconde, les pseudonymes de l'audit changent.
6. Garder la **même instance Clerk** (`CLERK_PUBLISHABLE_KEY`, `CLERK_SECRET_KEY`) : les comptes restaurés y sont liés par leur identifiant. Un utilisateur supprimé chez Clerk depuis la date de la sauvegarde est effacé ici à la première réconciliation quotidienne du worker. Avec une clé secrète d'une autre instance, la réconciliation refuse d'effacer la plupart des comptes et le journalise (`identity.reconciliation_refused`) : corriger la clé, rien n'est perdu.

## Production (à faire au déploiement)

- Sauvegardes planifiées (cron ou ordonnanceur de l'hébergeur), copie hors site, supervision de leur réussite.
- TLS et `Strict-Transport-Security` au niveau du proxy. L'en-tête n'est pas posé par le nginx local, qui reste en HTTP sur la boucle locale.
- Chiffrement du volume PostgreSQL au niveau de l'hébergeur (§5.5).
