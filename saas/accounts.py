"""Single-site members. The legacy `slot` PK is a member ID, not a routing parameter.

A member may exist before capacity is available. The unique, nullable `workspace`
column is a permanent server-side assignment, never selected at sign-in.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from pathlib import Path
from threading import BoundedSemaphore

from .database import database
from .legacy import import_legacy

TTL = 12 * 3600
ADMIN = "admin"
BOOTSTRAP = Path("initial-admin-password")


class Denied(Exception):
    """Messages suitable for display without disclosing credential details."""


def audit(db, actor, action, target, detail=''):
    db.execute('INSERT INTO audit(created,actor,action,target,detail) VALUES(%s,%s,%s,%s,%s)',
               (int(time.time()), actor, action, target, detail))


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=32768, r=8, p=1, maxmem=64 * 1024**2)


def _digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def revoke_access(db, slot, *, children=False):
    """Also revoke team access when the primary account is suspended or reset."""
    condition = 'slot=%s'
    params = (slot,)
    if children:
        condition += ' OR slot IN (SELECT slot FROM owners WHERE parent_slot=%s)'
        params = (slot, slot)
    db.execute('DELETE FROM sessions WHERE ' + condition, params)
    db.execute('DELETE FROM mail_codes WHERE ' + condition, params)


def _set_password(db, slot: str, password: str, temporary: bool):
    salt = secrets.token_bytes(16)
    db.execute("""UPDATE owners SET salt=%s, verifier=%s, temporary=%s, failures=0, locked_until=0
                  WHERE slot=%s""", (salt, _hash(password, salt), temporary, slot))
    revoke_access(db, slot, children=temporary)


def initialize(*, reset_admin=False):
    marker = Path('mysql-instance')
    restored = Path('revoke-on-restore')
    with database(write=True) as db:
        state = db.execute('SELECT instance_id,initialized FROM portal_state WHERE id=1').one()
        if marker.exists() and marker.read_text().strip() != state['instance_id']:
            raise RuntimeError('网关与 MySQL 不属于同一套卷，拒绝使用空库或错误的会员库')
        if state['initialized'] and not marker.exists():
            raise RuntimeError('已初始化的会员库缺少对应网关卷，请恢复成套备份')
        first = not state['initialized']
        imported = first and import_legacy(db)
        if imported:
            audit(db, 'system', '旧会员数据迁入 MySQL', ADMIN)
        if (first and not imported) or reset_admin:
            password = secrets.token_urlsafe(20)
            pending = BOOTSTRAP.with_suffix('.new')
            pending.write_text(password + '\n', encoding='ascii')
            pending.chmod(0o600)
            pending.replace(BOOTSTRAP)
            _set_password(db, ADMIN, password, True)
            audit(db, 'system', '初始化管理员' if first else '管理员恢复', ADMIN)
        if first:
            marker.write_text(state['instance_id'] + '\n', encoding='ascii')
            db.execute('UPDATE portal_state SET initialized=1 WHERE id=1')
        if restored.exists():
            db.execute('DELETE FROM sessions')
            db.execute('DELETE FROM mail_codes')
            audit(db, 'system', '从备份恢复并撤销会话和验证码', ADMIN)
        db.execute('DELETE FROM sessions WHERE expires<=%s', (int(time.time()),))
    restored.unlink(missing_ok=True)


def sync_security(config):
    with database(write=True) as db:
        if config.payment == 'stripe':
            conflict = 'stripe_test' if '_live_' in config.stripe_key else 'stripe'
            if db.execute('SELECT 1 FROM orders WHERE channel=%s LIMIT 1', (conflict,)).fetchone():
                raise ValueError('Stripe 测试交易和正式收款不能共用同一套数据卷')
        fingerprint = hashlib.sha256(config.totp).digest()
        row = db.execute('SELECT otp FROM portal_state WHERE id=1').fetchone()
        if row['otp'] != fingerprint and (row['otp'] is not None or config.totp):
            db.execute('DELETE FROM sessions WHERE slot=%s', (ADMIN,))
            db.execute('UPDATE owners SET otp_step=-1 WHERE slot=%s', (ADMIN,))
            audit(db, 'system', '管理员动态口令配置已变更', ADMIN)
        db.execute('UPDATE portal_state SET otp=%s WHERE id=1', (fingerprint,))


def member_index(pool, query, number, issued_id=None, *, status='', tier='', expiry='', size=10):
    """Filter before paginating. Never load credentials into the console."""
    slots = ','.join('%s' for _ in pool)
    now = int(time.time())
    filters = ["slot<>%s", "parent_slot IS NULL",
               "INSTR(LOWER(CONCAT_WS(CHAR(0 USING utf8mb4),slot,login,label,email)),LOWER(%s))>0"]
    params = [ADMIN, query.strip()]
    if status == 'waiting':
        filters.append(f'(workspace IS NULL OR workspace NOT IN ({slots}))')
        params.extend(pool)
    elif status in ('active', 'disabled', 'temporary'):
        filters.append({'active': 'active=1 AND temporary=0', 'disabled': 'active=0',
                        'temporary': 'active=1 AND temporary=1'}[status])
    if tier:
        filters.append("(CASE WHEN valid_until>%s THEN plan WHEN gift_until>%s THEN gift_plan ELSE 'free' END)=%s")
        params.extend([now, now, tier])
    if expiry in ('7', '30'):
        filters.append('GREATEST(valid_until,gift_until)>%s AND GREATEST(valid_until,gift_until)<=%s')
        params.extend([now, now + int(expiry) * 86400])
    elif expiry == 'expired':
        filters.append('GREATEST(valid_until,gift_until) BETWEEN 1 AND %s')
        params.append(now)
    with database() as db:
        summary = db.execute(f'''SELECT count(*) AS total, COUNT(CASE WHEN valid_until>%s THEN 1 END) AS paid,
            COUNT(CASE WHEN workspace IN ({slots}) THEN 1 END) AS assigned
            FROM owners WHERE slot<>%s AND parent_slot IS NULL''',
                             (now, *pool, ADMIN)).fetchone()
        issued = db.execute('SELECT label FROM owners WHERE slot=%s AND parent_slot IS NULL',
                            (issued_id,)).fetchone() if issued_id else None
        summary = dict(summary)
        summary['filtered'] = db.execute(
            f'SELECT COUNT(*) AS n FROM owners WHERE {" AND ".join(filters)}', tuple(params)).fetchone()['n']
        rows = db.execute(f'''SELECT slot,workspace,login,label,email,temporary,active,plan,valid_until,gift_plan,gift_until,
            (SELECT COUNT(*) FROM owners c WHERE c.parent_slot=owners.slot AND c.active=1) AS team_active,
            (SELECT COUNT(*) FROM owners c WHERE c.parent_slot=owners.slot AND c.verifier IS NOT NULL) AS team_total,
            EXISTS(SELECT 1 FROM orders o WHERE o.pending_slot=owners.slot) AS pending
            FROM owners WHERE {" AND ".join(filters)} ORDER BY seq DESC LIMIT %s OFFSET %s''',
                          (*params, size, size * number)).fetchall()
        return summary, rows, issued['label'] if issued else ''


def effective_user(db, row, now=None):
    """Check access on each use. Inherit routing and entitlements, never identity."""
    if not row or not row['active']:
        return None
    if row['parent_slot'] is None:
        return row
    if now is None:
        now = int(time.time())
    parent = db.execute("""SELECT p.workspace,p.binding,p.plan,p.valid_until,p.gift_plan,p.gift_until
        FROM owners c JOIN owners p ON p.slot=c.parent_slot
        JOIN plans t ON t.code=(CASE WHEN p.valid_until>%s THEN p.plan WHEN p.gift_until>%s THEN p.gift_plan END)
        WHERE c.slot=%s AND c.parent_slot=%s AND c.active=1 AND c.workspace IS NULL AND c.verifier=%s
          AND p.slot<>%s AND p.parent_slot IS NULL AND p.active=1 AND p.temporary=0 AND p.workspace IS NOT NULL
          AND t.code<>'free' AND t.seats>(
              SELECT COUNT(*) FROM owners s WHERE s.parent_slot=p.slot AND s.active=1 AND s.seq<c.seq)""",
        (now, now, row['slot'], row['parent_slot'], row['verifier'], ADMIN)).fetchone()
    if parent is None:
        return None
    return {**row, **parent}


def _owner(db, slot: str, token: str):
    row = db.execute("""SELECT o.* FROM owners o JOIN sessions s ON s.slot=o.slot
        WHERE s.digest=%s AND s.expires>%s AND o.slot=%s AND o.active=1""",
        (_digest(token), int(time.time()), slot)).fetchone()
    return effective_user(db, row)


def session_user(token: str):
    if not token or len(token) > 100:
        return None
    with database() as db:
        row = db.execute("""SELECT o.* FROM owners o JOIN sessions s ON s.slot=o.slot
            WHERE s.digest=%s AND s.expires>%s AND o.active=1""", (_digest(token), int(time.time()))).fetchone()
        return effective_user(db, row)


def _issue(db, slot: str) -> str:
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    db.execute('DELETE FROM sessions WHERE expires<=%s', (now,))
    db.execute('INSERT INTO sessions VALUES(%s,%s,%s)', (_digest(token), slot, now + TTL))
    return token


def otp_step(key: bytes, code: str, now: int, previous: int):
    """RFC 6238, 30 seconds, 6 digits. Never accept the same step twice."""
    if not key:
        return previous
    if re.fullmatch('[0-9]{6}', code):
        for step in (now // 30, now // 30 - 1, now // 30 + 1):
            if step <= previous:
                continue
            digest = hmac.digest(key, step.to_bytes(8, 'big'), 'sha1')
            offset = digest[-1] & 15
            value = int.from_bytes(digest[offset:offset + 4], 'big') & 0x7fffffff
            if hmac.compare_digest(f'{value % 1000000:06d}', code):
                return step
    return None


# Each scrypt invocation needs ~32 MiB. Bound concurrent anonymous hashes without
# holding a database writer lock across scrypt or starving payment notifications.
_login_hashes = BoundedSemaphore(4)


def login(admin: bool, username: str, password: str, otp_key=b'', otp='') -> str:
    name = username.strip().lower()
    with database() as db:
        account = db.execute('''SELECT slot,salt,verifier FROM owners
            WHERE (login=%s OR email=%s) AND (slot=%s)=%s AND verifier IS NOT NULL''', (name, name, ADMIN, admin)).fetchone()
    if not _login_hashes.acquire(blocking=False):
        raise Denied('登录请求较多，请稍后重试。')
    try:
        candidate = _hash(password, account['salt'] if account else bytes(16))
    finally:
        _login_hashes.release()
    if account:
        slot = account['slot']
        with database(write=True) as db:
            # Re-check revocation, OTP step and failure count after any concurrent write.
            row = db.execute('SELECT * FROM owners WHERE slot=%s AND verifier=%s AND active=1',
                             (slot, account['verifier'])).fetchone()
            now = int(time.time())
            if row and row['locked_until'] <= now:
                step = otp_step(otp_key if admin else b'', otp, now, row['otp_step'])
                if step is not None and hmac.compare_digest(row['verifier'], candidate):
                    if not effective_user(db, row, now):
                        raise Denied('子账户当前不可用，请联系主账号确认套餐和子账户名额。')
                    db.execute('UPDATE owners SET failures=0,locked_until=0,otp_step=%s WHERE slot=%s', (step, slot))
                    audit(db, slot, '登录', slot)
                    return _issue(db, slot)
                failures = row['failures'] + 1
                if failures >= 5:
                    audit(db, 'system', '连续失败，锁定 5 分钟', slot)
                db.execute('UPDATE owners SET failures=%s,locked_until=%s WHERE slot=%s',
                           (failures % 5, now + 300 if failures >= 5 else 0, slot))
    raise Denied('登录信息有误或账号已停用。连续失败 5 次后，请等 5 分钟再试。')


def sign_out(slot: str, token: str):
    with database(write=True) as db:
        if db.execute('DELETE FROM sessions WHERE slot=%s AND digest=%s', (slot, _digest(token))).rowcount:
            audit(db, slot, '退出登录', slot)


def check_password(password, confirm):
    if not 12 <= len(password) <= 128 or not password.strip() or password != confirm:
        raise Denied('请两次输入相同的新密码，长度为 12–128 个字符。')


def require_user(db, slot, token, current=None):
    row = _owner(db, slot, token)
    if not row or row['temporary']:
        raise Denied('请重新登录并完成首次改密。')
    if current is not None and not hmac.compare_digest(row['verifier'], _hash(current, row['salt'])):
        raise Denied('当前密码不正确。')
    return row


def change_password(slot: str, token: str, password: str, confirm: str, current: str) -> str:
    check_password(password, confirm)
    with database(write=True) as db:
        row = _owner(db, slot, token)
        if not row:
            raise Denied('登录已失效。')
        if not row['temporary'] and not hmac.compare_digest(row['verifier'], _hash(current, row['salt'])):
            raise Denied('当前密码不正确。')
        if hmac.compare_digest(row['verifier'], _hash(password, row['salt'])):
            raise Denied('请使用与原密码不同的新密码。')
        _set_password(db, slot, password, False)
        audit(db, slot, '修改密码', slot)
        fresh = _issue(db, slot)
    if slot == ADMIN:
        BOOTSTRAP.unlink(missing_ok=True)
    return fresh


def assign_waiting(db, pool):
    occupied = {r['workspace'] for r in db.execute('SELECT workspace FROM owners WHERE workspace IS NOT NULL')}
    free = [name for name in pool if name not in occupied]
    waiting = db.execute("""SELECT slot FROM owners WHERE slot<>%s AND active=1 AND parent_slot IS NULL AND workspace IS NULL
                            ORDER BY seq LIMIT %s""", (ADMIN, len(free))).fetchall()
    for member, workspace in zip(waiting, free):
        db.execute('UPDATE owners SET workspace=%s WHERE slot=%s', (workspace, member['slot']))
        audit(db, 'system', '自动分配工作台', member['slot'], workspace)


def provision(pool):
    with database(write=True) as db:
        assign_waiting(db, pool)


def _create_identity(db, username, label, *, verified=False, parent_slot=None):
    username, label = username.strip().lower(), label.strip()
    if not 1 <= len(label) <= 48 or not re.fullmatch(r'[a-z0-9][a-z0-9._@+-]{2,79}', username):
        raise Denied('请填写会员名称和有效的登录账号（3–80 位英文、数字或邮箱）。')
    if db.execute('SELECT 1 FROM owners WHERE login=%s OR email=%s', (username, username)).fetchone():
        raise Denied('该账号或邮箱已被使用。')
    member = 'M' + secrets.token_hex(6).upper()
    db.execute('INSERT INTO owners(slot,login,label,email,binding,parent_slot) VALUES(%s,%s,%s,%s,%s,%s)',
               (member, username, label, username if verified else None, secrets.token_hex(32), parent_slot))
    return member


def create_member(db, pool, username, label, verified=False):
    member = _create_identity(db, username, label, verified=verified)
    assign_waiting(db, pool)
    return member


def invitations(number):
    with database() as db:
        return db.execute('''SELECT id,created,expires,used_by,revoked FROM invites
                             ORDER BY id DESC LIMIT 21 OFFSET %s''', (number * 20,)).fetchall()


def invite(token, form):
    with database(write=True) as db:
        require_user(db, ADMIN, token)
        now = int(time.time())
        if form.get('action') == 'create':
            code = secrets.token_urlsafe(20)
            row = db.execute('INSERT INTO invites(digest,created,expires) VALUES(%s,%s,%s)',
                             (_digest(code), now, now + 7 * 86400))
            audit(db, ADMIN, '生成会员邀请码', f'#{row.lastrowid}')
            return code
        if form.get('action') == 'revoke':
            row = db.execute('''UPDATE invites SET revoked=1 WHERE id=%s AND expires>%s
                                AND used_by IS NULL AND revoked=0''', (form.get('id'), now))
            if row.rowcount:
                audit(db, ADMIN, '撤销会员邀请码', '#' + form['id'])
                return None
        raise Denied('邀请码已失效或已使用。')


def join(pool, form):
    password = form.get('password', '')
    check_password(password, form.get('confirm', ''))
    with database(write=True) as db:
        row = db.execute('''SELECT id FROM invites WHERE digest=%s AND expires>%s
                            AND used_by IS NULL AND revoked=0''',
                         (_digest(form.get('code', '').strip()), int(time.time()))).fetchone()
        if not row:
            raise Denied('邀请码无效、已使用或已过期。')
        member = create_member(db, pool, form.get('username', ''), form.get('label', ''))
        _set_password(db, member, password, False)
        db.execute('UPDATE invites SET used_by=%s WHERE id=%s', (member, row['id']))
        audit(db, member, '邀请码注册', member, f'#{row["id"]}')


GRANT_DAYS = (30, 90, 180, 365)


def grant_blocker(row, pool, pending, now):
    if not row['active']:
        return '会员已暂停，请先恢复会员。'
    if row['workspace'] not in pool:
        return '尚未分配工作台，分配后即可开通套餐。'
    if row['valid_until'] > now:
        return '付费订阅仍在有效期内，到期后可由管理员开通套餐。'
    if pending:
        return '存在待付款订单，请先核对订单状态。'
    return ''


def grant_version(row):
    return f"{row['gift_plan'] or 'free'}:{row['gift_until']}"


def _grant(db, row, pool, form):
    from datetime import datetime

    from .billing import CST, expire_transfers
    slot = row['slot']
    now = int(time.time())
    expire_transfers(db, now, slot)
    pending = db.execute('SELECT 1 FROM orders WHERE pending_slot=%s', (slot,)).fetchone()
    reason = grant_blocker(row, pool, pending, now)
    if reason:
        raise Denied(reason)
    if form.get('previous') != grant_version(row):
        raise Denied('会员套餐已变更，请核对最新到期时间后再操作。')
    code = form.get('plan')
    active = row['gift_until'] > now
    if code == 'free' and active:
        until, action = 0, '取消管理员开通'
    elif code in ('pro', 'business') and form.get('days') in {str(d) for d in GRANT_DAYS}:
        until = max(now, row['gift_until']) + int(form['days']) * 86400
        action = '开通会员套餐' if not active else ('续期会员套餐' if row['gift_plan'] == code else '切换会员套餐')
    else:
        raise Denied('请选择有效的套餐和开通时长。')
    db.execute('UPDATE owners SET gift_plan=%s,gift_until=%s WHERE slot=%s',
               (code if until else None, until, slot))
    names = {item['code']: item['name'] for item in db.execute('SELECT code,name FROM plans')}
    previous = names[row['gift_plan']] if active else names['free']
    detail = f"{previous} → {names[code]}"
    if until:
        detail += f" · 增加 {form['days']} 天 · 到期 {datetime.fromtimestamp(until, CST):%Y-%m-%d %H:%M}"
    audit(db, ADMIN, action, slot, detail)


def manage(token, pool, form):
    """Admin-only writes. A suspended member retains ownership and all data."""
    slot, action = form.get('member'), form.get('action')
    with database(write=True) as db:
        require_user(db, ADMIN, token)
        if action == 'create':
            slot = create_member(db, pool, form.get('username', ''), form.get('label', ''))
        else:
            row = db.execute('SELECT * FROM owners WHERE slot=%s AND slot<>%s AND parent_slot IS NULL',
                             (slot, ADMIN)).fetchone()
            if not row:
                raise Denied('会员不存在。')
            if action in ('disable', 'enable'):
                db.execute('UPDATE owners SET active=%s WHERE slot=%s', (action == 'enable', slot))
                revoke_access(db, slot, children=True)
                audit(db, ADMIN, '恢复会员' if action == 'enable' else '暂停会员', slot)
                assign_waiting(db, pool)
                return None
            if action == 'grant':
                require_user(db, ADMIN, token, form.get('current', ''))
                _grant(db, row, pool, form)
                return None
            if action != 'reset':
                raise Denied('未知会员操作。')
        password = secrets.token_urlsafe(18)
        _set_password(db, slot, password, True)
        audit(db, ADMIN, '创建会员' if action == 'create' else '重置密码', slot)
        return slot, password


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='J-hub 平台管理员恢复')
    parser.add_argument('--reset-admin', action='store_true', required=True)
    parser.parse_args()
    initialize(reset_admin=True)
    print('管理员会话已撤销，请读取 initial-admin-password，然后登录并修改密码。')
