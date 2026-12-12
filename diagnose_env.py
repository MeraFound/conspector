"""Safe Conspector environment diagnostic. Never prints credentials."""
from __future__ import annotations
import os
import re
from pathlib import Path
from dotenv import dotenv_values

BASE = Path(__file__).resolve().parent
ENV = BASE / ".env"

def valid_format(value):
    # Format-only check. Never verifies with Telegram servers.
    return bool(re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]{30,}", value or ""))

def main():
    print("Project folder:", BASE)
    print(".env exists:", ENV.is_file())
    if not ENV.is_file():
        print(".env.txt exists:", (BASE / ".env.txt").is_file())
        print("ACTION: place a file named .env (not .env.txt) next to config.py")
        return 1
    try:
        values = dotenv_values(ENV, encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        print("Cannot read .env:", type(exc).__name__)
        return 1
    token = (values.get("BOT_TOKEN") or "").strip()
    print("BOT_TOKEN field found:", "BOT_TOKEN" in values)
    print("Token nonempty:", bool(token))
    print("Token syntax plausible:", valid_format(token))
    conflict = "BOT_TOKEN" in os.environ and os.environ["BOT_TOKEN"].strip() != token
    print("Conflicting pre-existing environment variable:", conflict)
    # Newly loaded config must use the file's values; don't log any credentials.
    import config
    print("Application reads file token:", config.BOT_TOKEN == token)
    print("Bot username configured:", bool(config.BOT_USERNAME) and config.BOT_USERNAME != "YourActualConspectorBot")
    print("Admin ID configured:", bool(config.PRIMARY_ADMIN_ID))
    if not valid_format(token):
        print("ACTION: replace BOT_TOKEN with a NEW BotFather token")
        return 1
    if config.BOT_TOKEN != token:
        print("ACTION: check the config.py path and restart Python")
        return 1
    print("Local syntax check passed. This is not an online Telegram token check.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
