"""Offline billing regression tests. In-memory rows and simulated Stripe replies only."""
import hashlib
import hmac
import json
import sqlite3
import unittest
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from unittest.mock import patch

import anyio
import httpx
from sqlalchemy.exc import IntegrityError

from saas import accounts, billing, pages, stripe
from saas.plan_catalog import PlanConflict, read_plans
from saas.settings import Settings

NOW = 1_800_000_000
ORDER = 'J' + 'A' * 24
TOKEN = 'test-session'


class Store:
    """Subset of the SQL schema exercised by billing. SQLite is only a test double."""

    def __init__(self):
        self.connection = sqlite3.connect(':memory:')
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript("""
            CREATE TABLE owners(slot PRIMARY KEY,login,label,workspace,parent_slot,active DEFAULT 1,temporary DEFAULT 0,
                salt,verifier,plan DEFAULT 'free',valid_until DEFAULT 0,gift_plan,gift_until DEFAULT 0);
            CREATE TABLE sessions(digest,slot,expires);
            CREATE TABLE plans(code,name,cents,accounts,gib,ai,position,revision DEFAULT 1,seats DEFAULT 0);
            CREATE TABLE ai_usage(slot,month,ai);
            CREATE TABLE audit(created,actor,action,target,detail);
            CREATE TABLE payment_events(event_id PRIMARY KEY,received,order_id);
            CREATE TABLE orders(seq INTEGER PRIMARY KEY,id UNIQUE,slot,plan,plan_name,cents,channel,created,
                status DEFAULT 'pending',checkout,checkout_url,reference UNIQUE,paid,ends,refunded DEFAULT 0,
                refund_ref UNIQUE,instructions,pending_slot AS (CASE WHEN status='pending' THEN slot END) UNIQUE);
            INSERT INTO plans VALUES ('free','免费版',0,3,2,50,1,1,0),('pro','专业版',9900,20,50,2000,2,1,3),
                ('business','企业版',39900,100,200,10000,3,1,10);
            INSERT INTO owners(slot,login,label,workspace,verifier) VALUES ('member','demo','会员','team-a',NULL),
                ('admin','admin','管理员',NULL,X'01');
        """)
        for user in ('member', 'admin'):
            self.execute('INSERT INTO sessions VALUES(%s,%s,%s)', (accounts._digest(TOKEN), user, NOW + 10000))
        self.connection.commit()

    def execute(self, sql, parameters=()):
        try:
            return self.connection.execute(sql.replace('%s', '?'), parameters)
        except sqlite3.IntegrityError as exc:
            raise IntegrityError(sql, parameters, exc) from exc

    @contextmanager
    def transaction(self, *, write=False):
        with self.connection:
            yield self


