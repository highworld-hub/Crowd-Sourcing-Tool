#!/bin/sh
# Nightly backup of the Kweli Afya database and photos. Run from the deploy/ folder, for example by cron:
#   15 2 * * *  cd /opt/kweli-afya/deploy && ./backup.sh >> /var/log/kweli-backup.log 2>&1
# Copy the backup folder OFF the server too (another machine or encrypted cloud storage):
# a backup on the same disk doesn't survive a disk failure.
set -eu

DEST="${BACKUP_DIR:-/var/backups/kweli-afya}"
KEEP_DAYS="${KEEP_DAYS:-14}"
STAMP="$(date +%Y%m%d-%H%M%S)"
COMPOSE="docker compose -f compose.prod.yaml"

mkdir -p "$DEST"
chmod 700 "$DEST"

echo "$(date -Is) backing up database"
$COMPOSE exec -T db pg_dump -U kweli -d kweli --format=custom > "$DEST/db-$STAMP.dump"

echo "$(date -Is) backing up photos"
$COMPOSE run --rm --no-deps --user root -v "$DEST:/backup" --entrypoint sh api \
  -c "tar -czf /backup/uploads-$STAMP.tar.gz -C /data uploads"

find "$DEST" -type f -mtime +"$KEEP_DAYS" -delete
echo "$(date -Is) done: $DEST"
