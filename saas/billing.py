"""Prepaid 30-day entitlements. Only verified settlements can extend a term."""
from __future__ import annotations

import hashlib
import re
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError

from .accounts import ADMIN, Denied, audit, database, require_user
from .plan_catalog import PlanConflict, read_plans

TERM = 30 * 86400
CST = timezone(timedelta(hours=8))


def month():
    return datetime.now(CST).strftime('%Y-%m')


def current_plan(owner, now=None):
    if now is None:
        now = int(time.time())
    if owner['valid_until'] > now:
        return owner['plan']
    return owner['gift_plan'] if owner['gift_until'] > now else 'free'


def limits(config, slot, debit=False):
    """An AI invocation is reserved once, including when initiated by the scheduler."""
    with database() as db:
        lock = ' FOR UPDATE' if debit else ''
        owner = db.execute('SELECT * FROM owners WHERE slot=%s AND active=1' + lock, (slot,)).fetchone()
        if slot == ADMIN or not owner or owner['temporary']:
            raise Denied('工作区当前不可用。')
        plan = config.plans[current_plan(owner)]
        period = month()
        row = db.execute('SELECT ai FROM ai_usage WHERE slot=%s AND month=%s', (slot, period)).fetchone()
        used = row['ai'] if row else 0
        if debit:
            if used >= plan.ai:
                raise Denied('本月 AI 调用额度已用完，请在「我的账号」中查看套餐。')
            db.execute('''INSERT INTO ai_usage(slot,month,ai) VALUES(%s,%s,1)
                          ON DUPLICATE KEY UPDATE ai=ai+1''', (slot, period))
            used += 1
        return {'accounts': plan.accounts, 'storage': plan.gib * 1024**3, 'ai': plan.ai, 'used': used}


def expire_transfers(db, now):
    db.execute("""UPDATE orders SET status='expired' WHERE status='pending' AND created<=%s
                  AND (channel='transfer' OR checkout IS NULL)""", (now - 86400,))


def orders_for(slot, page=0, query=''):
    with database(write=True) as db:
        expire_transfers(db, int(time.time()))
        if slot == ADMIN:
            return db.execute("""SELECT o.*,u.login FROM orders o JOIN owners u ON u.slot=o.slot
                WHERE INSTR(LOWER(CONCAT_WS(' ',o.id,u.login,o.reference,o.refund_ref)),LOWER(%s))>0
                ORDER BY (o.status='pending') DESC, o.created DESC, o.seq DESC LIMIT 21 OFFSET %s""",
                              (query.strip(), page * 20)).fetchall()
        return db.execute("""SELECT * FROM orders WHERE slot=%s ORDER BY (status='pending') DESC,
                             created DESC, seq DESC LIMIT 21 OFFSET %s""", (slot, page * 20)).fetchall()


def new_order(config, slot, token, plan, nonce, *, expected_revision='', expected_cents='', retry_order=None):
    if slot == ADMIN or config.payment == 'off' or plan not in ('pro', 'business'):
        raise Denied('该套餐暂时无法购买，请刷新页面或联系管理员。')
    channel = config.payment
    if channel == 'stripe' and '_test_' in config.stripe_key:
        channel = 'stripe_test'
    if retry_order is not None:
        if config.payment != 'stripe' or not re.fullmatch(r'J[A-F0-9]{24}', retry_order):
            raise Denied('请从会员中心重新打开待付款订单。')
        order_id = retry_order
    else:
        if not re.fullmatch('[a-f0-9]{32}', nonce):
            raise Denied('订单请求已失效，请刷新会员中心。')
        order_id = 'J' + hashlib.sha256(f'{slot}:{nonce}:{plan}'.encode()).hexdigest()[:24].upper()
    now = int(time.time())
    with database(write=True) as db:
        user = require_user(db, slot, token)
        if not user['workspace'] or user['gift_until'] > now:
            raise Denied('工作台尚未分配或当前仍有赠送权益，暂不能购买。')
        expire_transfers(db, now)
        if current_plan(user, now) not in ('free', plan):
            raise Denied('当前订阅仍在有效期内，只能续费相同套餐。到期后可切换。')
        existing = db.execute('SELECT * FROM orders WHERE id=%s', (order_id,)).fetchone()
        if existing:
            if (existing['slot'] != slot or existing['plan'] != plan or existing['channel'] != channel
                    or existing['status'] != 'pending'):
                raise Denied('订单状态已更新，请返回订阅中心查看。')
            return existing
        if retry_order is not None:
            raise Denied('请从会员中心重新打开待付款订单。')
        # Catalog edits and new orders share the same database writer lock. The snapshot
        # must match the quote rendered to this member, including any deployment price.
        offer = read_plans(db)[plan]
        if expected_revision != str(offer.revision) or expected_cents != str(offer.cents):
            raise PlanConflict('方案信息已更新。请返回会员中心核对最新价格与额度，再次下单。')
        pending = db.execute("SELECT * FROM orders WHERE slot=%s AND status='pending'", (slot,)).fetchone()
        if pending:
            if (pending['plan'] == plan and pending['channel'] == channel
                    and pending['cents'] == offer.cents and pending['plan_name'] == offer.name):
                return pending
            raise Denied('已有待付款订单，请先返回会员中心查看。')
        if db.execute('SELECT count(*) AS total FROM orders WHERE slot=%s AND created>%s', (slot, now - 3600)).fetchone()['total'] >= 12:
            raise Denied('下单过于频繁，请稍后再试。')
        db.execute('''INSERT INTO orders(id,slot,plan,plan_name,cents,channel,created,instructions)
                      VALUES(%s,%s,%s,%s,%s,%s,%s,%s)''', (order_id, slot, plan, offer.name, offer.cents,
                        channel, now, config.instructions if channel == 'transfer' else ''))
        audit(db, slot, '创建订单', slot, order_id)
        return db.execute('SELECT * FROM orders WHERE id=%s', (order_id,)).fetchone()


