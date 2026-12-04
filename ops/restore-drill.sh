#!/usr/bin/env bash
# Restore drill (phase 11, docs/BACKUP_RUNBOOK.md): decrypt a backup, restore it into a scratch
# database of the Compose server, check it (schema version, row counts, row-level security,
# append-only audit log, every CV version opened with its data key), then drop the scratch
# database. The live database is never written to; only counts are printed.
#
#   TALENTFLOW_BACKUP_KEY=... ops/restore-drill.sh <backup.tfbak>
set -euo pipefail
cd "$(dirname "$0")/.."
backup=${1:?usage: TALENTFLOW_BACKUP_KEY=... ops/restore-drill.sh <backup.tfbak>}
: "${TALENTFLOW_BACKUP_KEY:?export TALENTFLOW_BACKUP_KEY}"
scratch=talentflow_restore_drill
if [ -f "$backup.sha256" ]; then
  (cd "$(dirname "$backup")" && sha256sum --check --quiet "$(basename "$backup").sha256")
  echo "checksum verified"
fi
# Refuse to run if the scratch name is the live database; otherwise start from an empty scratch database.
docker compose exec -T db sh -c "test \"\$POSTGRES_DB\" != $scratch && dropdb --if-exists --username \"\$POSTGRES_USER\" $scratch && createdb --username \"\$POSTGRES_USER\" $scratch"
cleanup() {
  docker compose exec -T db sh -c "dropdb --if-exists --force --username \"\$POSTGRES_USER\" $scratch" > /dev/null 2>&1 || true
}
trap cleanup EXIT
started=$(date +%s)
docker compose run --rm -T --no-deps -e TALENTFLOW_BACKUP_KEY backend python -m app.backup decrypt < "$backup" \
  | docker compose exec -T db sh -c "exec pg_restore --exit-on-error --username \"\$POSTGRES_USER\" --dbname $scratch"
docker compose run --rm -T --no-deps backend python -m app.backup verify --database "$scratch"
echo "restore drill passed in $(( $(date +%s) - started )) s: $backup"
