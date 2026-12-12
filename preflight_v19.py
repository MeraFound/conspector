"""Non-destructive Conspector V19 preflight. No network or mutations to SQLite.

Run in the bot directory: python preflight_v19.py
Does not print secrets, user names, or personal data.
"""
from __future__ import annotations
from importlib.metadata import PackageNotFoundError, version
import sqlite3
from pathlib import Path
import config
from svg_safety import supported_cairosvg_version


def inspect() -> tuple[list[str], list[str]]:
    failures=[]; warnings=[]
    if not config.BOT_TOKEN:
        failures.append('BOT_TOKEN отсутствует в .env')
    elif ':' not in config.BOT_TOKEN:
        failures.append('BOT_TOKEN имеет неправильный формат (сам токен не выводится)')
    if not config.PRIMARY_ADMIN_ID:
        warnings.append('PRIMARY_ADMIN_ID не задан')
    if not (config.BASE_DIR/'mera.ttf').is_file():
        warnings.append('Нет оригинального mera.ttf рядом с bot.py: рукопись в режиме Мера не работает')
    try:
        cv=version('CairoSVG')
    except PackageNotFoundError:
        warnings.append('CairoSVG не установлен: SVG недоступен (остальные режимы возможны)')
    else:
        if not supported_cairosvg_version(cv):
            failures.append(f'CairoSVG {cv}: нужен >=2.9.1 для безопасной обработки SVG')
    if not any(config.STAR_PRICES.values()):
        warnings.append('STAR_PRICE_* не заполнены: платные тарифы Stars пока не купить')
    dbpath=Path(config.DB_PATH)
    if not dbpath.is_file():
        warnings.append('База отсутствует: будет создана при первом запуске')
    else:
        try:
            con=sqlite3.connect(dbpath.resolve().as_uri()+'?mode=ro',uri=True)
            try:
                qc=con.execute('PRAGMA quick_check').fetchone()[0]
                if qc!='ok':failures.append('SQLite quick_check: '+str(qc)[:120])
                existing={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if 'subs' in existing:
                    columns={r[1] for r in con.execute('PRAGMA table_info(subs)')}
                    if 'gift_left' in columns:
                        bad=con.execute('SELECT COUNT(*) FROM subs WHERE gift_left>1000').fetchone()[0]
                        if bad:
                            warnings.append(f'{bad} записей с подозрительно большим gift_left (>1000): возможный старый дефект миграции, требуется отдельная ручная сверка')
                if 'star_orders' in existing:
                    count=con.execute("SELECT COUNT(*) FROM star_orders WHERE status='confirmed' AND (telegram_charge_id IS NULL OR telegram_charge_id='')").fetchone()[0]
                    if count:failures.append(f'{count} подтверждённых заказов Stars без charge_id')
            finally:con.close()
        except sqlite3.Error as e:
            failures.append('SQLite не прочитана: '+str(e)[:160])
    return failures,warnings

if __name__=='__main__':
    f,w=inspect()
    print('CONSPECTOR V19 PREFLIGHT (секреты не отображаются)')
    for x in f:print('FAIL:',x)
    for x in w:print('WARN:',x)
    print('RESULT:', 'NEEDS ATTENTION' if f else 'NO CRITICAL LOCAL ERRORS DETECTED')
    print('NOTE: это НЕ проверка живого Telegram, Oracle или проведения денег')
    raise SystemExit(1 if f else 0)
