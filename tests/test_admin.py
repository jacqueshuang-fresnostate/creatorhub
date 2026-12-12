"""Single-use admin submissions and directory navigation, without a running gateway."""
import asyncio
import unittest
from urllib.parse import parse_qs, urlsplit

from saas import admin_forms, pages


class AdminTests(unittest.IsolatedAsyncioTestCase):
    async def test_once_scoped_to_session_and_page(self):
        cache = admin_forms.OneTime(120)
        key = cache.put('alice', '/admin', ('member', 'temporary'))
        self.assertIsNone(cache.take('bob', '/admin', key))
        self.assertIsNone(cache.take('alice', '/admin/invites', key))
        self.assertEqual(cache.take('alice', '/admin', key), ('member', 'temporary'))
        self.assertIsNone(cache.take('alice', '/admin', key))

    async def test_expired_submission_cannot_repeat_an_action(self):
        cache = admin_forms.OneTime(0)
        key = cache.put('alice', '/admin')
        await asyncio.sleep(0.01)
        self.assertIsNone(cache.take('alice', '/admin', key))

    async def test_admin_links_keep_filters_without_replaying_credentials(self):
        filters = {'q': '会员 A&B', 'tier': 'business', 'status': 'active', 'expiry': '7'}
        params = pages.member_filters({**filters, 'receipt': 'previous', 'page': '0'})
        url = urlsplit(pages.directory_url(params, 1))
        self.assertEqual(url.path, '/admin')
        self.assertEqual(parse_qs(url.query), {key: [value] for key, value in {**filters, 'page': '1'}.items()})
        self.assertEqual(pages.directory_url({}, 0, edit=True), '/admin/members')
