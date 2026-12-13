"""Exercise the restricted workspace with real SQLModel rows and no platform calls."""
import json
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from sqlmodel import Session, SQLModel, create_engine

from app import team_workspace as worker
from app.models import AccountIdReservation, AccountWork, DouyinAccount
from saas import gateway, team_pages


class TeamWorkspaceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        self.addCleanup(self.engine.dispose)
        tables = [model.__table__ for model in (AccountIdReservation, DouyinAccount, AccountWork)]
        SQLModel.metadata.create_all(self.engine, tables=tables)
        self.enterContext(patch.object(worker, 'get_session', side_effect=lambda: Session(self.engine)))
        self.enterContext(patch('app.saas_policy.account_limit'))
        self.sync = self.enterContext(patch.object(worker, 'sync_account_works', new_callable=AsyncMock))
        self.sync.return_value = {'task_key': 'private-task', 'extra': 'private-progress'}
        self.keys = {}
        with Session(self.engine) as session:
            for index, name in enumerate(['未授权', '运营账号', '发布账号'], 1):
                account = DouyinAccount(
                    id=index, nickname=name, douyin_id=f'handle-{index}', sec_uid=f'private-id-{index}',
                    uid=f'private-uid-{index}', cookie='private-cookie', storage_state='private-storage',
                    creator_storage_state='private-creator', proxy='private-proxy', profile_dir='private-profile',
                    fp_seed='private-device', alias=f'备注 {index}', group_name='品牌', tags='["活动"]',
                    follower_count=index, aweme_count=30, total_favorited=50, created_at=datetime(2026, 1, index))
                self.keys[index] = worker.identity(account)
                session.add(account)
                for number in range(22):
                    session.add(AccountWork(account_id=index, desc=f'{name}作品 {number}', create_time=1000 + number,
                                            play_count=number, raw_json='private-raw', xsec_token='private-token',
                                            item_id='private-item', cover_url='private-cover',
                                            created_at=datetime(2026, 1, index)))
            # A platform mismatch must not enter the recent list, even with a matching account number.
            session.add(AccountWork(account_id=2, platform='youtube', desc='其他平台作品', create_time=5000,
                                    created_at=datetime(2026, 1, 2)))
            session.commit()

    async def operation(self, action, grants=(), target='', **fields):
        return await worker.team_operation(worker.TeamRequest(action=action, grants=list(grants),
                                                              target=target, **fields))

    async def test_owner_directory_and_member_response_exclude_private_fields(self):
        directory = await self.operation('directory')
        self.assertEqual([row['number'] for row in directory['accounts']], [1, 2, 3])
        self.assertNotIn('private-', json.dumps(directory))
        self.assertNotIn('recent', directory)
        empty = await self.operation('workspace')
        self.assertEqual(empty, {'accounts': [], 'recent': []})
        key = self.keys[2]
        info = await self.operation('workspace', [key], key)
        self.assertEqual([row['key'] for row in info['accounts']], [key])
        self.assertEqual(info['accounts'][0]['tags'], ['活动'])
        self.assertEqual([row['title'] for row in info['recent']], [f'运营账号作品 {n}' for n in range(21, 1, -1)])
        for hidden in ('private-', '未授权', '发布账号', '其他平台作品'):
            self.assertNotIn(hidden, json.dumps(info, ensure_ascii=False))
        self.sync.assert_not_awaited()

    async def test_default_selection_and_explicit_selection_use_matching_works(self):
        grants = [self.keys[3], self.keys[2]]
        first = await self.operation('workspace', grants)
        self.assertEqual(first['accounts'][0]['number'], 2)
        self.assertEqual(first['recent'][0]['title'], '运营账号作品 21')
        other = await self.operation('workspace', grants, self.keys[3])
        self.assertEqual(other['recent'][0]['title'], '发布账号作品 21')
        page = team_pages.workspace({'label': '成员'}, other, self.keys[3], 'form', '').body.decode()
        self.assertIn('发布账号作品 21', page)
        self.assertNotIn('运营账号作品', page)
        self.assertNotIn('未授权', page)

    async def test_edit_changes_only_authorized_alias_and_tags(self):
        with Session(self.engine) as session:
            before = [session.get(DouyinAccount, n).model_dump() for n in (1, 2, 3)]
        key = self.keys[2]
        result = await self.operation('edit', [key], key, alias='  运营 <甲>  ', tags='活动，Campaign, campaign, ')
        self.assertEqual(result, {'ok': True})
        with Session(self.engine) as session:
            after = [session.get(DouyinAccount, n).model_dump() for n in (1, 2, 3)]
        before[1]['alias'] = '运营 <甲>'
        before[1]['tags'] = json.dumps(['活动', 'Campaign'], ensure_ascii=False)
        self.assertEqual(after, before)
        info = await self.operation('workspace', [key], key)
        page = team_pages.workspace({'label': '成员'}, info, key, 'form', '').body.decode()
        self.assertIn('运营 &lt;甲&gt;', page)
        self.assertNotIn('运营 <甲>', page)
        self.sync.assert_not_awaited()

    async def test_only_an_explicit_authorized_target_can_be_modified_or_synced(self):
        key = self.keys[2]
        for action in ('workspace', 'edit', 'sync'):
            with self.subTest(action=action), self.assertRaises(HTTPException) as error:
                await self.operation(action, [key], self.keys[1], alias='不可写入')
            self.assertEqual(error.exception.status_code, 403)
        for action in ('edit', 'sync'):
            with self.assertRaises(HTTPException):
                await self.operation(action, [key])
        self.sync.assert_not_awaited()
        with Session(self.engine) as session:
            self.assertEqual(session.get(DouyinAccount, 1).alias, '备注 1')
            self.assertEqual(session.get(DouyinAccount, 2).alias, '备注 2')
        self.assertEqual(await self.operation('sync', [key], key), {'ok': True})
        self.sync.assert_awaited_once_with(2, async_mode=True)

    async def test_replaced_or_recreated_identity_invalidates_previous_grant(self):
        original = self.keys[2]
        for field, value in [('sec_uid', 'private-replacement'), ('platform', 'instagram'),
                             ('created_at', datetime(2026, 1, 2) + timedelta(days=5))]:
            with Session(self.engine) as session:
                account = session.get(DouyinAccount, 2)
                setattr(account, field, value)
                self.assertNotEqual(worker.identity(account), original)
                session.commit()
            with self.subTest(field=field):
                self.assertEqual(await self.operation('workspace', [original]), {'accounts': [], 'recent': []})
                for action in ('workspace', 'sync', 'edit'):
                    with self.assertRaises(HTTPException) as error:
                        await self.operation(action, [original], original)
                    self.assertEqual(error.exception.status_code, 403)
            with Session(self.engine) as session:
                account = session.get(DouyinAccount, 2)
                original = worker.identity(account)
        self.sync.assert_not_awaited()

    async def test_child_cannot_enter_full_workbench_or_primary_management_pages(self):
        child = {'slot': 'child', 'parent_slot': 'owner', 'workspace': 'team-a', 'label': '成员'}
        with (patch.object(gateway, 'proxy', new_callable=AsyncMock) as proxy,
              patch.object(gateway, 'team_request', new_callable=AsyncMock) as internal):
            for path in ('/api/accounts', '/member/orders', '/member/team', '/admin', '/_internal/team'):
                request = SimpleNamespace(scope={'path': path}, method='GET',
                                          app=SimpleNamespace(state=SimpleNamespace(pool=('team-a',))))
                with self.subTest(path=path):
                    response = await gateway.member_portal(request, child, 'test-session')
                    self.assertEqual(response.status_code, 403)
            proxy.assert_not_awaited()
            internal.assert_not_awaited()

    async def test_gateway_checks_live_grants_after_reading_the_form(self):
        child = {'slot': 'child', 'parent_slot': 'owner', 'workspace': 'team-a', 'label': '成员'}
        request = SimpleNamespace(scope={'path': '/workspace'}, method='POST',
                                  app=SimpleNamespace(state=SimpleNamespace(pool=('team-a',))))
        active_grants = [self.keys[2]]

        async def submit(_):
            # Simulate an owner withdrawing a grant before submission finishes.
            active_grants.clear()
            return {'action': 'sync', 'target': self.keys[2], 'submission': 'once'}

        def current_grants(slot, token):
            return child, active_grants.copy()

        with (patch.object(gateway, 'read_form', side_effect=submit),
              patch.object(gateway.admin_forms, 'claim'),
              patch.object(gateway.team, 'access', side_effect=current_grants),
              patch.object(gateway, 'team_request', new_callable=AsyncMock) as internal,
              patch.object(gateway, 'record_team_action') as audit):
            response = await gateway.member_portal(request, child, 'test-session')
            self.assertEqual(response.status_code, 403)
            internal.assert_not_awaited()
            audit.assert_not_called()


if __name__ == '__main__':
    unittest.main()
