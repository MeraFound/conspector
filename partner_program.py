"""Партнёрский PR и атомарный учёт Telegram Stars.

Ручной учёт KZT оставлен для регрессии старых продаж, но отключён в публичном боте.
Выплаты партнёрам только после фактического перечисления владельцем.
Тарифы и проценты фиксируются в снимке заказа при создании, целые тенге.
"""
from __future__ import annotations

import json
import re
import secrets

import config

SALEABLE_PLANS = ('d7', 'd20', 'd30', 'd30m', 'd30c', 'd365')
PARTNER_SCHEMA = """
CREATE TABLE IF NOT EXISTS pr_partners (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    telegram_id INTEGER,
    code TEXT NOT NULL UNIQUE,
    active INTEGER NOT NULL DEFAULT 1,
    discount_bp INTEGER NOT NULL DEFAULT 3000,
    commission_bp INTEGER NOT NULL DEFAULT 1800,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS pr_attributions (
    user_id INTEGER PRIMARY KEY,
    partner_id INTEGER NOT NULL REFERENCES pr_partners(id),
    attributed_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pr_attributions_partner ON pr_attributions(partner_id);
CREATE TABLE IF NOT EXISTS purchase_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    plan_code TEXT NOT NULL,
    plan_snapshot TEXT NOT NULL,
    partner_id INTEGER,
    original_kzt INTEGER NOT NULL,
    discount_kzt INTEGER NOT NULL,
    payable_kzt INTEGER NOT NULL,
    commission_kzt INTEGER NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('pending','confirmed','cancelled','refunded')),
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    confirmed_at REAL,
    confirmed_by INTEGER,
    commission_paid_at REAL,
    refunded_at REAL
);
CREATE INDEX IF NOT EXISTS idx_orders_user ON purchase_orders(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_orders_partner ON purchase_orders(partner_id,state,commission_paid_at);
CREATE INDEX IF NOT EXISTS idx_orders_state ON purchase_orders(state,created_at);
CREATE TABLE IF NOT EXISTS star_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    plan_code TEXT NOT NULL,
    plan_snapshot TEXT NOT NULL,
    partner_id INTEGER,
    manager_id INTEGER,
    base_stars INTEGER NOT NULL,
    discount_stars INTEGER NOT NULL,
    payable_stars INTEGER NOT NULL CHECK(payable_stars > 0),
    pr_commission_stars INTEGER NOT NULL DEFAULT 0,
    manager_commission_stars INTEGER NOT NULL DEFAULT 0,
    invoice_payload TEXT UNIQUE,
    telegram_charge_id TEXT UNIQUE,
    status TEXT NOT NULL CHECK(status IN ('pending','confirmed','refunded','cancelled')),
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    paid_at REAL,
    payout_paid_at REAL,
    refunded_at REAL
);
CREATE INDEX IF NOT EXISTS idx_star_orders_user ON star_orders(user_id,status);
CREATE INDEX IF NOT EXISTS idx_star_orders_partner ON star_orders(partner_id,status,payout_paid_at);
CREATE INDEX IF NOT EXISTS idx_star_orders_manager ON star_orders(manager_id,status);
CREATE TABLE IF NOT EXISTS pr_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    subject_id INTEGER NOT NULL,
    details TEXT,
    ts REAL NOT NULL
);
"""


def _percent_of(amount: int, bp: int) -> int:
    """Rounding half-up, deterministic without floats; all numbers positive."""
    if amount < 0 or not 0 <= bp <= 10000:
        raise ValueError('invalid percentage')
    return (amount * bp + 5000) // 10000


