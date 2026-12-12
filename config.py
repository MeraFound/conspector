"""Конфигурация Conspector: пути, тарифы, лимиты. Единственное место, где живут цены."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
# Explicitly load the .env adjacent to config.py. Windows Notepad may write UTF-8 BOM.
# The project's .env is authoritative over stale user/system environment settings.
load_dotenv(BASE_DIR / ".env", override=True, encoding="utf-8-sig")

DATA_DIR = Path(os.getenv("DATA_DIR", str(BASE_DIR / "data")))
OUTPUT_DIR = BASE_DIR / "downloads"
FONTS_DIR = DATA_DIR / "fonts"
NOTEBOOKS_DIR = DATA_DIR / "notebooks"
DB_PATH = DATA_DIR / "conspector.sqlite3"
for _d in (DATA_DIR, OUTPUT_DIR, FONTS_DIR, NOTEBOOKS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
BOT_USERNAME = os.getenv("BOT_USERNAME", "your_bot_username").strip().lstrip("@")
PRIMARY_ADMIN_ID = int(os.getenv("PRIMARY_ADMIN_ID", "0") or 0)
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
# Бесплатные модели меняются — список через запятую, пробуем по очереди.
OPENROUTER_MODELS = [m.strip() for m in os.getenv(
    "OPENROUTER_MODELS", "nvidia/nemotron-3.5-super-vl:free").split(",") if m.strip()]
SALES_CONTACT = os.getenv("SALES_CONTACT", "@your_sales_manager")
# Historical Stars price configuration retained only for legacy DB/tests.
# Public Stars invoicing is NOT enabled in V20. Telegram requires Stars
# for digital services sold inside bots; review platform compliance.
STAR_PRICES = {code: int(os.getenv('STAR_PRICE_' + code.upper(), '0') or 0)
               for code in ('d7','d20','d30','d30m','d30c','d365')}
if any(v < 0 or v > 2_000_000 for v in STAR_PRICES.values()):
    raise ValueError('STAR_PRICE_* must be an integer between 0 and 2000000')


# --- ключи и продажи
KEY_TTL_SECONDS = 5 * 60          # ключ нужно активировать в течение 5 минут после выпуска
MANAGER_COMMISSION = 0.30         # доля менеджера от суммы продажи
CURRENCY = "₸"                    # все цены в тенге

# --- ограничения (защита сервера)
MAX_TEXT_CHARS = 30_000
MAX_UPLOAD_MB = 15
MAX_PAGES_PER_JOB = 60
MAX_AUDIO_SECONDS = 600
MAX_CUSTOM_FONTS_PER_USER = 3
MAX_CONCURRENT_JOBS = 1           # тяжёлых задач одновременно (CPU)
MAX_PENDING_JOBS = 20              # ограничение очереди в оперативной памяти
MIN_SECONDS_BETWEEN_JOBS = 3
MAX_CONCURRENT_AI = 2
MAX_PENDING_AI = 15
AI_TIMEOUT_SECONDS = 90      # антиспам на пользователя

# Тарифы Conspector — прайс, утверждённый владельцем 23.10.2026.
# Параметры addons и годового тарифа, которых в публичном тексте нет, помечены ниже.
# Поля gifts — количество подарочных ссылок для друзей (это НЕ комиссия менеджера).
PLANS = {
    "d7": dict(title="START · 7 дней", days=7, price=1500, pages=400,
               math=False, cad=False, gifts=0),
    "d20": dict(title="STANDARD · 20 дней", days=20, price=3500, pages=900,
                math=False, cad=False, gifts=1),
    "d30": dict(title="PREMIUM · 30 дней", days=30, price=8000, pages=3000,
                math=True, cad=True, gifts=3),
    # Аддоны продаются отдельно. Для автономного доступа оставлен внутренний
    # технический лимит страниц 1000 из прежнего CAD/Math-пакета V11.
    # Этот лимит не входит в заявленные покупателям условия: владелец может изменить его.
    "d30m": dict(title="Математика · 30 дней", days=30, price=2000, pages=1000,
                 math=True, cad=False, gifts=0),
    "d30c": dict(title="Чертежи · 30 дней", days=30, price=2500, pages=1000,
                 math=False, cad=True, gifts=0),
    # Годовой: цена согласована; технический лимит 100000 унаследован из V11.
    "d365": dict(title="Годовой · 365 дней", days=365, price=45000,
                 pages=100_000, math=True, cad=True, gifts=0),
    # Ключи, выпускаемые администратором для акций (без продаж/комиссий).
    "d3promo": dict(title="Общий промоключ · 3 дня", days=3, price=0, pages=400,
                    math=True, cad=True, gifts=0),
    "d5promo": dict(title="Промо · 5 дней", days=5, price=0, pages=400,
                    math=True, cad=True, gifts=0),
    "d10promo": dict(title="Промо · 10 дней", days=10, price=0, pages=400,
                     math=True, cad=True, gifts=0),
    # Административная совместимость с прежней матрицей V11; нет цены для продажи.
    "d1": dict(title="Базовый · 1 день (архивный)", days=1, price=500,
               pages=999999, math=False, cad=False, gifts=0),
    "d7m": dict(title="Math AI · 7 дней (админ)", days=7, price=0, pages=400,
                math=True, cad=False, gifts=0),
    "d20m": dict(title="Math AI · 20 дней (админ)", days=20, price=0, pages=800,
                 math=True, cad=False, gifts=0),
    "d7c": dict(title="CAD + AI · 7 дней (админ)", days=7, price=0, pages=400,
                math=True, cad=True, gifts=0),
    "d20c": dict(title="CAD + AI · 20 дней (админ)", days=20, price=0, pages=800,
                 math=True, cad=True, gifts=0),
}

# Это именно исторические параметры V11 для ещё НЕ АКТИВИРОВАННЫХ ключей,
# выпущенных до установки обновления, а не актуальный прайс.
LEGACY_V11_PLANS = {
    "d1": dict(title="Базовый · 1 день", days=1, price=500, pages=999999, math=False, cad=False),
    "d7": dict(title="Базовый · 7 дней", days=7, price=1500, pages=400, math=False, cad=False),
    "d20": dict(title="Базовый · 20 дней", days=20, price=0, pages=800, math=False, cad=False),
    "d30": dict(title="Базовый · 30 дней", days=30, price=0, pages=1000, math=False, cad=False),
    "d7m": dict(title="Math AI · 7 дней", days=7, price=0, pages=400, math=True, cad=False),
    "d20m": dict(title="Math AI · 20 дней", days=20, price=0, pages=800, math=True, cad=False),
    "d30m": dict(title="Math AI · 30 дней", days=30, price=5000, pages=1000, math=True, cad=False),
    "d7c": dict(title="CAD + AI · 7 дней", days=7, price=0, pages=400, math=True, cad=True),
    "d20c": dict(title="CAD + AI · 20 дней", days=20, price=0, pages=800, math=True, cad=True),
    "d30c": dict(title="CAD + AI · 30 дней", days=30, price=7000, pages=1000, math=True, cad=True),
    "d10promo": dict(title="Промо · 10 дней", days=10, price=0, pages=400, math=True, cad=True),
    "d365": dict(title="CAD + AI · 365 дней", days=365, price=45000, pages=100000, math=True, cad=True),
}

PLAN_GROUPS = {
    "base": ("d7", "d20", "d30"),
    "addons": ("d30m", "d30c"),
    "annual": ("d365",),
    "promo": ("d3promo", "d5promo", "d10promo"),
    "legacy": ("d1", "d7m", "d20m", "d7c", "d20c"),
}

# Административный ключ произвольной длительности: бесплатный полный доступ.
# Количество дней можно указывать от 1 до 3650, технический запас страниц — 999999.
ADMIN_CUSTOM_MIN_DAYS = 1
ADMIN_CUSTOM_MAX_DAYS = 3650
ADMIN_CUSTOM_PAGES = 999_999
