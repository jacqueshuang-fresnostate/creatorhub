"""Single-level teams. Only the primary member owns a subscription and workspace."""
from __future__ import annotations

import hmac
import json
import re
import secrets

from . import accounts
from .accounts import ADMIN, Denied, audit, require_user, revoke_access
from .billing import current_plan
from .database import database


def _primary(db, slot, token, current=None):
    owner = require_user(db, slot, token, current)
    if slot == ADMIN or owner['parent_slot'] is not None:
        raise Denied('只有会员主账号可以管理子账户。')
    plan = current_plan(owner)
    if plan == 'free' or not owner['workspace']:
        return owner, 0
    row = db.execute('SELECT seats FROM plans WHERE code=%s', (plan,)).fetchone()
    return owner, row['seats'] if row else 0


def _version(token, member, keys):
    # Bind forms to this login and the credential, status and grant state being edited.
    state = (member['slot'], member['active'], member['temporary'], member['salt'].hex(),
             member['email'], keys)
    message = json.dumps(state, separators=(',', ':')).encode()
    return hmac.digest(token.encode(), message, 'sha256').hex()


def _keys(db, member):
    return [row['account_key'] for row in db.execute(
        'SELECT account_key FROM team_access WHERE member=%s ORDER BY account_key', (member,))]


def access(slot, token):
    """Read permissions from the database on every restricted workspace request."""
    with database() as db:
        user = require_user(db, slot, token)
        if user['parent_slot'] is None:
            raise Denied('仅限子账户使用。')
        return user, _keys(db, slot)


def roster(slot, token):
    with database() as db:
        owner, seats = _primary(db, slot, token)
        grants = {}
        for row in db.execute("""SELECT a.member,a.account_key FROM team_access a JOIN owners c ON c.slot=a.member
                              WHERE c.parent_slot=%s ORDER BY a.member,a.account_key""", (slot,)):
            grants.setdefault(row['member'], []).append(row['account_key'])
        # Active accounts sort first, in the same order as the login-time seat check.
        rows = db.execute("""SELECT slot,login,label,email,active,temporary,salt FROM owners
                             WHERE parent_slot=%s AND verifier IS NOT NULL ORDER BY active DESC,seq""", (slot,))
        members = []
        for position, row in enumerate(rows):
            keys = grants.get(row['slot'], [])
            member = {key: row[key] for key in ('slot', 'login', 'label', 'email', 'active', 'temporary')}
            member.update(allowed=bool(row['active']) and position < seats,
                          version=_version(token, row, keys), account_keys=keys)
            members.append(member)
        return owner, seats, members


def _replace_grants(db, slot, previous, account_keys):
    # The gateway validates membership against the primary workspace's live catalog.
    if not isinstance(account_keys, (list, tuple)) or any(
            not isinstance(key, str) or not re.fullmatch('[0-9a-f]{64}', key) for key in account_keys):
        raise Denied('平台账号列表无效，请刷新后重新选择。')
    old, new = set(previous), set(account_keys)
    if new != old:
        db.execute('DELETE FROM team_access WHERE member=%s', (slot,))
        if new:
            values = ','.join(['(%s,%s)'] * len(new))
            params = tuple(value for key in sorted(new) for value in (slot, key))
            db.execute('INSERT INTO team_access(member,account_key) VALUES ' + values, params)
    return f'平台账号授权新增 {len(new - old)} 个，移除 {len(old - new)} 个'


def manage(slot, token, form, *, account_keys=None):
    """The gateway claims a single-use submission before this serialized mutation."""
    action = form.get('action')
    current = form.get('current')
    if not isinstance(current, str) or not 1 <= len(current) <= 128:
        raise Denied('请输入主账号当前密码。')
    with database(write=True) as db:
        _, seats = _primary(db, slot, token, current)
        if action in ('create', 'enable'):
            active = db.execute('SELECT COUNT(*) AS n FROM owners WHERE parent_slot=%s AND active=1',
                                (slot,)).fetchone()['n']
            if active >= seats:
                raise Denied('没有可用的子账户名额，请核对套餐或先暂停其他子账户。')
        if action == 'create':
            target = accounts._create_identity(db, form.get('username', ''), form.get('label', ''), parent_slot=slot)
            detail = _replace_grants(db, target, [], [] if account_keys is None else account_keys)
        else:
            target = form.get('member')
            member = db.execute("""SELECT slot,active,temporary,salt,email FROM owners
                WHERE slot=%s AND parent_slot=%s AND verifier IS NOT NULL""", (target, slot)).fetchone()
            if not member:
                raise Denied('子账户不存在或已移除。')
            keys = _keys(db, target)
            if form.get('version') != _version(token, member, keys):
                raise Denied('子账户状态或授权已变化，请刷新后再操作。')
            if action == 'assign':
                detail = _replace_grants(db, target, keys, account_keys)
                audit(db, slot, '调整子账户授权', target, detail)
                return None
            if action in ('disable', 'enable'):
                enabled = action == 'enable'
                if enabled == bool(member['active']):
                    raise Denied('子账户状态已更新，请刷新后再操作。')
                db.execute('UPDATE owners SET active=%s WHERE slot=%s AND parent_slot=%s', (enabled, target, slot))
                revoke_access(db, target)
                audit(db, slot, '启用子账户' if enabled else '暂停子账户', target)
                return None
            if action == 'remove':
                detail = _replace_grants(db, target, keys, [])
                revoke_access(db, target)
                # Preserve the ID for audit history, free the login/email namespace and
                # drop all credentials. No primary-member allocation can claim this row.
                db.execute("""UPDATE owners SET active=0,temporary=1,login=%s,email=NULL,label='已移除',
                              salt=NULL,verifier=NULL WHERE slot=%s AND parent_slot=%s""",
                           (':removed:' + target, target, slot))
                audit(db, slot, '移除子账户', target, detail)
                return None
            if action != 'reset':
                raise Denied('未知的子账户操作。')
            detail = ''
        password = secrets.token_urlsafe(18)
        accounts._set_password(db, target, password, True)
        audit(db, slot, '创建子账户' if action == 'create' else '重置子账户密码', target, detail)
        return target, password
