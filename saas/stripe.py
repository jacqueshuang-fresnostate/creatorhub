"""Stripe hosted Checkout, one-time CNY payments (no card data in J-hub)."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import time
from urllib.parse import urlsplit

import anyio
import httpx
from sqlalchemy.exc import SQLAlchemyError

from .accounts import ADMIN, Denied, audit, database, require_user
from .billing import refund, settle

SESSIONS = 'https://api.stripe.com/v1/checkout/sessions'
POLL_SECONDS = 300
BATCH_SIZE = 20
logger = logging.getLogger('uvicorn.error')


def _headers(config):
    return {'Stripe-Version': '2024-06-20', 'Authorization': 'Bearer ' + config.stripe_key}


class Retry(Exception):
    """A signed event arrived before its predecessor; ask Stripe to deliver again."""


def checkout(config, order, origin):
    if order['checkout']:
        return
    # Use a stable payload/idempotency key, including after a lost API response.
    back = origin + '/_hub/return'
    data = {
        'mode': 'payment', 'payment_method_types[0]': 'card',
        'client_reference_id': order['id'], 'metadata[jhub_order]': order['id'],
        'success_url': back, 'cancel_url': back,
        'line_items[0][quantity]': '1', 'line_items[0][price_data][currency]': 'cny',
        'line_items[0][price_data][unit_amount]': str(order['cents']),
        'line_items[0][price_data][product_data][name]': 'J-hub ' + order['plan_name'] + ' · 30 天',
    }
    try:
        # Keep the creation contract stable for idempotent retries across deployments.
        response = httpx.post(SESSIONS, data=data, headers={**_headers(config), 'Idempotency-Key': order['id']},
                              timeout=15, trust_env=False)
        response.raise_for_status()
        session = response.json()
        url = session['url']
        parsed = urlsplit(url)
        if (parsed.scheme != 'https' or parsed.netloc != 'checkout.stripe.com'
                or not isinstance(url, str) or not re.fullmatch(r'cs_[A-Za-z0-9_]+', session['id'])
                or session['livemode'] is not (order['channel'] == 'stripe')
                or session['amount_total'] != order['cents'] or session['currency'] != 'cny'
                or session['client_reference_id'] != order['id']):
            raise ValueError
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
        raise Denied('暂时无法打开收银台。订单已保存，请在订阅中心重试，不要重复付款。') from None
    with database(write=True) as db:
        db.execute("""UPDATE orders SET checkout=%s,checkout_url=%s WHERE id=%s AND status='pending'
                      AND checkout IS NULL""", (session['id'], url, order['id']))


def verify(config, payload, header, now):
    parts = [item.strip().partition('=') for item in header.split(',')]
    stamps = [value for key, _, value in parts if key == 't']
    if len(stamps) != 1 or not re.fullmatch('[0-9]{1,12}', stamps[0]) or abs(now - int(stamps[0])) > 300:
        raise Denied('签名时间无效。')
    message = stamps[0].encode() + b'.' + payload
    expected = hmac.new(config.stripe_signing.encode(), message, hashlib.sha256).hexdigest()
    if not any(key == 'v1' and hmac.compare_digest(expected.encode(), value.encode()) for key, _, value in parts):
        raise Denied('签名无效。')
    try:
        event = json.loads(payload)
        live = '_live_' in config.stripe_key
        if (event['livemode'] is not live or not re.fullmatch(r'evt_[A-Za-z0-9_]+', event['id'])
                or not isinstance(event['type'], str) or not isinstance(event['data']['object'], dict)):
            raise ValueError
        return event['id'], event['type'], event['data']['object'], 'stripe' if live else 'stripe_test'
    except (ValueError, KeyError, TypeError, RecursionError):
        raise Denied('无效的支付事件。') from None


def _apply_session(db, order, obj, actor, kind=None):
    """A webhook and a lookup can race. Both re-read the order under the writer lock."""
    metadata = obj.get('metadata')
    # Only a verified event envelope can supply a missing object-level environment.
    live = order['channel'] == 'stripe'
    if (obj.get('id') != order['checkout'] or obj.get('client_reference_id') != order['id']
            or not isinstance(metadata, dict) or metadata.get('jhub_order') != order['id']
            or obj.get('mode') != 'payment' or obj.get('currency') != 'cny'
            or obj.get('livemode', live if kind else None) is not live
            or type(obj.get('amount_total')) is not int or obj['amount_total'] != order['cents']):
        raise Denied('支付订单校验失败。')
    status, payment = obj.get('status'), obj.get('payment_status')
    if kind == 'checkout.session.completed' and status != 'complete':
        raise Denied('付款尚未完成。')
    if kind == 'checkout.session.expired' and status != 'expired':
        raise Denied('支付会话尚未过期。')
    if status == 'expired' and payment == 'unpaid':
        if order['status'] == 'pending':
            db.execute("UPDATE orders SET status='expired',checkout_url=NULL WHERE id=%s", (order['id'],))
            audit(db, actor, '支付会话过期', order['slot'], order['id'])
            return 'expired'
        return order['status']
    if status == 'complete' and payment == 'paid':
        intent = obj.get('payment_intent')
        if not isinstance(intent, str) or not re.fullmatch(r'pi_[a-zA-Z0-9_]+', intent):
            raise Denied('付款流水校验失败。')
        if order['status'] == 'refunded':
            return 'refunded'
        settle(db, order, intent, actor)
        return 'paid'
    if not kind and status in ('open', 'complete') and payment == 'unpaid':
        return order['status']
    raise Denied('支付状态无法确认，请核对 Stripe 记录。')


def _channel(config):
    return 'stripe' if '_live_' in config.stripe_key else 'stripe_test'


def _lookup(config, item, manual=False):
    # Never block the database writer on a network call. Fetch only a stored session ID.
    session_id = item['checkout']
    if not isinstance(session_id, str) or not re.fullmatch(r'cs_[A-Za-z0-9_]+', session_id):
        raise Denied('缺少可重查的 Stripe 会话。')
    try:
        response = httpx.get(f'{SESSIONS}/{session_id}', headers=_headers(config), timeout=8, trust_env=False)
        response.raise_for_status()
        obj = response.json()
        if not isinstance(obj, dict):
            raise TypeError
    except (httpx.HTTPError, TypeError, ValueError, RecursionError):
        raise Denied('Stripe 查单暂时失败，订单状态未变。请稍后重试。') from None
    with database(write=True) as db:
        order = db.execute('SELECT * FROM orders WHERE id=%s AND channel=%s',
                           (item['id'], _channel(config))).fetchone()
        if not order or order['checkout'] != session_id:
            raise Denied('订单已发生变化，请重新查询。')
        result = _apply_session(db, order, obj, ADMIN if manual else 'stripe-sync')
        if manual:
            audit(db, ADMIN, '重查 Stripe 订单', order['slot'], f"{order['id']} · {result}")
        return result


def recheck(config, token, form):
    if config.payment != 'stripe':
        raise Denied('Stripe 收款未开启。')
    with database() as db:
        require_user(db, ADMIN, token, form.get('current', ''))
        item = db.execute("""SELECT id,checkout FROM orders WHERE id=%s AND channel=%s
                             AND status='pending' AND checkout IS NOT NULL""",
                          (form.get('order'), _channel(config))).fetchone()
    if not item:
        raise Denied('没有可重查的待付款订单，请刷新订单列表。')
    return item['id'], _lookup(config, item, manual=True)


def _pending_batch(config, cursor):
    with database() as db:
        return db.execute("""SELECT id,seq,checkout FROM orders WHERE channel=%s AND status='pending'
                             AND checkout IS NOT NULL AND seq>%s AND created<=%s ORDER BY seq LIMIT %s""",
                          (_channel(config), cursor, int(time.time()) - 120, BATCH_SIZE)).fetchall()


async def reconcile_loop(config):
    """Bound polling, rotate through old sessions, and keep serving if Stripe is down."""
    cursor = 0
    while True:
        try:
            batch = await anyio.to_thread.run_sync(_pending_batch, config, cursor)
            for item in batch:
                try:
                    await anyio.to_thread.run_sync(_lookup, config, item)
                except (Denied, SQLAlchemyError) as exc:
                    logger.warning('Stripe 查单失败，保留原订单状态：%s (%s)', item['id'], type(exc).__name__)
            cursor = batch[-1]['seq'] if len(batch) == BATCH_SIZE else 0
        except SQLAlchemyError:
            logger.warning('读取待对账订单失败，稍后重试。')
        await anyio.sleep(POLL_SECONDS)


def webhook(config, payload, header):
    now = int(time.time())
    event_id, kind, obj, channel = verify(config, payload, header, now)
    if kind not in ('checkout.session.completed', 'checkout.session.expired', 'charge.refunded'):
        return
    with database(write=True) as db:
        if db.execute('SELECT 1 FROM payment_events WHERE event_id=%s', (event_id,)).fetchone():
            return
        intent = obj.get('payment_intent')
        if kind == 'charge.refunded':
            if not isinstance(intent, str) or not intent.startswith('pi_'):
                return
            order = db.execute('SELECT * FROM orders WHERE reference=%s AND channel=%s', (intent, channel)).fetchone()
            if not order:
                raise Retry
            if (obj.get('currency') != 'cny' or obj.get('amount') != order['cents']
                    or type(obj.get('amount_refunded')) is not int):
                raise Denied('退款校验失败。')
            refund(db, order, obj['amount_refunded'], channel)
        else:
            metadata = obj.get('metadata')
            if not isinstance(metadata, dict) or not isinstance(metadata.get('jhub_order'), str):
                return  # Another application sharing the merchant account.
            order = db.execute('SELECT * FROM orders WHERE id=%s AND channel=%s',
                               (metadata['jhub_order'], channel)).fetchone()
            if not order or not order['checkout']:
                raise Retry
            _apply_session(db, order, obj, channel, kind)
        db.execute('INSERT INTO payment_events VALUES(%s,%s,%s)', (event_id, now, order['id']))
