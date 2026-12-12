"""Server-side tenant enforcement, disabled for local and standalone installations."""
from __future__ import annotations

import asyncio
import hmac
import os
import re
from pathlib import Path

import httpx
from starlette.responses import JSONResponse

SLOT = os.environ.get('JHUB_WORKSPACE', '')
BINDING = Path('.workspace-owner')


class QuotaExceeded(RuntimeError):
    pass


def bind_workspace(value):
    """Pair the business volume to the first gateway identity, not just a reusable DNS name."""
    if not re.fullmatch(r'[a-f0-9]{64}', value):
        return False
    try:
        with BINDING.open('x', encoding='ascii') as f:
            f.write(value)
    except FileExistsError:
        pass
    return hmac.compare_digest(BINDING.read_bytes(), value.encode())


def _policy(operation='limits'):
    try:
        key = Path(os.environ['JHUB_PASSWORD_FILE']).read_bytes().strip()
        proof = hmac.digest(key, BINDING.read_bytes() + b':' + operation.encode(), 'sha256').hex()
        response = httpx.post('http://gateway:8000/_internal/' + operation,
                              headers={'X-Jhub-Slot': SLOT, 'X-Jhub-Proof': proof},
                              trust_env=False, timeout=5)
        if response.status_code == 429:
            raise QuotaExceeded('本月 AI 调用额度已用完，请在「我的账号」中查看套餐。')
        response.raise_for_status()
        return response.json()
    except (OSError, httpx.HTTPError, ValueError, KeyError):
        raise QuotaExceeded('工作区不可用或暂时无法核对套餐，请稍后重试。') from None


async def debit_ai():
    if SLOT:
        await asyncio.to_thread(_policy, 'ai')


def account_limit(connection, table):
    # Called *after* the insert batch, while SQLite still holds its writer lock.
    # A failed check rolls back the whole transaction, including concurrent imports.
    if SLOT:
        from sqlalchemy import func, select
        count = connection.execute(select(func.count()).select_from(table)).scalar_one()
        if count > _policy()['accounts']:
            raise QuotaExceeded('已达到套餐的平台账号上限，请清理账号或升级套餐。')


def disk_bytes():
    """Count regular files under the business volume without following browser symlinks."""
    total = 0
    todo = [os.getcwd()]
    while todo:
        try:
            with os.scandir(todo.pop()) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        todo.append(entry.path)
                    elif entry.is_file(follow_symlinks=False):
                        total += entry.stat(follow_symlinks=False).st_size
        except FileNotFoundError:
            continue
    return total


def usage():
    from sqlalchemy import func, select

    from .db import get_session
    from .models import DouyinAccount
    with get_session() as session:
        count = session.execute(select(func.count()).select_from(DouyinAccount)).scalar_one()
    return {'accounts': count, 'bytes': disk_bytes()}


async def quota_error(request, exc):
    return JSONResponse({'detail': str(exc)}, status_code=429)


class WorkspaceGuard:
    """Only installed behind LocalAccessMiddleware in the single-worker workspace."""

    def __init__(self, app):
        self.app = app
        self.upload = asyncio.Lock()

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope['path'] == '/health':
            return await self.app(scope, receive, send)
        from starlette.datastructures import Headers
        headers = Headers(scope=scope)
        if not bind_workspace(headers.get('x-jhub-binding', '')):
            return await JSONResponse({'detail': '工作区绑定不一致，请联系管理员。'}, 403)(scope, receive, send)
        if (scope['method'] in ('POST', 'PUT', 'PATCH')
                and headers.get('content-type', '').lower().strip().startswith('multipart/')):
            size = headers.get('content-length', '')
            if not re.fullmatch('[0-9]{1,16}', size):
                return await JSONResponse({'detail': '请提供文件长度。'}, 411)(scope, receive, send)
            # Serialize uploads until the application has persisted the previous files.
            async with self.upload:
                try:
                    policy = await asyncio.to_thread(_policy)
                    used = await asyncio.to_thread(disk_bytes)
                    if int(size) + used > policy['storage']:
                        return await JSONResponse({'detail': '套餐存储空间不足，请清理文件或升级套餐。'}, 413)(scope, receive, send)
                except QuotaExceeded as exc:
                    return await JSONResponse({'detail': str(exc)}, 503)(scope, receive, send)
                return await self.app(scope, receive, send)
        await self.app(scope, receive, send)
