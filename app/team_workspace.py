"""Small, explicit member interface inside a bound SaaS workspace.

The gateway supplies the authorization list from MySQL. Raw login states, proxies,
unrelated work, diagnostics and browser controls never enter a member response.
"""
from __future__ import annotations

import hashlib
import json
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import load_only
from sqlmodel import select

from app.api.account_works import sync_account_works
from app.api.accounts import _clean_account_tags, _parse_account_tags
from app.db import get_session
from app.models import AccountWork, DouyinAccount


class TeamRequest(BaseModel):
    action: Literal['directory', 'workspace', 'edit', 'sync']
    grants: list[str] = Field(default_factory=list)
    target: str = ''
    alias: str = Field(default='', max_length=60)
    tags: str = Field(default='', max_length=320)


def identity(account: DouyinAccount) -> str:
    # Neither a recycled number nor a different platform login may inherit access.
    values = [account.id, account.created_at.isoformat(), account.platform,
              account.sec_uid or account.uid or account.douyin_id]
    return hashlib.sha256(json.dumps(values).encode()).hexdigest()


def _summary(account, key):
    return {'key': key, 'number': account.id, 'platform': account.platform, 'nickname': account.nickname[:100],
                'handle': account.douyin_id[:100], 'alias': account.alias, 'group': account.group_name,
                'active': account.status == 'active'}


def _recent(session, account):
    fields = (AccountWork.desc, AccountWork.create_time, AccountWork.play_count,
              AccountWork.like_count, AccountWork.comment_count)
    rows = session.exec(select(AccountWork).options(load_only(*fields)).where(AccountWork.account_id == account.id,
                        AccountWork.platform == account.platform).order_by(
                            AccountWork.create_time.desc(), AccountWork.id.desc()).limit(20))
    return [{'title': row.desc[:140], 'created': row.create_time, 'plays': row.play_count,
                 'likes': row.like_count, 'comments': row.comment_count} for row in rows]


async def team_operation(body: TeamRequest):
    directory = body.action == 'directory'
    allowed = set(body.grants)
    if body.target and body.target not in allowed:
        raise HTTPException(403, '未获授权')
    with get_session() as session:
        fields = (DouyinAccount.platform, DouyinAccount.created_at, DouyinAccount.nickname, DouyinAccount.uid,
                  DouyinAccount.douyin_id, DouyinAccount.sec_uid, DouyinAccount.alias, DouyinAccount.group_name,
                  DouyinAccount.status, DouyinAccount.tags, DouyinAccount.follower_count,
                  DouyinAccount.aweme_count, DouyinAccount.total_favorited)
        accounts = session.exec(select(DouyinAccount).options(load_only(*fields)).order_by(
            DouyinAccount.platform, DouyinAccount.id))
        rows = []
        target = None
        for account in accounts:
            key = identity(account)
            if not directory and key not in allowed:
                continue
            row = _summary(account, key)
            if not directory:
                row.update(tags=_parse_account_tags(account.tags), followers=account.follower_count,
                           works=account.aweme_count, likes=account.total_favorited)
            if key == body.target or (body.action == 'workspace' and not body.target and target is None):
                target = account
            rows.append(row)
        if directory:
            return {'accounts': rows}
        if body.target and target is None:
            raise HTTPException(403, '账号已变更')
        if body.action == 'workspace':
            return {'accounts': rows, 'recent': _recent(session, target) if target else []}
        if not target:
            raise HTTPException(403, '请选择已授权的账号')
        if body.action == 'edit':
            target.alias = body.alias.strip()
            target.tags = json.dumps(_clean_account_tags(body.tags), ensure_ascii=False)
            session.add(target)
            session.commit()
            return {'ok': True}
        account_id = target.id
    # Use the existing scheduler and platform protections. Do not pass its raw
    # progress stream or transport errors back to a member.
    await sync_account_works(account_id, async_mode=True)
    return {'ok': True}
