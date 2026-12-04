#!/usr/bin/env bash
# Encrypted backup of the Compose database (phase 11, docs/BACKUP_RUNBOOK.md).
#
#   TALENTFLOW_BACKUP_KEY=... ops/backup.sh <output directory>
#
# pg_dump runs inside the `db` container; its output is encrypted by the backend image
# (python -m app.backup encrypt) before it reaches the disk, so no clear dump is ever written.
# The key comes from the caller's environment only: never from .env, never from the repository,
# and never stored next to the backups.
set -euo pipefail
cd "$(dirname "$0")/.."
out_dir=${1:?usage: TALENTFLOW_BACKUP_KEY=... ops/backup.sh <output directory>}
: "${TALENTFLOW_BACKUP_KEY:?export TALENTFLOW_BACKUP_KEY (32 random bytes, base64url), kept apart from the backups}"
mkdir -p "$out_dir"
stamp=$(date -u +%Y%m%dT%H%M%SZ)
name="talentflow-$stamp.tfbak"
docker compose exec -T db sh -c 'exec pg_dump --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --format=custom' \
  | docker compose run --rm -T --no-deps -e TALENTFLOW_BACKUP_KEY backend python -m app.backup encrypt > "$out_dir/$name.partial"
mv "$out_dir/$name.partial" "$out_dir/$name"
(cd "$out_dir" && sha256sum "$name" > "$name.sha256")
echo "encrypted backup written: $out_dir/$name ($(wc -c < "$out_dir/$name") bytes)"
