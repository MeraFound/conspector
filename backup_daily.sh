#!/usr/bin/env bash
set -Eeuo pipefail
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET="${HOME}/conspector_backups"
mkdir -p "$TARGET"
chmod 700 "$TARGET"
STAMP="$(date -u +%Y%m%d_%H%M%S)"
if [[ -f "${APP_DIR}/data/conspector.sqlite3" ]]; then
 "${APP_DIR}/.venv/bin/python" "${APP_DIR}/deploy/backup_sqlite.py" "$TARGET/conspector_${STAMP}.sqlite3"
fi
# Copy users' files, not current volatile generated downloads; no duplicate DB.
if [[ -d "${APP_DIR}/data/fonts" || -d "${APP_DIR}/data/notebooks" ]]; then
 tar -C "${APP_DIR}/data" -czf "$TARGET/user_assets_${STAMP}.tar.gz" fonts notebooks
fi
# Keep last seven days on the VM; external offline copy recommended.
find "$TARGET" -maxdepth 1 -type f \( -name 'conspector_*.sqlite3' -o -name 'user_assets_*.tar.gz' \) -mtime +6 -delete
