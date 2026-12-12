"""Short-lived form tokens and one-time receipts for the single-worker gateway.

Only the event loop touches these maps. A restart invalidates outstanding forms
and receipts. No password or invite is written to a cookie, URL or log.
"""
from __future__ import annotations

import asyncio
import secrets

from .accounts import Denied, _digest


class OneTime:
    def __init__(self, ttl, capacity=2048):
        self.ttl = ttl
        self.capacity = capacity
        self.entries = {}

    def put(self, token, page, value=True):
        key = secrets.token_hex(20)
        if len(self.entries) >= self.capacity:
            self._remove(next(iter(self.entries)))
        expiry = asyncio.get_running_loop().call_later(self.ttl, self._remove, key)
        self.entries[key] = (_digest(token), page, value, expiry)
        return key

    def _remove(self, key):
        item = self.entries.pop(key, None)
        if item:
            item[3].cancel()

    def take(self, token, page, key):
        item = self.entries.get(key)
        if item and item[:2] == (_digest(token), page):
            self._remove(key)
            return item[2]
        return None


forms = OneTime(30 * 60)
receipts = OneTime(120)


def claim(token, page, form):
    if not forms.take(token, page, form.get('submission')):
        raise Denied('本页操作已提交或已过期，请重新打开页面后核对结果。')
