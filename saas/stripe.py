"""Stripe hosted Checkout, one-time CNY payments (no card data in J-hub)."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
from urllib.parse import urlsplit

import httpx

from .accounts import Denied, audit, database
from .billing import refund, settle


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
        response = httpx.post('https://api.stripe.com/v1/checkout/sessions', data=data,
                              headers={'Idempotency-Key': order['id'], 'Stripe-Version': '2024-06-20',
                                       'Authorization': 'Bearer ' + config.stripe_key},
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
            if (obj.get('id') != order['checkout'] or obj.get('client_reference_id') != order['id']
                    or obj.get('mode') != 'payment' or obj.get('currency') != 'cny'
                    or obj.get('amount_total') != order['cents']):
                raise Denied('支付订单校验失败。')
            if kind == 'checkout.session.expired':
                if order['status'] == 'pending' and obj.get('status') == 'expired':
                    db.execute("UPDATE orders SET status='expired',checkout_url=NULL WHERE id=%s", (order['id'],))
                    audit(db, channel, '支付会话过期', order['slot'], order['id'])
            elif (obj.get('payment_status') == 'paid' and obj.get('status') == 'complete'
                  and isinstance(intent, str) and re.fullmatch(r'pi_[a-zA-Z0-9_]+', intent)):
                if order['status'] != 'refunded':
                    settle(db, order, intent, channel)
            else:
                raise Denied('付款尚未完成。')
        db.execute('INSERT INTO payment_events VALUES(%s,%s,%s)', (event_id, now, order['id']))
