#!/usr/bin/env bash
# Conspector Ubuntu 24.04 / Oracle Always Free setup. No paid cloud services.
set -Eeuo pipefail
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_USER="$(id -un)"
RUN_GROUP="$(id -gn)"
if [[ "${EUID}" == 0 ]]; then echo 'Run as regular ubuntu user, NOT root.' >&2; exit 1; fi
if ! command -v sudo >/dev/null; then echo 'sudo is required for apt and systemd.' >&2; exit 1; fi
if ! command -v systemctl >/dev/null; then echo 'This installer requires systemd.' >&2; exit 1; fi
if ! grep -qi 'ubuntu' /etc/os-release; then echo 'Warning: installer was tested for Ubuntu 24.04.' >&2; fi
if [[ ! -f "${APP_DIR}/bot.py" || ! -f "${APP_DIR}/requirements.txt" ]]; then
 echo 'Missing bot.py or requirements.txt in the parent of deploy/.' >&2; exit 1
fi

echo '[1/6] Installing system dependencies from Ubuntu repositories...'
sudo apt-get update
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
 python3 python3-venv python3-pip gcc g++ python3-dev \
 libglib2.0-0 libgl1 libcairo2 libffi8 libjpeg-turbo8 \
 fonts-dejavu-core sqlite3 unzip ca-certificates

echo '[2/6] Installing Python packages in an isolated venv...'
python3 -m venv "${APP_DIR}/.venv"
"${APP_DIR}/.venv/bin/python" -m pip install --upgrade pip
"${APP_DIR}/.venv/bin/python" -m pip install -r "${APP_DIR}/requirements.txt"

echo '[3/6] Checking Python syntax (does NOT contact Telegram)...'
"${APP_DIR}/.venv/bin/python" - <<'PY' "$APP_DIR"
import pathlib, py_compile, sys
files=list(pathlib.Path(sys.argv[1]).glob('*.py'))
for path in files: py_compile.compile(str(path),doraise=True)
print(f'Python files checked: {len(files)}')
PY

echo '[4/6] Setting up writable persistent directories...'
mkdir -p "${APP_DIR}/data/fonts" "${APP_DIR}/data/notebooks" "${APP_DIR}/downloads" \
 "${HOME}/conspector_backups"
chmod 700 "${APP_DIR}/data" "${HOME}/conspector_backups"
if [[ ! -e "${APP_DIR}/.env" ]]; then
 cp "${APP_DIR}/.env.example" "${APP_DIR}/.env"
 chmod 600 "${APP_DIR}/.env"
 echo 'NOTE: .env created from example. Edit it before starting (nano .env).'
else
 chmod 600 "${APP_DIR}/.env"
fi

# Service never contains tokens; config.py loads .env from APP_DIR directly.
echo '[5/6] Registering systemd service (without starting it)...'
TMP_UNIT="$(mktemp)"
trap 'rm -f "$TMP_UNIT"' EXIT
cat > "$TMP_UNIT" <<UNIT
[Unit]
Description=Conspector Telegram bot (free Oracle VM)
Wants=network-online.target
After=network-online.target

[Service]
Type=simple
User=${RUN_USER}
Group=${RUN_GROUP}
WorkingDirectory=${APP_DIR}
ExecStart=${APP_DIR}/.venv/bin/python ${APP_DIR}/bot.py
Restart=always
RestartSec=10
TimeoutStopSec=30
KillSignal=SIGINT
Environment=PYTHONUNBUFFERED=1
UMask=0077
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
UNIT
sudo install -m 644 "$TMP_UNIT" /etc/systemd/system/conspector.service
sudo systemctl daemon-reload

echo '[6/6] Installation done. Service not started to prevent invalid-token restart loops.'
echo "  cd '$APP_DIR'"
echo '  nano .env                       # NEW rotated BOT_TOKEN / OPENROUTER_API_KEY'
echo '  # Copy mera.ttf next to bot.py from your OWN computer.'
echo '  .venv/bin/python diagnose_env.py # do not send token itself'
echo '  sudo systemctl enable --now conspector'
echo '  sudo systemctl status conspector --no-pager'
echo '  journalctl -u conspector -f'
