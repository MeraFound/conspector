"""Хранилище на SQLite (бесплатно, один файл). Вся бизнес-логика подписок/ключей/рефералок.

Без зависимостей от aiogram — тестируется отдельно (tests/test_db.py).
Все операции короткие (миллисекунды), поэтому вызываются синхронно.
"""
from __future__ import annotations

import json
import secrets
import sqlite3
import threading
import time
from pathlib import Path

import config
from partner_program import PartnerMixin, PARTNER_SCHEMA

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # без похожих символов 0/O, 1/I

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY,
    lang TEXT, terms INTEGER DEFAULT 0, referrer INTEGER,
    font TEXT DEFAULT 'font_mera', bg TEXT DEFAULT 'bg_grid',
    created_at REAL, last_job_at REAL DEFAULT 0, first_name TEXT);
CREATE TABLE IF NOT EXISTS subs(
    user_id INTEGER PRIMARY KEY, expires_at REAL DEFAULT 0, pages_left INTEGER DEFAULT 0,
    math INTEGER DEFAULT 0, cad INTEGER DEFAULT 0,
    math_until REAL DEFAULT 0, cad_until REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS keys(
    key TEXT PRIMARY KEY, plan TEXT, created_at REAL, expires_at REAL, created_by INTEGER,
    used_by INTEGER, used_at REAL);
CREATE TABLE IF NOT EXISTS promo_redemptions(
    key TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    activated_at REAL NOT NULL,
    PRIMARY KEY(key, user_id)
);
CREATE TABLE IF NOT EXISTS roles(
    user_id INTEGER PRIMARY KEY, role TEXT, ref_code TEXT UNIQUE, name TEXT, added_at REAL);
CREATE TABLE IF NOT EXISTS sales(
    id INTEGER PRIMARY KEY AUTOINCREMENT, manager_id INTEGER, user_id INTEGER, key TEXT, plan TEXT,
    price INTEGER, commission INTEGER, ts REAL, paid INTEGER DEFAULT 0, confirmed INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS fonts(
    id TEXT PRIMARY KEY, owner_id INTEGER, name TEXT, path TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS notebooks(
    user_id INTEGER PRIMARY KEY, path TEXT, layout_json TEXT, created_at REAL);
CREATE INDEX IF NOT EXISTS idx_sales_mgr ON sales(manager_id);
CREATE INDEX IF NOT EXISTS idx_users_ref ON users(referrer);
CREATE TABLE IF NOT EXISTS gift_invites(
    code TEXT PRIMARY KEY, sender_id INTEGER NOT NULL, created_at REAL NOT NULL,
    used_by INTEGER UNIQUE, used_at REAL
);
CREATE INDEX IF NOT EXISTS idx_gifts_sender ON gift_invites(sender_id);
CREATE TABLE IF NOT EXISTS admin_grants(
    user_id INTEGER PRIMARY KEY,
    granted_by INTEGER NOT NULL,
    granted_at REAL NOT NULL,
    previous_role TEXT
);
CREATE TABLE IF NOT EXISTS admin_role_events(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id INTEGER NOT NULL,
    target_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    created_at REAL NOT NULL
);
"""


class DB(PartnerMixin):
    def __init__(self, path: str | Path = config.DB_PATH, now=time.time):
        self.now = now
        self.conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.executescript(SCHEMA + PARTNER_SCHEMA)
            self.conn.execute("PRAGMA busy_timeout=5000")
            # Совместимость с прежними базами: миграции без удаления продаж/подписок.
            for table, column, declaration in (
                ("subs", "math_until", "REAL DEFAULT 0"),
                ("subs", "cad_until", "REAL DEFAULT 0"),
                ("sales", "confirmed", "INTEGER DEFAULT 0"),
                ("subs", "gift_left", "INTEGER DEFAULT 0"),
                ("keys", "plan_snapshot", "TEXT"),
            ):
                current = {r[1] for r in self.conn.execute(f"PRAGMA table_info({table})")}
                if column not in current:
                    self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")
                    # Only historical feature-access columns need a backfill.
                    # gift_left is a COUNT, never a timestamp: earlier fallback
                    # accidentally assigned expires_at to gifts for CAD users.
                    if table == "subs" and column in ("math_until", "cad_until"):
                        flag = "math" if column == "math_until" else "cad"
                        self.conn.execute(f"UPDATE subs SET {column}=expires_at WHERE {flag}=1")
            # Bind a manually confirmed Kaspi order to exactly one issued key.
            cols = {r[1] for r in self.conn.execute("PRAGMA table_info(purchase_orders)")}
            if 'issued_key' not in cols:
                self.conn.execute("ALTER TABLE purchase_orders ADD COLUMN issued_key TEXT")
            self.conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_issued_key ON purchase_orders(issued_key)")
            # Legacy keys have no frozen terms. Restore their V11 terms *before* V12
            # changes plan prices/permissions; do not overwrite already frozen keys.
            for code, terms in config.LEGACY_V11_PLANS.items():
                self.conn.execute("UPDATE keys SET plan_snapshot=? WHERE plan=? AND plan_snapshot IS NULL",
                                  (json.dumps({**terms, "gifts": 0}, ensure_ascii=False), code))

    # ---------------------------------------------------------------- утилиты
    def _q(self, sql, args=()):
        with self.lock:
            return self.conn.execute(sql, args)

    def _one(self, sql, args=()):
        # Keep the lock through fetchone: sharing a connection across worker
        # threads and committing a concurrent cursor previously produced
        # rare missing referral rows during the 500-user checkout stress test.
        with self.lock:
            r = self.conn.execute(sql, args).fetchone()
            return dict(r) if r else None

    def _all(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    # ---------------------------------------------------------------- пользователи
    def ensure_user(self, uid: int, first_name: str = "") -> dict:
        self._q("INSERT OR IGNORE INTO users(id, created_at, first_name) VALUES(?,?,?)",
                (uid, self.now(), first_name))
        if first_name:
            self._q("UPDATE users SET first_name=? WHERE id=?", (first_name, uid))
        return self.user(uid)

    def user(self, uid: int) -> dict | None:
        return self._one("SELECT * FROM users WHERE id=?", (uid,))

    def set_lang(self, uid: int, lang: str):
        self.ensure_user(uid)
        self._q("UPDATE users SET lang=? WHERE id=?", (lang, uid))

    def accept_terms(self, uid: int):
        self.ensure_user(uid)
        self._q("UPDATE users SET terms=1 WHERE id=?", (uid,))

    def set_pref(self, uid: int, **kw):
        self.ensure_user(uid)
        for k, v in kw.items():
            if k not in ("font", "bg"):
                raise ValueError(k)
            self._q(f"UPDATE users SET {k}=? WHERE id=?", (v, uid))

    def touch_job(self, uid: int, min_gap: float) -> bool:
        """Антиспам: True, если можно начать задачу (и сразу фиксирует время)."""
        with self.lock:
            u = self.ensure_user(uid)
            now = self.now()
            if now - (u["last_job_at"] or 0) < min_gap:
                return False
            self._q("UPDATE users SET last_job_at=? WHERE id=?", (now, uid))
            return True

    # ---------------------------------------------------------------- роли
    def role(self, uid: int) -> str | None:
        if uid and uid == config.PRIMARY_ADMIN_ID:
            return "admin"
        r = self._one("SELECT role FROM roles WHERE user_id=?", (uid,))
        return r["role"] if r else None

    def is_admin(self, uid: int) -> bool:
        return self.role(uid) == "admin"

    def is_primary_admin(self, uid: int) -> bool:
        return type(uid) is int and uid > 0 and uid == config.PRIMARY_ADMIN_ID

    def grant_admin(self, target_id: int, actor_id: int) -> bool:
        """Owner-only. Promote a user or manager to an admin; remember former role."""
        if not self.is_primary_admin(actor_id):
            raise PermissionError("Только главный администратор может назначать администраторов")
        if type(target_id) is not int or not 0 < target_id < 2**63:
            raise ValueError("Telegram ID должен быть положительным числом")
        if target_id == actor_id:
            raise ValueError("Главный администратор уже имеет доступ")
        with self.lock:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                old = self._one("SELECT role FROM roles WHERE user_id=?", (target_id,))
                if old and old['role'] == 'admin':
                    self.conn.rollback()
                    return False
                previous = old['role'] if old else None
                self.ensure_user(target_id)
                if old:
                    self._q("UPDATE roles SET role='admin' WHERE user_id=?", (target_id,))
                else:
                    self._q("INSERT INTO roles(user_id,role,ref_code,name,added_at) VALUES(?,?,?,?,?)",
                            (target_id,'admin',None,'',self.now()))
                self._q("INSERT INTO admin_grants(user_id,granted_by,granted_at,previous_role) VALUES(?,?,?,?)",
                        (target_id,actor_id,self.now(),previous))
                self._q("INSERT INTO admin_role_events(actor_id,target_id,action,created_at) VALUES(?,?,?,?)",
                        (actor_id,target_id,'grant',self.now()))
                self.conn.commit()
            except BaseException:
                self.conn.rollback()
                raise
        return True

    def revoke_admin(self, target_id: int, actor_id: int) -> bool:
        """Owner-only. On revoke, previously promoted managers recover manager role/code."""
        if not self.is_primary_admin(actor_id):
            raise PermissionError("Только главный администратор может отзывать доступ")
        if type(target_id) is not int or target_id <= 0 or target_id == config.PRIMARY_ADMIN_ID:
            raise ValueError("Нельзя отозвать права главного администратора")
        with self.lock:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                grant=self._one("SELECT * FROM admin_grants WHERE user_id=?",(target_id,))
                current=self._one("SELECT role FROM roles WHERE user_id=?",(target_id,))
                if not grant or not current or current['role'] != 'admin':
                    self.conn.rollback()
                    return False
                if grant['previous_role'] == 'manager':
                    self._q("UPDATE roles SET role='manager' WHERE user_id=?",(target_id,))
                else:
                    self._q("DELETE FROM roles WHERE user_id=? AND role='admin'",(target_id,))
                self._q("DELETE FROM admin_grants WHERE user_id=?",(target_id,))
                self._q("INSERT INTO admin_role_events(actor_id,target_id,action,created_at) VALUES(?,?,?,?)",
                        (actor_id,target_id,'revoke',self.now()))
                self.conn.commit()
            except BaseException:
                self.conn.rollback()
                raise
        return True

    def delegated_admins(self) -> list[dict]:
        return self._all("SELECT user_id,granted_by,granted_at,previous_role FROM admin_grants ORDER BY granted_at")

    def is_manager(self, uid: int) -> bool:
        return self.role(uid) == "manager"

    def is_staff(self, uid: int) -> bool:
        return self.role(uid) in ("admin", "manager")

    def add_manager(self, uid: int, name: str = "") -> str:
        """Делает пользователя менеджером; возвращает его реферальный код."""
        if not isinstance(uid, int) or uid <= 0 or self.is_admin(uid):
            raise ValueError("Неверный ID или пользователь уже администратор")
        with self.lock:
            cur = self._one("SELECT * FROM roles WHERE user_id=?", (uid,))
            if cur:
                if cur["role"] == "manager":
                    return cur["ref_code"]
                raise ValueError("Пользователь уже администратор")
            code = "".join(secrets.choice(_ALPHABET) for _ in range(8))
            self._q("INSERT INTO roles(user_id, role, ref_code, name, added_at) VALUES(?,?,?,?,?)",
                    (uid, "manager", code, name, self.now()))
            return code

    def remove_manager(self, uid: int) -> bool:
        cur = self._q("DELETE FROM roles WHERE user_id=? AND role='manager'", (uid,))
        return cur.rowcount > 0

    def managers(self) -> list[dict]:
        return self._all("SELECT * FROM roles WHERE role='manager' ORDER BY added_at")

    def manager_by_code(self, code: str) -> dict | None:
        return self._one("SELECT * FROM roles WHERE role='manager' AND ref_code=?", (code.upper(),))

    def ref_link(self, uid: int) -> str | None:
        r = self._one("SELECT ref_code FROM roles WHERE user_id=? AND role='manager'", (uid,))
        return f"https://t.me/{config.BOT_USERNAME}?start=ref_{r['ref_code']}" if r else None

    def attach_referrer(self, uid: int, code: str) -> bool:
        """Фиксирует менеджера за новым пользователем. Только один раз, не для себя, не для персонала."""
        with self.lock:
            m = self.manager_by_code(code)
            u = self.ensure_user(uid)
            if not m or m["user_id"] == uid or u["referrer"] or self.user_partner(uid, active_only=False) or self.is_staff(uid):
                return False
            # Нельзя переприсвоить менеджера уже оплатившему/активировавшему подписку.
            if self._one("SELECT 1 FROM keys WHERE used_by=? LIMIT 1", (uid,)):
                return False
            if self._one("SELECT 1 FROM subs WHERE user_id=? LIMIT 1", (uid,)):
                return False
            self._q("UPDATE users SET referrer=? WHERE id=?", (m["user_id"], uid))
            return True

    # ---------------------------------------------------------------- подписки
    def sub(self, uid: int) -> dict:
        r = self._one("SELECT * FROM subs WHERE user_id=?", (uid,))
        return r or dict(user_id=uid, expires_at=0, pages_left=0, math=0, cad=0,
                         math_until=0, cad_until=0, gift_left=0)

    def is_active(self, uid: int) -> bool:
        if self.is_staff(uid):
            return True
        s = self.sub(uid)
        return s["expires_at"] > self.now() and s["pages_left"] > 0

    def has_math(self, uid: int) -> bool:
        return self.is_staff(uid) or (self.is_active(uid) and self.sub(uid)["math_until"] > self.now())

    def has_cad(self, uid: int) -> bool:
        return self.is_staff(uid) or (self.is_active(uid) and self.sub(uid)["cad_until"] > self.now())

    def pages_left(self, uid: int) -> int:
        return 10 ** 9 if self.is_staff(uid) else self.sub(uid)["pages_left"]

    def consume_pages(self, uid: int, n: int) -> bool:
        """Списывает без ухода в минус. Вызывать только ПОСЛЕ успешной отправки."""
        if self.is_staff(uid):
            return True
        if n <= 0:
            return False
        cur = self._q("UPDATE subs SET pages_left=pages_left-? WHERE user_id=? AND pages_left>=? AND expires_at>?",
                      (n, uid, n, self.now()))
        return cur.rowcount == 1

    def restore_pages(self, uid: int, n: int) -> None:
        """Restore a reservation only if delivery failed; caller must know send failed."""
        if n > 0 and not self.is_staff(uid):
            self._q("UPDATE subs SET pages_left=pages_left+? WHERE user_id=?", (n, uid))

    def _grant(self, uid: int, plan: dict):
        s = self.sub(uid)
        now = self.now()
        start = max(now, s["expires_at"])
        expiry = start + plan["days"] * 86400
        # Права Math/CAD живут только пока действует соответствующий тариф.
        # Покупка одного базового дня не продлевает доступ к CAD на день.
        # Each purchased feature renews from its own expiry. Rebuying PREMIUM
        # twice should provide 60 days of Math/CAD, not silently keep 30 days.
        # Conversely, a BASIC renewal must not extend Math/CAD for free.
        feature_days = plan["days"] * 86400
        math_until = (max(now, s.get("math_until", 0) or 0) + feature_days
                      if plan["math"] else s.get("math_until", 0))
        cad_until = (max(now, s.get("cad_until", 0) or 0) + feature_days
                     if plan["cad"] else s.get("cad_until", 0))
        self._q("""INSERT INTO subs(user_id, expires_at, pages_left, math, cad, math_until, cad_until)
                   VALUES(?,?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
                   expires_at=excluded.expires_at, pages_left=subs.pages_left+excluded.pages_left,
                   math=excluded.math, cad=excluded.cad,
                   math_until=excluded.math_until, cad_until=excluded.cad_until""",
                (uid, expiry, plan["pages"], int(plan["math"]), int(plan["cad"]), math_until, cad_until))
        if plan.get("gifts", 0):
            self._q("UPDATE subs SET gift_left=COALESCE(gift_left,0)+? WHERE user_id=?",
                    (int(plan["gifts"]), uid))

    # ---------------------------------------------------------------- ключи
    def _insert_key(self, code: str, created_by: int, plan: dict) -> str:
        key = "HAND-" + "-".join("".join(secrets.choice(_ALPHABET) for _ in range(4)) for _ in range(3))
        now = self.now()
        self._q("""INSERT INTO keys(key, plan, created_at, expires_at, created_by, plan_snapshot)
                   VALUES(?,?,?,?,?,?)""",
                (key, code, now,
                 None if code in ("d3promo", "d5promo", "d10promo") else now + config.KEY_TTL_SECONDS,
                 created_by, json.dumps(plan, ensure_ascii=False, sort_keys=True)))
        return key

    def make_key(self, plan_code: str, created_by: int) -> str:
        if plan_code not in config.PLANS:
            raise ValueError("неизвестный тариф")
        return self._insert_key(plan_code, created_by, config.PLANS[plan_code])

    def make_custom_key(self, days: int, created_by: int) -> str:
        """Admin only, full feature access for entered days; free promotional key."""
        if not self.is_admin(created_by):
            raise PermissionError("только администратор может создавать произвольные ключи")
        if type(days) is not int or not (config.ADMIN_CUSTOM_MIN_DAYS <= days <= config.ADMIN_CUSTOM_MAX_DAYS):
            raise ValueError(f"Введите число дней от {config.ADMIN_CUSTOM_MIN_DAYS} до {config.ADMIN_CUSTOM_MAX_DAYS}")
        plan = dict(title=f"Специальный полный доступ · {days} дней", days=days, price=0,
                    pages=config.ADMIN_CUSTOM_PAGES, math=True, cad=True, gifts=0)
        return self._insert_key("custom", created_by, plan)

    def activate(self, uid: int, key: str) -> tuple[bool, str, dict | None]:
        """-> (успех, код причины, тариф). Атомарно: ключ нельзя использовать дважды."""
        key = (key or "").strip().upper()
        with self.lock:
            self.ensure_user(uid)
            self._q("BEGIN IMMEDIATE")
            try:
                k = self._one("SELECT * FROM keys WHERE key=?", (key,))
                if not k:
                    self._q("ROLLBACK")
                    return False, "invalid", None
                is_shared_promo = k["plan"] in ("d3promo", "d5promo", "d10promo") and k["expires_at"] is None
                if not is_shared_promo and k["used_by"]:
                    self._q("ROLLBACK")
                    return False, "used", None
                if k["expires_at"] is not None and k["expires_at"] <= self.now():
                    self._q("ROLLBACK")
                    return False, "expired", None
                if is_shared_promo and self._one(
                    "SELECT 1 AS found FROM promo_redemptions WHERE key=? AND user_id=?", (key, uid)
                ):
                    self._q("ROLLBACK")
                    return False, "already_claimed", None
                reserved_order = self._one(
                    "SELECT user_id,state FROM purchase_orders WHERE issued_key=?", (key,))
                if reserved_order and reserved_order['state'] != 'confirmed':
                    self._q('ROLLBACK')
                    return False, 'revoked', None
                if reserved_order and reserved_order['user_id'] != uid:
                    self._q('ROLLBACK')
                    return False, 'not_recipient', None
                plan = json.loads(k["plan_snapshot"]) if k.get("plan_snapshot") else config.PLANS[k["plan"]]
                if is_shared_promo:
                    self._q("INSERT INTO promo_redemptions(key, user_id, activated_at) VALUES(?,?,?)",
                            (key, uid, self.now()))
                else:
                    self._q("UPDATE keys SET used_by=?, used_at=? WHERE key=?", (uid, self.now(), key))
                self._grant(uid, plan)
                u = self.user(uid)
                # Реферер определяет менеджера; при продаже по выданному менеджером
                # ключу учитываем выдающего, если покупатель пришёл без реферальной ссылки.
                manager_id = u["referrer"] if u["referrer"] and self.is_manager(u["referrer"]) else None
                if manager_id is None and self.is_manager(k["created_by"]) and k["created_by"] != uid:
                    manager_id = k["created_by"]
                # A confirmed manual order already records the sale in tenge.
                # Its activation must not create a duplicate manager commission.
                is_manual_order_key = bool(self._one(
                    "SELECT 1 AS found FROM purchase_orders WHERE issued_key=? AND state='confirmed'", (key,)))
                if manager_id is not None and plan["price"] > 0 and not is_manual_order_key:
                    commission = int(round(plan["price"] * config.MANAGER_COMMISSION))
                    # 0 = НЕ подтверждена оплата. Выдача бесплатного ключа не доход.
                    self._q("""INSERT INTO sales(manager_id, user_id, key, plan, price, commission, ts, confirmed)
                               VALUES(?,?,?,?,?,?,?,0)""",
                            (manager_id, uid, key, k["plan"], plan["price"], commission, self.now()))
                self._q("COMMIT")
            except Exception:
                self._q("ROLLBACK")
                raise
        return True, "ok", plan

    def purge_expired_keys(self) -> int:
        cur = self._q("DELETE FROM keys WHERE used_by IS NULL AND expires_at < ?", (self.now() - 3600,))
        return cur.rowcount

    # ---------------------------------------------------------------- подарочные ссылки подписчиков
    def create_gift_link(self, uid: int) -> str:
        """One time 5d/100-page gift link (NOT a paid manager referral)."""
        with self.lock:
            self._q("BEGIN IMMEDIATE")
            try:
                if not self.is_active(uid):
                    raise ValueError("Для выдачи подарка нужна активная подписка")
                updated = self._q("UPDATE subs SET gift_left=gift_left-1 WHERE user_id=? AND gift_left>0",
                                  (uid,))
                if updated.rowcount != 1:
                    raise ValueError("Подарочные приглашения закончились")
                code = "".join(secrets.choice(_ALPHABET) for _ in range(14))
                self._q("INSERT INTO gift_invites(code,sender_id,created_at) VALUES(?,?,?)",
                        (code, uid, self.now()))
                self._q("COMMIT")
            except Exception:
                self._q("ROLLBACK")
                raise
        return f"https://t.me/{config.BOT_USERNAME}?start=gift_{code}"

    def claim_gift(self, uid: int, code: str) -> tuple[bool,str]:
        """Claim once. Existing active subscribers cannot stack free trials."""
        code = (code or "").upper().strip()
        with self.lock:
            self.ensure_user(uid)
            self._q("BEGIN IMMEDIATE")
            try:
                g=self._one("SELECT * FROM gift_invites WHERE code=?",(code,))
                if not g:
                    result=(False,"invalid")
                elif g["used_by"] is not None:
                    result=(False,"used")
                elif g["sender_id"]==uid or self.is_staff(uid):
                    result=(False,"self_or_staff")
                elif self.is_active(uid):
                    result=(False,"active")
                else:
                    self._q("UPDATE gift_invites SET used_by=?,used_at=? WHERE code=? AND used_by IS NULL",
                            (uid,self.now(),code))
                    self._grant(uid,dict(days=5,pages=100,math=False,cad=False,gifts=0))
                    # Expired balances must NOT reappear with a gift: grant exactly 100 pages.
                    self._q("UPDATE subs SET pages_left=100 WHERE user_id=?", (uid,))
                    result=(True,"ok")
                self._q("COMMIT")
                return result
            except Exception:
                self._q("ROLLBACK")
                raise

    def gifts_stats(self, uid:int)->dict:
        s=self.sub(uid)
        r=self._one("""SELECT COUNT(*) issued,COALESCE(SUM(CASE WHEN used_by IS NOT NULL THEN 1 ELSE 0 END),0) used
                        FROM gift_invites WHERE sender_id=?""",(uid,))
        return {"left":s.get("gift_left",0),"issued":r["issued"],"used":r["used"]}

    # ---------------------------------------------------------------- статистика менеджера
    def confirm_sale(self, sale_id: int) -> bool:
        """Администратор подтверждает получение денег вручную (действие снаружи DB)."""
        if sale_id <= 0:
            return False
        cur = self._q("UPDATE sales SET confirmed=1 WHERE id=? AND confirmed=0 AND price>0", (sale_id,))
        return cur.rowcount == 1

    def manager_stats(self, manager_id: int, since: float = 0) -> dict:
        refs = self._one("SELECT COUNT(*) c FROM users WHERE referrer=?", (manager_id,))["c"]
        s = self._one("""SELECT COUNT(*) n, COALESCE(SUM(CASE WHEN confirmed=1 THEN price ELSE 0 END),0) revenue,
                         COALESCE(SUM(CASE WHEN confirmed=1 THEN commission ELSE 0 END),0) commission,
                         COALESCE(SUM(CASE WHEN confirmed=1 AND paid=0 THEN commission ELSE 0 END),0) unpaid,
                         SUM(CASE WHEN confirmed=0 THEN 1 ELSE 0 END) pending
                         FROM sales WHERE manager_id=? AND ts>=?""", (manager_id, since))
        buyers = self._one("SELECT COUNT(DISTINCT user_id) c FROM sales WHERE manager_id=? AND ts>=?",
                           (manager_id, since))["c"]
        return dict(referrals=refs, sales=s["n"], buyers=buyers, revenue=s["revenue"],
                    commission=s["commission"], unpaid=s["unpaid"], pending=s["pending"] or 0)

    def mark_paid(self, manager_id: int) -> int:
        """Отмечает все неоплаченные комиссии менеджера выплаченными; возвращает сумму."""
        with self.lock:
            amount = self._one("SELECT COALESCE(SUM(commission),0) a FROM sales WHERE manager_id=? AND paid=0 AND confirmed=1",
                               (manager_id,))["a"]
            self._q("UPDATE sales SET paid=1 WHERE manager_id=? AND paid=0 AND confirmed=1", (manager_id,))
            return amount

    def recent_sales(self, manager_id: int | None = None, limit: int = 15) -> list[dict]:
        if manager_id is None:
            return self._all("SELECT * FROM sales ORDER BY ts DESC LIMIT ?", (limit,))
        return self._all("SELECT * FROM sales WHERE manager_id=? ORDER BY ts DESC LIMIT ?", (manager_id, limit))

    def totals(self) -> dict:
        u = self._one("SELECT COUNT(*) c, SUM(terms) t FROM users")
        act = self._one("SELECT COUNT(*) c FROM subs WHERE expires_at>? AND pages_left>0", (self.now(),))
        s = self._one("SELECT COUNT(*) n, COALESCE(SUM(CASE WHEN confirmed=1 THEN price ELSE 0 END),0) r FROM sales")
        return dict(users=u["c"], accepted=u["t"] or 0, active_subs=act["c"], ref_sales=s["n"], ref_revenue=s["r"])

    # ---------------------------------------------------------------- шрифты / тетради
    def add_font(self, font_id: str, owner: int, name: str, path: str):
        self._q("INSERT OR REPLACE INTO fonts VALUES(?,?,?,?,?)", (font_id, owner, name, path, self.now()))

    def user_fonts(self, owner: int) -> list[dict]:
        return self._all("SELECT * FROM fonts WHERE owner_id=? ORDER BY created_at", (owner,))

    def font(self, font_id: str) -> dict | None:
        return self._one("SELECT * FROM fonts WHERE id=?", (font_id,))

    def delete_font(self, font_id: str, owner: int) -> str | None:
        f = self._one("SELECT * FROM fonts WHERE id=? AND owner_id=?", (font_id, owner))
        if f:
            self._q("DELETE FROM fonts WHERE id=?", (font_id,))
            return f["path"]
        return None

    def set_notebook(self, uid: int, path: str, layout_json: str):
        self._q("INSERT OR REPLACE INTO notebooks VALUES(?,?,?,?)", (uid, path, layout_json, self.now()))

    def notebook(self, uid: int) -> dict | None:
        return self._one("SELECT * FROM notebooks WHERE user_id=?", (uid,))

    def clear_notebook(self, uid: int) -> str | None:
        n = self.notebook(uid)
        self._q("DELETE FROM notebooks WHERE user_id=?", (uid,))
        return n["path"] if n else None