class PartnerMixin:
    def _require_owner(self, actor_id: int):
        if not self.is_primary_admin(actor_id):
            raise PermissionError('Только главный администратор управляет PR и платежами')

    def create_partner(self, name: str, actor_id: int, telegram_id: int | None = None) -> dict:
        self._require_owner(actor_id)
        name = ' '.join(str(name).strip().split())
        if not 2 <= len(name) <= 80:
            raise ValueError('Название партнёра: от 2 до 80 символов')
        if telegram_id is not None and (type(telegram_id) is not int or telegram_id <= 0):
            raise ValueError('Некорректный Telegram ID')
        with self.lock:
            for _ in range(5):
                code = secrets.token_urlsafe(9).replace('-', 'A').replace('_', 'B').upper()[:12]
                if not self._one('SELECT 1 FROM pr_partners WHERE code=?', (code,)):
                    break
            self._q('INSERT INTO pr_partners(name,telegram_id,code,created_at) VALUES(?,?,?,?)',
                    (name, telegram_id, code, self.now()))
            row = self._one('SELECT * FROM pr_partners WHERE code=?', (code,))
            self._pr_audit(actor_id, 'partner_create', row['id'], name)
            return row

    def _pr_audit(self, actor_id, action, subject_id, details=''):
        self._q('INSERT INTO pr_audit(actor_id,action,subject_id,details,ts) VALUES(?,?,?,?,?)',
                (actor_id, action, subject_id, str(details)[:500], self.now()))

    def partners(self):
        return self._all('SELECT * FROM pr_partners ORDER BY id DESC')

    def partner_by_id(self, partner_id: int):
        return self._one('SELECT * FROM pr_partners WHERE id=?', (partner_id,))

    def partner_by_code(self, code: str):
        return self._one('SELECT * FROM pr_partners WHERE code=?', (code.upper().strip(),))

    def partner_link(self, partner_id: int) -> str | None:
        p = self.partner_by_id(partner_id)
        return f'https://t.me/{config.BOT_USERNAME}?start=pr_{p["code"]}' if p else None

    def toggle_partner(self, partner_id: int, active: bool, actor_id: int):
        self._require_owner(actor_id)
        with self.lock:
            cur = self._q('UPDATE pr_partners SET active=? WHERE id=?', (int(bool(active)), partner_id))
            if cur.rowcount:
                # Do NOT cancel an in-flight invoice: pre-checkout may have
                # already been approved, and Telegram can still charge the user.
                # Disallow fresh pre-checkouts below; always honor a valid
                # successful_payment for an already-issued invoice.
                self._pr_audit(actor_id, 'partner_enable' if active else 'partner_disable', partner_id)
            return cur.rowcount == 1

    def attach_partner(self, uid: int, code: str) -> bool:
        """First-touch PR link; cannot overwrite sales manager or existing PR attribution."""
        if not re.fullmatch('[A-Za-z0-9]{8,24}', str(code or '')):
            return False
        with self.lock:
            self._q('BEGIN IMMEDIATE')
            try:
                p = self.partner_by_code(code)
                u = self.ensure_user(uid)
                denied = (not p or not p['active'] or self.is_staff(uid) or
                          p['telegram_id'] == uid or u['referrer'] is not None or
                          self._one('SELECT 1 FROM pr_attributions WHERE user_id=?', (uid,)) or
                          self._one("SELECT 1 FROM purchase_orders WHERE user_id=? AND state='confirmed' LIMIT 1", (uid,)) or
                          self._one('SELECT 1 FROM sales WHERE user_id=? AND confirmed=1 LIMIT 1', (uid,)) or
                          self._one("SELECT 1 FROM star_orders WHERE user_id=? AND status='confirmed' LIMIT 1", (uid,)))
                if denied:
                    self._q('ROLLBACK')
                    return False
                self._q('INSERT INTO pr_attributions(user_id,partner_id,attributed_at) VALUES(?,?,?)',
                        (uid, p['id'], self.now()))
                # Prevent an earlier full-price unpaid quote bypassing the new discount.
                self._q("UPDATE purchase_orders SET state='cancelled' WHERE user_id=? AND state='pending'", (uid,))
                self._q("UPDATE star_orders SET status='cancelled' WHERE user_id=? AND status='pending'", (uid,))
                self._q('COMMIT')
                return True
            except BaseException:
                self._q('ROLLBACK')
                raise

    def user_partner(self, uid: int, *, active_only: bool = True):
        q = """SELECT p.* FROM pr_attributions a JOIN pr_partners p ON p.id=a.partner_id
               WHERE a.user_id=?""" + (' AND p.active=1' if active_only else '')
        return self._one(q, (uid,))

    def quote(self, uid: int, plan_code: str) -> dict:
        if plan_code not in SALEABLE_PLANS:
            raise ValueError('Этот тариф нельзя купить')
        plan = config.PLANS[plan_code].copy()
        original = int(plan['price'])
        p = self.user_partner(uid)
        discount = _percent_of(original, p['discount_bp']) if p else 0
        payable = original - discount
        commission = _percent_of(payable, p['commission_bp']) if p else 0
        return dict(plan_code=plan_code, plan=plan, original_kzt=original,
                    discount_kzt=discount, payable_kzt=payable,
                    commission_kzt=commission, partner_id=p['id'] if p else None)

    # -------------------------- Telegram Stars (XTR): public checkout
    def star_order(self, uid: int, plan_code: str) -> dict:
        if plan_code not in SALEABLE_PLANS:
            raise ValueError('Неизвестный платный тариф')
        base = config.STAR_PRICES[plan_code]
        if base <= 0:
            raise ValueError('Для этого тарифа владелец ещё не установил цену в Telegram Stars')
        with self.lock:
            self._q('BEGIN IMMEDIATE')
            try:
                u = self.ensure_user(uid)
                if not u['terms']:
                    raise ValueError('Сначала примите условия сервиса через /start')
                if self.is_staff(uid):
                    raise ValueError('Для сотрудников покупка недоступна')
                existing = self._one("""SELECT * FROM star_orders WHERE user_id=? AND plan_code=?
                    AND status='pending' AND expires_at>? ORDER BY id DESC LIMIT 1""",
                    (uid,plan_code,self.now()))
                if existing:
                    self._q('COMMIT'); return existing
                count = self._one("""SELECT COUNT(*) n FROM star_orders WHERE user_id=?
                    AND status='pending' AND expires_at>?""",(uid,self.now()))['n']
                if count >= 3:
                    raise ValueError('Не более трёх ожидающих заказов')
                p = self.user_partner(uid)
                manager = u['referrer'] if (not p and u['referrer'] and self.is_manager(u['referrer'])) else None
                discount = _percent_of(base, 3000) if p else 0
                payable = base - discount
                if payable < 1:
                    raise ValueError('Цена после скидки должна быть не меньше 1 Star')
                pr_comm = _percent_of(payable,1800) if p else 0
                mgr_comm = _percent_of(payable,3000) if manager else 0
                plan = config.PLANS[plan_code].copy()
                self._q("""INSERT INTO star_orders(user_id,plan_code,plan_snapshot,partner_id,manager_id,
                    base_stars,discount_stars,payable_stars,pr_commission_stars,
                    manager_commission_stars,status,created_at,expires_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (uid,plan_code,json.dumps(plan,ensure_ascii=False),p['id'] if p else None,
                     manager,base,discount,payable,pr_comm,mgr_comm,'pending',self.now(),self.now()+86400))
                oid=self._one('SELECT last_insert_rowid() id')['id']
                payload='CS18_'+str(oid)+'_'+secrets.token_urlsafe(12)
                self._q('UPDATE star_orders SET invoice_payload=? WHERE id=?',(payload,oid))
                o=self._one('SELECT * FROM star_orders WHERE id=?',(oid,))
                self._q('COMMIT')
                return o
            except BaseException:
                self._q('ROLLBACK'); raise

    def star_order_by_payload(self, payload: str):
        return self._one('SELECT * FROM star_orders WHERE invoice_payload=?',(payload,))

    def star_precheckout(self, uid: int, payload: str, currency: str, amount: int) -> bool:
        o=self.star_order_by_payload(payload)
        return bool(o and o['user_id']==uid and o['status']=='pending'
            and o['expires_at']>self.now() and currency=='XTR'
            and o['payable_stars']==amount
            and (o['partner_id'] is None or
                 (p := self.partner_by_id(o['partner_id'])) and p['active']))

    def star_success(self, uid: int, payload: str, charge_id: str, currency: str, amount: int) -> bool:
        """Only call on Telegram successful_payment update; exactly-once grant.
        True=granted now, False=already processed same payment. Reject mismatches.
        """
        if not charge_id or len(charge_id)>256 or currency!='XTR':
            raise ValueError('Некорректные платёжные реквизиты')
        with self.lock:
            self._q('BEGIN IMMEDIATE')
            try:
                o=self.star_order_by_payload(payload)
                if not o or o['user_id']!=uid or o['payable_stars']!=amount:
                    raise ValueError('Платёж не соответствует заказу')
                if o['status']=='confirmed' and o['telegram_charge_id']==charge_id:
                    self._q('COMMIT');return False
                if o['status']!='pending':
                    raise ValueError('Заказ закрыт, требуется проверка платежа')
                exists=self._one('SELECT id FROM star_orders WHERE telegram_charge_id=?',(charge_id,))
                if exists:
                    raise ValueError('Этот идентификатор оплаты уже использован')
                self._grant(uid,json.loads(o['plan_snapshot']))
                self._q("""UPDATE star_orders SET status='confirmed',telegram_charge_id=?,paid_at=?
                           WHERE id=? AND status='pending'""",(charge_id,self.now(),o['id']))
                self._pr_audit(uid,'stars_payment_confirmed',o['id'],str(amount))
                self._q('COMMIT');return True
            except BaseException:
                self._q('ROLLBACK');raise

    def star_order_by_id(self, order_id: int):
        return self._one('SELECT * FROM star_orders WHERE id=?',(order_id,))

    def stars_orders_for_user(self, uid: int, limit=8):
        return self._all('SELECT * FROM star_orders WHERE user_id=? ORDER BY id DESC LIMIT ?', (uid,limit))

    def stars_recent_orders(self, limit=12):
        return self._all('SELECT * FROM star_orders ORDER BY id DESC LIMIT ?', (limit,))

    def star_partner_stats(self, partner_id: int):
        return self._one("""SELECT COUNT(*) n, COALESCE(SUM(payable_stars),0) revenue,
          COALESCE(SUM(pr_commission_stars),0) commission,
          COALESCE(SUM(CASE WHEN payout_paid_at IS NULL THEN pr_commission_stars ELSE 0 END),0) unpaid
          FROM star_orders WHERE partner_id=? AND status='confirmed'""", (partner_id,))

    def star_manager_stats(self, manager_id: int):
        return self._one("""SELECT COUNT(*) n, COALESCE(SUM(payable_stars),0) revenue,
             COALESCE(SUM(manager_commission_stars),0) commission,
             COALESCE(SUM(CASE WHEN payout_paid_at IS NULL THEN manager_commission_stars ELSE 0 END),0) unpaid
             FROM star_orders WHERE manager_id=? AND status='confirmed'""",(manager_id,))

    def star_mark_manager_paid(self, manager_id: int, actor_id: int) -> int:
        self._require_owner(actor_id)
        with self.lock:
            self._q('BEGIN IMMEDIATE')
            try:
                if not self.is_manager(manager_id):
                    raise ValueError('Менеджер не найден')
                stats=self.star_manager_stats(manager_id)
                self._q("""UPDATE star_orders SET payout_paid_at=? WHERE manager_id=?
                    AND status='confirmed' AND payout_paid_at IS NULL""",
                    (self.now(),manager_id))
                self._pr_audit(actor_id,'stars_manager_payout_recorded',manager_id,str(stats['unpaid']))
                self._q('COMMIT');return stats['unpaid']
            except BaseException:
                self._q('ROLLBACK');raise

    def star_mark_partner_paid(self, partner_id: int, actor_id: int) -> int:
        self._require_owner(actor_id)
        with self.lock:
            self._q('BEGIN IMMEDIATE')
            try:
                stats=self.star_partner_stats(partner_id)
                if not self.partner_by_id(partner_id):
                    raise ValueError('Неизвестный партнёр')
                self._q("""UPDATE star_orders SET payout_paid_at=? WHERE partner_id=?
                    AND status='confirmed' AND payout_paid_at IS NULL""",
                    (self.now(),partner_id))
                self._pr_audit(actor_id,'stars_payout_recorded',partner_id,str(stats['unpaid']))
                self._q('COMMIT');return stats['unpaid']
            except BaseException:
                self._q('ROLLBACK');raise

    def star_mark_refunded(self, order_id: int, actor_id: int) -> bool:
        """Call only after Telegram Bot API refund_star_payment succeeded."""
        self._require_owner(actor_id)
        with self.lock:
            self._q('BEGIN IMMEDIATE')
            try:
                o=self.star_order_by_id(order_id)
                if not o or o['status']!='confirmed' or o['payout_paid_at'] is not None:
                    self._q('ROLLBACK');return False
                self._q("UPDATE star_orders SET status='refunded',refunded_at=? WHERE id=?",
                         (self.now(),order_id))
                self._pr_audit(actor_id,'stars_refunded',order_id)
                self._q('COMMIT');return True
            except BaseException:
                self._q('ROLLBACK');raise

    def create_order(self, uid: int, plan_code: str) -> dict:
        with self.lock:
            self._q('BEGIN IMMEDIATE')
            try:
                self.ensure_user(uid)
                if self.is_staff(uid):
                    raise ValueError('Сотрудникам покупка не требуется')
                # Repeated clicks reuse a pending order for the same plan (up to 24h).
                existing = self._one("""SELECT * FROM purchase_orders
                    WHERE user_id=? AND plan_code=? AND state='pending' AND expires_at>?
                    ORDER BY id DESC LIMIT 1""", (uid,plan_code,self.now()))
                if existing:
                    self._q('COMMIT')
                    return existing
                count = self._one("""SELECT COUNT(*) n FROM purchase_orders
                    WHERE user_id=? AND state='pending' AND expires_at>?""", (uid,self.now()))['n']
                if count >= 3:
                    raise ValueError('Можно иметь не более трёх ожидающих оплату заказов')
                q = self.quote(uid,plan_code)
                self._q("""INSERT INTO purchase_orders(
                    user_id,plan_code,plan_snapshot,partner_id,original_kzt,discount_kzt,
                    payable_kzt,commission_kzt,state,created_at,expires_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                    (uid,plan_code,json.dumps(q['plan'],ensure_ascii=False),q['partner_id'],
                     q['original_kzt'],q['discount_kzt'],q['payable_kzt'],q['commission_kzt'],
                     'pending',self.now(),self.now()+86400))
                order = self._one('SELECT * FROM purchase_orders WHERE id=last_insert_rowid()')
                self._q('COMMIT')
                return order
            except BaseException:
                self._q('ROLLBACK')
                raise

    def order(self, order_id: int):
        return self._one('SELECT * FROM purchase_orders WHERE id=?', (order_id,))

    def recent_orders(self, limit=12):
        return self._all('SELECT * FROM purchase_orders ORDER BY id DESC LIMIT ?', (int(limit),))

    def orders_for_user(self, uid, limit=8):
        return self._all('SELECT * FROM purchase_orders WHERE user_id=? ORDER BY id DESC LIMIT ?', (uid,limit))

    def approve_order(self, order_id: int, actor_id: int) -> str | None:
        """Only owner after checking actual Kaspi transfer.

        Atomically records the confirmed sale and ISSUES a one-use key;
        user's subscription is granted separately at /activate.
        Returns new key or None for non-pending/expired order.
        """
        self._require_owner(actor_id)
        with self.lock:
            self._q('BEGIN IMMEDIATE')
            try:
                o=self.order(order_id)
                if not o or o['state']!='pending' or o['expires_at']<=self.now():
                    self._q('ROLLBACK');return None
                plan=json.loads(o['plan_snapshot'])
                # Frozen discounted selling price is accounting only. Never let
                # the order key automatically grant a different tariff.
                key=self._insert_key(o['plan_code'],actor_id,plan)
                # Change order state within the same transaction as issuing key.
                self._q("""UPDATE purchase_orders SET state='confirmed',confirmed_at=?,confirmed_by=?,issued_key=?
                           WHERE id=? AND state='pending'""",(self.now(),actor_id,key,order_id))
                if o['partner_id'] is None:
                    u=self.user(o['user_id'])
                    if u and u['referrer'] and self.is_manager(u['referrer']):
                        pct=_percent_of(o['payable_kzt'],3000)
                        self._q("""INSERT INTO sales(manager_id,user_id,key,plan,price,commission,ts,confirmed)
                                   VALUES(?,?,?,?,?,?,?,1)""",
                                (u['referrer'],o['user_id'],key,o['plan_code'],o['payable_kzt'],pct,self.now()))
                self._pr_audit(actor_id,'kaspi_confirm_key_issued',order_id,str(o['payable_kzt']))
                self._q('COMMIT');return key
            except BaseException:
                self._q('ROLLBACK');raise

    def reissue_order_key(self, order_id: int, actor_id: int) -> str:
        """Reissue an expired, unused order key without new income/commission."""
        self._require_owner(actor_id)
        with self.lock:
            self._q('BEGIN IMMEDIATE')
            try:
                order=self.order(order_id)
                if not order or order['state']!='confirmed' or not order.get('issued_key'):
                    raise ValueError('Нужен уже подтверждённый заказ с ключом')
                prev=self._one('SELECT used_by,expires_at FROM keys WHERE key=?',
                               (order['issued_key'],))
                if not prev:
                    raise ValueError('Предыдущий ключ отсутствует; требуется ручной аудит')
                if prev['used_by'] is not None:
                    raise ValueError('Ключ уже активирован, повторная выдача запрещена')
                if prev['expires_at'] is None or prev['expires_at']>self.now():
                    raise ValueError('Предыдущий ключ ещё действует — повторная выдача запрещена')
                key=self._insert_key(order['plan_code'],actor_id,json.loads(order['plan_snapshot']))
                self._q('UPDATE keys SET expires_at=? WHERE key=?',
                        (self.now()-1,order['issued_key']))
                self._q('UPDATE purchase_orders SET issued_key=? WHERE id=?',(key,order_id))
                self._pr_audit(actor_id,'kaspi_key_reissued',order_id,'expired unused replacement')
                self._q('COMMIT')
                return key
            except BaseException:
                self._q('ROLLBACK');raise

    def cancel_order(self, order_id: int, actor_id: int) -> bool:
        with self.lock:
            o=self.order(order_id)
            if not o or (o['user_id'] != actor_id and not self.is_primary_admin(actor_id)):
                raise PermissionError('Чужой заказ')
            if o['state'] != 'pending':
                return False
            cur=self._q("UPDATE purchase_orders SET state='cancelled' WHERE id=? AND state='pending'",(order_id,))
            return cur.rowcount==1

    def refund_order(self, order_id: int, actor_id: int) -> bool:
        """Bookkeeping only: access recovery must be handled manually."""
        self._require_owner(actor_id)
        with self.lock:
            self._q('BEGIN IMMEDIATE')
            try:
                o=self.order(order_id)
                if not o or o['state']!='confirmed' or o['commission_paid_at'] is not None:
                    self._q('ROLLBACK')
                    return False
                self._q("UPDATE purchase_orders SET state='refunded', refunded_at=? WHERE id=?",
                        (self.now(),order_id))
                if o['partner_id'] is None:
                    self._q('DELETE FROM sales WHERE key=? AND paid=0', (f'ORDER-{order_id}',))
                self._pr_audit(actor_id,'order_refund',order_id)
                self._q('COMMIT')
                return True
            except BaseException:
                self._q('ROLLBACK')
                raise

    def partner_stats(self, partner_id: int):
        p=self.partner_by_id(partner_id)
        if not p:
            return None
        referrals=self._one('SELECT COUNT(*) n FROM pr_attributions WHERE partner_id=?',(partner_id,))['n']
        sums=self._one("""SELECT COUNT(*) n,COALESCE(SUM(payable_kzt),0) revenue,
            COALESCE(SUM(commission_kzt),0) commission,
            COALESCE(SUM(CASE WHEN commission_paid_at IS NULL THEN commission_kzt ELSE 0 END),0) unpaid
            FROM purchase_orders WHERE partner_id=? AND state='confirmed'""",(partner_id,))
        pending=self._one("SELECT COUNT(*) n FROM purchase_orders WHERE partner_id=? AND state='pending'",(partner_id,))['n']
        return dict(partner=p,referrals=referrals,confirmed=sums['n'],revenue=sums['revenue'],
                    commission=sums['commission'],unpaid=sums['unpaid'],pending=pending)

    def mark_partner_paid(self, partner_id: int, actor_id: int) -> int:
        """Only marks payout AFTER real bank transfer; does not transfer funds."""
        self._require_owner(actor_id)
        with self.lock:
            self._q('BEGIN IMMEDIATE')
            try:
                s=self.partner_stats(partner_id)
                if not s:
                    raise ValueError('Партнёр не найден')
                self._q("""UPDATE purchase_orders SET commission_paid_at=?
                    WHERE partner_id=? AND state='confirmed' AND commission_paid_at IS NULL""",
                    (self.now(),partner_id))
                self._pr_audit(actor_id,'partner_paid',partner_id,str(s['unpaid']))
                self._q('COMMIT')
                return s['unpaid']
            except BaseException:
                self._q('ROLLBACK')
                raise
