"""Team lifecycle tests on an isolated, serialized in-memory store."""
import hashlib
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Lock
from unittest.mock import patch

from saas import accounts, mail, team
from saas.accounts import Denied

NOW = 1_800_000_000
PASSWORD = 'demo-password-1'
NEW = 'demo-password-2'
A, B, C = ('a' * 64, 'b' * 64, 'c' * 64)


class TeamTests(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(':memory:', check_same_thread=False)
        self.addCleanup(self.connection.close)
        self.connection.row_factory = sqlite3.Row
        self.connection.create_function('CONCAT_WS', -1, lambda sep, *items: sep.join(v for v in items if v))
        self.lock = Lock()
        self.connection.executescript("""
            CREATE TABLE owners(seq INTEGER PRIMARY KEY,slot UNIQUE,login UNIQUE,label,email UNIQUE,
                active DEFAULT 1,temporary DEFAULT 1,workspace UNIQUE,binding UNIQUE,salt,verifier,
                plan DEFAULT 'free',valid_until DEFAULT 0,gift_plan,gift_until DEFAULT 0,
                failures DEFAULT 0,locked_until DEFAULT 0,otp_step DEFAULT -1,parent_slot,
                CHECK (workspace IS NULL OR parent_slot IS NULL));
            CREATE TABLE plans(code PRIMARY KEY,seats);
            CREATE TABLE sessions(digest PRIMARY KEY,slot,expires);
            CREATE TABLE mail_codes(email,purpose,slot,digest,expires);
            CREATE TABLE team_access(member,account_key,PRIMARY KEY(member,account_key));
            CREATE TABLE audit(created,actor,action,target,detail);
            CREATE TABLE orders(pending_slot);
            INSERT INTO plans VALUES('free',0),('pro',2),('business',10);
            INSERT INTO owners(slot,login,label,workspace,binding,plan,valid_until) VALUES
                ('admin','admin','运营',NULL,'admin-key','free',0),
                ('primary','owner','主账号','team-a','team-a-key','pro',1800010000),
                ('other','other','另一位','team-b','team-b-key','business',1800010000);
        """)
        for module in (accounts, mail, team):
            self.enterContext(patch.object(module, 'database', self.transaction))
        self.enterContext(patch.object(accounts.time, 'time', return_value=NOW))
        self.enterContext(patch.object(accounts, '_hash',
                                       side_effect=lambda value, salt: hashlib.sha256(salt + value.encode()).digest()))
        for slot in ('primary', 'other', 'admin'):
            accounts._set_password(self, slot, PASSWORD, False)
        self.connection.commit()
        self.owner = accounts.login(False, 'owner', PASSWORD)
        self.other = accounts.login(False, 'other', PASSWORD)
        self.admin = accounts.login(True, 'admin', PASSWORD)

    def execute(self, sql, args=()):
        return self.connection.execute(sql.replace('%s', '?').replace('CHAR(0 USING utf8mb4)', 'CHAR(0)')
                                       .replace('GREATEST(', 'MAX('), args)

    @contextmanager
    def transaction(self, *, write=False):
        # Mimic the production portal_state writer lock.
        with self.lock, self.connection:
            yield self

    def children(self):
        return team.roster('primary', self.owner)[2]

    def create(self, name='staff', keys=(B, A, A)):
        return team.manage('primary', self.owner, {'action': 'create', 'username': name, 'label': name,
                                                  'current': PASSWORD}, account_keys=keys)

    def logged_in_child(self, name='staff'):
        member, password = self.create(name)
        token = accounts.login(False, name, password)
        self.assertTrue(accounts.session_user(token)['temporary'])
        with self.assertRaises(Denied):
            team.access(member, token)
        return member, accounts.change_password(member, token, NEW, NEW, '')

    def update(self, child, action, keys=None):
        return team.manage('primary', self.owner, {'action': action, 'member': child['slot'],
                           'version': child['version'], 'current': PASSWORD}, account_keys=keys)

    def issue_code(self, slot, purpose):
        self.execute("INSERT INTO mail_codes VALUES('demo@example.com',%s,%s,%s,%s)",
                     (purpose, slot, accounts._digest('mail-code'), NOW + 900))
        self.connection.commit()
        return {'code': 'mail-code', 'email': 'demo@example.com', 'current': NEW, 'password': PASSWORD, 'confirm': PASSWORD}

    def test_independent_identity_shared_workspace_and_own_email(self):
        member, token = self.logged_in_child()
        raw = self.execute('SELECT * FROM owners WHERE slot=%s', (member,)).fetchone()
        self.assertIsNone(raw['workspace'])
        self.assertNotEqual(raw['binding'], 'team-a-key')
        user, keys = team.access(member, token)
        self.assertEqual((user['slot'], user['parent_slot'], user['login']), (member, 'primary', 'staff'))
        self.assertEqual((user['workspace'], user['binding'], user['plan']), ('team-a', 'team-a-key', 'pro'))
        self.assertEqual(keys, [A, B])
        mail.confirm((), member, token, 'bind', self.issue_code(member, 'bind'))
        mail.confirm((), None, '', 'recover', self.issue_code(member, 'recover'))
        self.assertIsNone(accounts.session_user(token))
        recovered = accounts.login(False, 'demo@example.com', PASSWORD)
        self.assertEqual(team.access(member, recovered)[1], keys)
        self.assertIsNotNone(accounts.session_user(self.owner))

    def test_only_primary_can_manage_its_children(self):
        member, token = self.logged_in_child()
        child = self.children()[0]
        self.assertNotIn('salt', child)
        self.assertNotIn('verifier', child)
        for slot, session in [('admin', self.admin), (member, token)]:
            with self.assertRaises(Denied):
                team.roster(slot, session)
            with self.assertRaises(Denied):
                team.manage(slot, session, {'action': 'create', 'username': 'nested', 'label': 'nested',
                            'current': NEW if slot == member else PASSWORD})
        with self.assertRaises(Denied):
            team.access('primary', self.owner)
        for action in ('disable', 'reset', 'remove', 'assign'):
            form = {'action': action, 'member': member, 'current': PASSWORD, 'version': child['version']}
            with self.assertRaises(Denied):
                team.manage('other', self.other, form, account_keys=[])
            with self.assertRaises(Denied):
                team.manage('primary', self.owner, {**form, 'current': 'incorrect'})
        for action in ('disable', 'grant', 'reset'):
            with self.assertRaises(Denied):
                accounts.manage(self.admin, (), {'member': member, 'action': action, 'current': PASSWORD})

    def test_seat_order_expiry_and_recovery_rechecked_each_time(self):
        self.execute("UPDATE owners SET valid_until=0,gift_plan='pro',gift_until=%s WHERE slot='primary'", (NOW + 60,))
        _, first = self.logged_in_child('first')
        second_id, second = self.logged_in_child('second')
        mail.confirm((), second_id, second, 'bind', self.issue_code(second_id, 'bind'))
        recover = self.issue_code(second_id, 'recover')
        self.execute("UPDATE plans SET seats=1 WHERE code='pro'")
        self.assertEqual([row['allowed'] for row in self.children()], [True, False])
        self.assertIsNone(accounts.session_user(second))
        with self.assertRaises(Denied):
            accounts.login(False, 'second', NEW)
        with self.assertRaises(Denied):
            mail.confirm((), None, '', 'recover', recover)
        self.update(self.children()[0], 'disable')
        self.assertIsNone(accounts.session_user(first))
        self.assertEqual(team.access(second_id, second)[1], [A, B])
        with self.assertRaises(Denied):
            self.update(self.children()[1], 'enable')
        self.execute("UPDATE owners SET gift_until=%s WHERE slot='primary'", (NOW,))
        self.assertIsNone(accounts.session_user(second))
        self.assertEqual(team.roster('primary', self.owner)[1], 0)
        self.assertEqual(len(self.children()), 2)
        with self.assertRaises(Denied):
            self.create('unavailable')

    def test_assignment_replaces_permissions_and_rejects_stale_forms(self):
        member, token = self.logged_in_child()
        child = self.children()[0]
        for invalid in (None, ['not-an-id'], [C, 123], A):
            with self.assertRaises(Denied):
                self.update(child, 'assign', invalid)
        self.update(child, 'assign', [B, C])
        self.assertEqual(team.access(member, token)[1], [B, C])
        with self.assertRaises(Denied):
            self.update(child, 'assign', [A])
        self.update(self.children()[0], 'assign', [])
        self.assertEqual(team.access(member, token)[1], [])
        detail = self.execute("SELECT detail FROM audit WHERE action='调整子账户授权' ORDER BY rowid LIMIT 1").fetchone()[0]
        self.assertIn('新增 1', detail)
        self.assertIn('移除 1', detail)
        self.assertNotIn(A, detail)

    def test_pause_frees_seat_preserves_grants_and_requires_fresh_login(self):
        member, token = self.logged_in_child()
        self.update(self.children()[0], 'disable')
        paused = self.children()[0]
        self.assertFalse(paused['allowed'])
        self.assertEqual(paused['account_keys'], [A, B])
        self.assertIsNone(accounts.session_user(token))
        with self.assertRaises(Denied):
            accounts.login(False, 'staff', NEW)
        self.update(paused, 'enable')
        self.assertIsNone(accounts.session_user(token))
        fresh = accounts.login(False, 'staff', NEW)
        self.assertEqual(team.access(member, fresh)[1], [A, B])

    def test_child_reset_replayed_form_and_removal(self):
        member, token = self.logged_in_child()
        child = self.children()[0]
        _, password = self.update(child, 'reset')
        self.assertIsNone(accounts.session_user(token))
        with self.assertRaises(Denied):
            self.update(child, 'reset')
        fresh = accounts.login(False, 'staff', password)
        fresh = accounts.change_password(member, fresh, NEW, NEW, '')
        mail.confirm((), member, fresh, 'bind', self.issue_code(member, 'bind'))
        code = self.issue_code(member, 'recover')
        self.update(self.children()[0], 'remove')
        self.assertIsNone(accounts.session_user(fresh))
        self.assertEqual(self.children(), [])
        self.assertEqual(self.execute('SELECT COUNT(*) FROM team_access').fetchone()[0], 0)
        with self.assertRaises(Denied):
            accounts.login(False, 'staff', NEW)
        with self.assertRaises(Denied):
            mail.confirm((), None, '', 'recover', code)
        self.assertNotEqual(self.create(keys=[])[0], member)
        self.assertEqual(self.children()[0]['account_keys'], [])

    def test_parent_suspension_and_password_reset_invalidate_children(self):
        member, token = self.logged_in_child()
        self.issue_code(member, 'bind')
        for action in ('disable', 'enable'):
            accounts.manage(self.admin, ('team-a', 'team-b'), {'action': action, 'member': 'primary'})
        self.assertIsNone(accounts.session_user(token))
        self.assertEqual(self.execute('SELECT COUNT(*) FROM mail_codes').fetchone()[0], 0)
        token = accounts.login(False, 'staff', NEW)
        accounts.manage(self.admin, (), {'action': 'reset', 'member': 'primary'})
        self.assertIsNone(accounts.session_user(token))
        with self.assertRaises(Denied):
            accounts.login(False, 'staff', NEW)

    def test_team_accounts_do_not_enter_member_directory_or_queue(self):
        self.create('first')
        self.create('second')
        self.update(self.children()[0], 'disable')
        pool = ('team-a', 'team-b', 'team-c')
        accounts.provision(pool)
        summary, rows, _ = accounts.member_index(pool, 'owner', 0, tier='pro')
        self.assertEqual((summary['total'], summary['assigned']), (2, 2))
        self.assertEqual((rows[0]['team_active'], rows[0]['team_total']), (1, 2))
        self.assertEqual(accounts.member_index(pool, '', 0, status='waiting')[1], [])
        self.assertEqual(self.execute("SELECT COUNT(*) FROM owners WHERE workspace='team-c'").fetchone()[0], 0)

    def test_concurrent_creates_respect_final_seat_and_rollback_bad_grants(self):
        self.execute("UPDATE plans SET seats=1 WHERE code='pro'")
        self.connection.commit()
        with self.assertRaises(Denied):
            self.create('bad', keys=['invalid'])
        self.assertFalse(self.execute("SELECT 1 FROM owners WHERE login='bad'").fetchone())

        def create_once(name):
            try:
                self.create(name)
                return True
            except Denied:
                return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(create_once, ('one', 'two'))), 1)
        self.assertEqual(len(self.children()), 1)


if __name__ == '__main__':
    unittest.main()