class BillingTests(unittest.TestCase):
    def setUp(self):
        self.store = Store()
        self.addCleanup(self.store.connection.close)
        self.sql = self.store.execute
        self.enterContext(patch.object(billing, 'database', self.store.transaction))
        self.enterContext(patch.object(stripe, 'database', self.store.transaction))
        self.enterContext(patch.object(accounts, '_hash', side_effect=lambda pwd, _: b'\x01' if pwd == 'ok' else b''))
        self.enterContext(patch.object(billing.time, 'time', return_value=NOW))
        self.get = self.enterContext(patch.object(stripe.httpx, 'get'))
        self.config = Settings(read_plans(self.store), False, '', 0, False, '', '', '', b'', 'transfer', '',
                               'sk_test_fake', 'whsec_fake')

    def order(self, channel='transfer', age=90000):
        self.sql("""INSERT INTO orders(id,slot,plan,plan_name,cents,channel,created,checkout,checkout_url)
                    VALUES(%s,'member','pro','专业版',9900,%s,%s,%s,%s)""",
                 (ORDER, channel, NOW - age, 'cs_test_one' if channel == 'stripe_test' else None, 'https://example.test'))
        self.store.connection.commit()
        return self.row()

    def row(self):
        return self.sql('SELECT * FROM orders WHERE id=%s', (ORDER,)).fetchone()

    def snapshot(self):
        return billing.subscription_snapshot(self.config, 'member', TOKEN)

    def test_stale_initial_purchase_and_renewal_are_rejected(self):
        free = self.snapshot()
        version = billing.subscription_version(free.user, NOW)
        html = pages.subscription(free, None, True).body.decode()
        self.assertIn(f'name="expected_subscription" value="{version}"', html)
        with self.store.transaction() as db:
            billing.settle(db, self.order(age=10), 'bank:123456', 'admin')
        paid = self.snapshot()
        self.assertEqual(paid.limits['accounts'], 20)
        self.assertIsNone(paid.pending)
        self.assertIn('续费 30 天', pages.subscription(paid, None, True).body.decode())

        def purchase(expected):
            return billing.new_order(self.config, 'member', TOKEN, 'pro', '0' * 32,
                                     expected_revision='1', expected_cents='9900', expected_subscription=expected)

        with self.assertRaises(PlanConflict):
            purchase(version)
        version = billing.subscription_version(paid.user, NOW)
        with self.store.transaction() as db:
            renewal = purchase(version)
            billing.settle(db, renewal, 'bank:234567', 'admin')
        with self.assertRaises(PlanConflict):
            purchase(version)
        self.assertEqual(self.snapshot().user['valid_until'], NOW + 2 * billing.TERM)

    def test_expiry_and_usage_warnings_and_granted_plan(self):
        self.sql("UPDATE owners SET plan='pro',valid_until=%s WHERE slot='member'", (NOW + 86400,))
        self.sql("INSERT INTO ai_usage VALUES('member',%s,1600)", (billing.month(NOW),))
        html = pages.subscription(self.snapshot(), {'accounts': 20, 'bytes': 0}, True).body.decode()
        for message in ('即将到期', '已用 80%', '已达额度', '顺延 30 天至'):
            self.assertIn(message, html)
        self.sql("UPDATE owners SET valid_until=0,gift_plan='pro',gift_until=%s WHERE slot='member'", (NOW + 60,))
        html = pages.subscription(self.snapshot(), None, True).body.decode()
        self.assertIn('管理员开通', html)
        self.assertNotIn('action="/member/orders"', html)

    def grant(self, **changes):
        form = {'action': 'grant', 'current': 'ok', 'member': 'member', 'previous': 'free:0',
                'plan': 'pro', 'days': '30', **changes}
        with patch.object(accounts, 'database', self.store.transaction):
            accounts.manage(TOKEN, ['team-a'], form)

    def test_admin_grant_renew_switch_revoke_without_revenue(self):
        self.grant()
        snapshot = self.snapshot()
        self.assertEqual(snapshot.limits['accounts'], 20)
        self.assertEqual(snapshot.user['gift_until'], NOW + billing.TERM)
        with self.assertRaisesRegex(accounts.Denied, '已变更'):
            self.grant()
        self.grant(previous=accounts.grant_version(snapshot.user), days='90')
        renewed = self.snapshot()
        self.assertEqual(renewed.user['gift_until'], NOW + 4 * billing.TERM)
        self.grant(previous=accounts.grant_version(renewed.user), plan='business')
        changed = self.snapshot()
        self.assertEqual(changed.limits['accounts'], 100)
        self.assertEqual(changed.user['gift_until'], NOW + 5 * billing.TERM)
        self.grant(previous=accounts.grant_version(changed.user), plan='free')
        self.assertEqual(self.snapshot().limits['accounts'], 3)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM orders').fetchone()[0], 0)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM audit').fetchone()[0], 4)

    def test_grant_rechecks_credentials_assignment_and_paid_or_open_orders(self):
        for invalid in ({'current': 'wrong'}, {'days': '0'}, {'plan': 'missing'}, {'member': 'admin'}):
            with self.subTest(invalid=invalid), self.assertRaises(accounts.Denied):
                self.grant(**invalid)
        for active, slot, valid in ((0, 'team-a', 0), (1, None, 0), (1, 'team-a', NOW + 300)):
            self.sql("UPDATE owners SET active=%s,workspace=%s,valid_until=%s WHERE slot='member'",
                     (active, slot, valid))
            self.store.connection.commit()
            with self.assertRaises(accounts.Denied):
                self.grant()
        self.sql("UPDATE owners SET valid_until=0 WHERE slot='member'")
        self.order(age=10)
        with self.assertRaisesRegex(accounts.Denied, '待付款'):
            self.grant()
        self.assertEqual(self.snapshot().user['gift_until'], 0)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM audit').fetchone()[0], 0)

    def receipt(self, **changes):
        received = datetime.fromtimestamp(NOW - 7200, billing.CST).strftime('%Y-%m-%dT%H:%M:%S')
        form = {'action': 'reconcile', 'current': 'ok', 'order': ORDER, 'amount': '9900', 'reference': 'bank001',
                    'received_at': received, 'note': '银行已核对'}
        billing.transfer_action(self.config, 'admin', TOKEN, {**form, **changes})

    def test_late_bank_record_requires_receipt_and_grants_once(self):
        self.order()
        for error in ({'current': 'wrong'}, {'note': ''}, {'received_at': ''}, {'amount': '9901'},
                      {'received_at': pages.stamp(NOW).replace(' ', 'T')}, {'received_at': '2020-01-01T12:00'}):
            with self.subTest(error=error), self.assertRaises(accounts.Denied):
                self.receipt(**error)
        self.assertIsNone(self.snapshot().pending)
        self.assertEqual(self.row()['status'], 'expired')
        self.assertIn('补录到账', pages._transfer_form(self.row()))
        self.receipt()
        with self.assertRaises(accounts.Denied):
            self.receipt()
        self.assertEqual(self.snapshot().user['valid_until'], NOW + billing.TERM)
        self.assertEqual(self.row()['reference'], 'bank:BANK001')
        self.assertIn('银行已核对', self.sql('SELECT detail FROM audit').fetchone()['detail'])

    def test_cannot_reconcile_over_later_order_grant_or_reused_reference(self):
        self.order()
        self.snapshot()
        self.sql("INSERT INTO orders(id,slot,status) VALUES('another','member','pending')")
        self.store.connection.commit()
        with self.assertRaises(accounts.Denied):
            self.receipt()
        self.sql("UPDATE orders SET status='paid' WHERE id='another'")
        self.store.connection.commit()
        with self.assertRaises(accounts.Denied):
            self.receipt()
        self.sql("UPDATE orders SET slot='other',reference='bank:BANK001' WHERE id='another'")
        self.store.connection.commit()
        with self.assertRaisesRegex(accounts.Denied, '流水号已核销'):
            self.receipt()
        self.sql("UPDATE owners SET gift_plan='pro',gift_until=%s WHERE slot='member'", (NOW + 60,))
        self.store.connection.commit()
        with self.assertRaises(accounts.Denied):
            self.receipt(reference='BANK002')
        self.assertEqual(self.row()['status'], 'expired')

    def stripe_order(self):
        self.config = replace(self.config, payment='stripe')
        item = self.order(channel='stripe_test')
        self.assertIsNotNone(self.snapshot().pending)
        return item

    def session(self, **changes):
        payload = {'id': 'cs_test_one', 'metadata': {'jhub_order': ORDER}, 'client_reference_id': ORDER,
                       'payment_status': 'paid', 'status': 'complete', 'payment_intent': 'pi_test123',
                       'mode': 'payment', 'livemode': False, 'currency': 'cny', 'amount_total': 9900}
        payload.update(changes)
        self.get.return_value = httpx.Response(200, json=payload, request=httpx.Request('GET', stripe.SESSIONS))
        return payload

    def notify(self, obj):
        payload = json.dumps({'type': 'checkout.session.completed', 'livemode': False, 'id': 'evt_test123',
                              'data': {'object': obj}}).encode()
        signature = hmac.new(self.config.stripe_signing.encode(), str(NOW).encode() + b'.' + payload,
                             hashlib.sha256).hexdigest()
        stripe.webhook(self.config, payload, f't={NOW},v1={signature}')

    def test_stripe_lookup_then_webhook_is_idempotent(self):
        item = self.stripe_order()
        self.assertEqual(stripe._pending_batch(self.config, 0)[0]['id'], ORDER)
        session = self.session()
        self.assertEqual(stripe._lookup(self.config, item), 'paid')
        self.notify(session)
        self.notify(session)
        self.assertEqual(stripe._lookup(self.config, item), 'paid')
        self.assertEqual(self.snapshot().user['valid_until'], NOW + billing.TERM)
        self.assertIsNone(self.row()['checkout_url'])
        self.assertEqual(len(stripe._pending_batch(self.config, 0)), 0)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM payment_events').fetchone()[0], 1)

    def test_failed_or_mismatched_lookup_keeps_order_open(self):
        item = self.stripe_order()
        for change in ({'amount_total': 999}, {'livemode': True}, {'metadata': {}}, {'currency': 'usd'},
                       {'client_reference_id': 'other'}, {'id': 'cs_test_other'}, {'payment_intent': None},
                       {'mode': 'subscription'}, {'status': 'expired', 'payment_status': 'paid'}):
            self.session(**change)
            with self.subTest(change=change), self.assertRaises(accounts.Denied):
                stripe._lookup(self.config, item)
        self.get.side_effect = httpx.ReadTimeout('offline')
        with self.assertRaises(accounts.Denied):
            stripe._lookup(self.config, item)
        self.assertEqual(self.row()['status'], 'pending')
        self.assertEqual(self.snapshot().user['valid_until'], 0)

    def test_only_verified_expiry_frees_pending_slot(self):
        self.stripe_order()
        form = {'current': 'ok', 'order': ORDER}
        with self.assertRaises(accounts.Denied):
            stripe.recheck(self.config, TOKEN, {**form, 'current': 'wrong'})
        self.get.assert_not_called()
        self.session(status='open', payment_status='unpaid', payment_intent=None)
        self.assertEqual(stripe.recheck(self.config, TOKEN, form), (ORDER, 'pending'))
        self.session(status='expired', payment_status='unpaid', payment_intent=None)
        self.assertEqual(stripe.recheck(self.config, TOKEN, form), (ORDER, 'expired'))
        self.assertIsNone(self.snapshot().pending)
        self.assertEqual(self.snapshot().user['valid_until'], 0)

    def test_polling_rotates_past_failed_lookup_and_waits_between_batches(self):
        class EndTest(Exception):
            pass

        config = replace(self.config, payment='stripe')
        records = [{'id': 'first', 'seq': 8}, {'id': 'next', 'seq': 11}]
        with (patch.object(stripe, 'BATCH_SIZE', 2),
              patch.object(stripe, '_pending_batch', side_effect=[records, []]) as batch,
              patch.object(stripe, '_lookup', side_effect=[accounts.Denied('offline'), 'paid']) as lookup,
              patch.object(stripe.anyio, 'sleep', side_effect=[None, EndTest]) as sleep,
              self.assertLogs('uvicorn.error', level='WARNING'),
              self.assertRaises(EndTest)):
            anyio.run(stripe.reconcile_loop, config)
        self.assertEqual(lookup.call_count, 2)
        self.assertEqual([c.args[1] for c in batch.call_args_list], [0, 11])
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [300, 300])


if __name__ == '__main__':
    unittest.main()
