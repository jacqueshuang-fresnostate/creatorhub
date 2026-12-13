"""The membership plan catalog shared by the portal, billing and workspaces."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass

from .accounts import ADMIN, Denied, audit, require_user
from .database import database

PLAN_CODES = ('free', 'pro', 'business')
NAME_MAX = 40
SEATS_MAX = 100
QUOTA_MAX = 4_294_967_295  # INT UNSIGNED in the plans table.
MIN_PAID_CENTS = 500
MAX_PAID_CENTS = 99_999_999


@dataclass(frozen=True)
class Plan:
    name: str
    cents: int
    accounts: int
    gib: int
    ai: int
    revision: int = 0
    seats: int = 0


class PlanConflict(Denied):
    """An administrator has already saved a different version of this plan."""


def read_plans(db=None):
    if db is None:
        with database() as connection:
            return read_plans(connection)

    plans = {}
    for row in db.execute('SELECT code, name, cents, accounts, gib, ai, revision, seats FROM plans ORDER BY position'):
        code = row['code']
        cents = row['cents']
        if code == 'free':
            cents = 0
        elif row['revision'] == 0:
            # Honor existing deployment prices until this plan is first saved in the console.
            variable = f'JHUB_{code.upper()}_CENTS'
            cents = int(os.getenv(variable) or cents)
            if not MIN_PAID_CENTS <= cents <= MAX_PAID_CENTS:
                raise ValueError(f'{variable} 必须为 {MIN_PAID_CENTS}–{MAX_PAID_CENTS} 分的整数')
        plans[code] = Plan(row['name'], cents, row['accounts'], row['gib'], row['ai'], row['revision'], row['seats'])
    if set(plans) != set(PLAN_CODES):
        raise RuntimeError('套餐基础数据不完整，请检查 Flyway 迁移状态')
    return plans


def _price_cents(code, text):
    if not re.fullmatch(r'[0-9]{1,6}(?:\.[0-9]{1,2})?', text):
        raise Denied('请输入人民币价格，最多保留两位小数。')
    yuan, _, fraction = text.partition('.')
    cents = int(yuan) * 100 + int(fraction.ljust(2, '0'))
    if code == 'free' and cents != 0:
        raise Denied('免费档的价格须为 0 元。')
    if code != 'free' and not MIN_PAID_CENTS <= cents <= MAX_PAID_CENTS:
        raise Denied('付费档价格须为 5.00–999999.99 元。')
    return cents


def _quota(value, label):
    if not re.fullmatch('[0-9]{1,10}', value) or int(value) > QUOTA_MAX:
        raise Denied(f'{label}须为 0–{QUOTA_MAX} 的整数。')
    return int(value)


def _audit_changes(previous, updated):
    fields = (('name', '名称'), ('cents', '价格（分）'), ('accounts', '平台账号'),
              ('seats', '子账户名额'), ('gib', '存储（GiB）'), ('ai', '每月 AI 调用'))
    changes = []
    for field, label in fields:
        before, after = getattr(previous, field), getattr(updated, field)
        if before != after:
            changes.append(f'{label}：{before} → {after}')
    return '；'.join(changes) or '确认当前方案配置'


def configure(token, form):
    code = form.get('code', '')
    if code not in PLAN_CODES:
        raise Denied('方案不存在。')
    version = form.get('revision', '')
    if not re.fullmatch('[0-9]{1,10}', version) or int(version) > QUOTA_MAX:
        raise Denied('版本无效，请重新打开方案配置。')
    name = form.get('name', '').strip()
    if not 1 <= len(name) <= NAME_MAX or not name.isprintable():
        raise Denied(f'方案名称须为 1–{NAME_MAX} 个可显示字符。')
    cents = _price_cents(code, form.get('price', '').strip())
    seats = _quota(form.get('seats', ''), '子账户名额')
    if seats > SEATS_MAX or (code == 'free' and seats):
        raise Denied(f'付费档可设置 0–{SEATS_MAX} 个子账户，免费档固定为 0。')
    updated = Plan(name, cents, _quota(form.get('accounts', ''), '平台账号数'),
                   _quota(form.get('gib', ''), '存储空间'), _quota(form.get('ai', ''), '每月 AI 调用数'),
                   int(version), seats)
    current = form.get('current')
    if not isinstance(current, str) or not 1 <= len(current) <= 128:
        raise Denied('请输入管理员当前密码。')
    with database(write=True) as db:
        require_user(db, ADMIN, token, current)
        previous = read_plans(db)[code]
        if previous.revision != updated.revision:
            raise PlanConflict('此方案已由其他操作更新。请核对最新配置后重新保存。')
        if previous.revision and previous == updated:
            return
        result = db.execute('''UPDATE plans SET name=%s, cents=%s, accounts=%s, gib=%s, ai=%s, seats=%s,
                               revision=revision+1 WHERE code=%s AND revision=%s''',
                            (name, cents, updated.accounts, updated.gib, updated.ai, seats, code, updated.revision))
        if result.rowcount != 1:
            raise PlanConflict('此方案已由其他操作更新。请核对最新配置后重新保存。')
        audit(db, ADMIN, '更新会员方案', code, _audit_changes(previous, updated))