def settle(db, order, reference, actor):
    if order['status'] == 'paid' and order['reference'] == reference:
        return
    if order['status'] != 'pending':
        raise Denied('订单已关闭，请核对流水。')
    now = int(time.time())
    slot = order['slot']
    user = db.execute('SELECT * FROM owners WHERE slot=%s', (slot,)).fetchone()
    if current_plan(user, now) not in ('free', order['plan']):
        raise Denied('套餐已变更，请人工核对。')
    ends = max(now, user['valid_until']) + TERM
    try:
        db.execute("""UPDATE orders SET status='paid',reference=%s,paid=%s,ends=%s,checkout_url=NULL
                      WHERE id=%s""", (reference, now, ends, order['id']))
    except IntegrityError:
        raise Denied('此流水号已核销。') from None
    db.execute('UPDATE owners SET plan=%s,valid_until=%s WHERE slot=%s', (order['plan'], ends, slot))
    audit(db, actor, '收款并开通', slot, order['id'])


def refund(db, order, cumulative, actor, refund_ref=None):
    """Stripe reports a cumulative total. Ignore older partial-refund deliveries."""
    if order['status'] not in ('paid', 'refunded') or not 0 < cumulative <= order['cents']:
        raise Denied('退款金额或订单状态异常。')
    if cumulative <= order['refunded']:
        return
    full = cumulative == order['cents']
    try:
        db.execute('UPDATE orders SET status=%s,refunded=%s,refund_ref=%s WHERE id=%s',
                   ('refunded' if full else 'paid', cumulative, refund_ref, order['id']))
    except IntegrityError:
        raise Denied('此退款流水已使用。') from None
    if full:
        # Rebuild from remaining paid terms. Do not remove a later, independent subscription.
        plan, end = 'free', 0
        for row in db.execute("""SELECT plan,paid FROM orders WHERE slot=%s AND status='paid'
                                 ORDER BY paid,seq""", (order['slot'],)):
            plan, end = row['plan'], max(end, row['paid']) + TERM
        db.execute('UPDATE owners SET plan=%s,valid_until=%s WHERE slot=%s', (plan, end, order['slot']))
    audit(db, actor, '全额退款' if full else '部分退款', order['slot'], order['id'])


def transfer_action(config, slot, token, form):
    now = int(time.time())
    action = form.get('action')
    with database(write=True) as db:
        require_user(db, slot, token, form.get('current', '') if slot == ADMIN else None)
        expire_transfers(db, now)
        row = db.execute("SELECT * FROM orders WHERE id=%s AND channel='transfer'", (form.get('order'),)).fetchone()
        if not row or (slot != ADMIN and slot != row['slot']):
            raise Denied('找不到该订单。')
        if action == 'cancel' and row['status'] == 'pending':
            db.execute("UPDATE orders SET status='cancelled' WHERE id=%s", (row['id'],))
            audit(db, slot, '关闭订单', row['slot'], row['id'])
            return
        if slot != ADMIN or config.payment != 'transfer':
            raise Denied('无权操作该订单。')
        ref = form.get('reference', '').strip().upper()
        if not re.fullmatch(r'[A-Z0-9._/-]{6,80}', ref) or form.get('amount') != str(row['cents']):
            raise Denied('请核对实际银行流水号与金额（单位：分）。')
        if action == 'settle':
            settle(db, row, 'bank:' + ref, ADMIN)
        elif action == 'refund' and row['status'] == 'paid':
            refund(db, row, row['cents'], ADMIN, 'bank:' + ref)
        else:
            raise Denied('当前订单不能执行此操作。')


def operations(page=None):
    with database(write=page is None) as db:
        if page is not None:
            return db.execute('SELECT * FROM audit ORDER BY id DESC LIMIT 41 OFFSET %s', (page * 40,)).fetchall()
        now = int(time.time())
        expire_transfers(db, now)
        stats = db.execute('''SELECT COALESCE(sum(CASE WHEN status='paid' AND channel!='stripe_test'
            THEN cents-refunded ELSE 0 END),0) AS net, COUNT(CASE WHEN status='pending' THEN 1 END) AS pending
            FROM orders''').fetchone()
        return stats
