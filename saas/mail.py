"""Email ownership, recovery and allocation of previously unused workspaces."""
from __future__ import annotations

import hmac
import logging
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage

from . import accounts
from .accounts import ADMIN, Denied, audit, database
from .settings import EMAIL

PURPOSES = {'register': '注册会员', 'recover': '找回密码', 'bind': '验证邮箱'}


def deliver(config, address, subject, text):
    message = EmailMessage()
    message['Subject'] = 'J-hub · ' + subject
    message['From'] = config.smtp_from
    message['To'] = address
    message.set_content(text)
    context = ssl.create_default_context()
    if config.smtp_ssl:
        server = smtplib.SMTP_SSL(config.smtp_host, config.smtp_port, timeout=12, context=context)
    else:
        server = smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=12)
    with server:
        if not config.smtp_ssl:
            server.starttls(context=context)
        if config.smtp_user:
            server.login(config.smtp_user, config.smtp_password)
        server.send_message(message)


def send_code(config, origin, slot, token, purpose, address):
    """Background job: identical HTTP response for known, unknown and limited emails."""
    now = int(time.time())
    if not config.smtp_host or purpose not in PURPOSES or (purpose == 'register' and not config.signup):
        return
    if not EMAIL.fullmatch(address) or len(address) > 80:
        return
    with database(write=True) as db:
        db.execute('DELETE FROM mail_requests WHERE created<=%s', (now - 3600,))
        db.execute('DELETE FROM mail_codes WHERE expires<=%s', (now,))
        digest = accounts._digest(address)
        recent = db.execute('SELECT count(*) AS total,max(created) AS latest FROM mail_requests WHERE address=%s', (digest,)).fetchone()
        if recent['total'] >= 5 or (recent['latest'] and recent['latest'] > now - 60):
            return
        if db.execute('SELECT count(*) AS total FROM mail_requests WHERE created>%s', (now - 60,)).fetchone()['total'] >= 30:
            return
        db.execute('INSERT INTO mail_requests(address,created) VALUES(%s,%s)', (digest, now))
        existing = db.execute('SELECT * FROM owners WHERE email=%s OR login=%s', (address, address)).fetchone()
        if purpose == 'register':
            if slot or existing:
                return
            target = ''
        elif purpose == 'recover':
            if (not existing or existing['email'] != address or existing['slot'] == ADMIN or slot
                    or not accounts.effective_user(db, existing)):
                return
            target = existing['slot']
        else:
            user = accounts._owner(db, slot, token)
            if (slot == ADMIN or not user or user['temporary'] or user['email']
                    or (existing and existing['slot'] != slot)):
                return
            target = slot
        code = secrets.token_urlsafe(18)
        db.execute('''INSERT INTO mail_codes VALUES(%s,%s,%s,%s,%s) AS new
                      ON DUPLICATE KEY UPDATE slot=new.slot,digest=new.digest,expires=new.expires''',
                   (address, purpose, target, accounts._digest(code), now + 900))
    link = origin
    title = PURPOSES[purpose]
    try:
        deliver(config, address, title, f'请在 J-hub 的「{title}」页面输入以下验证码：\n\n{code}\n\n'
                f'验证码 15 分钟内有效，仅可使用一次。请勿转发给任何人。\n站点：{link}/\n'
                '如果不是你本人操作，请忽略此邮件。')
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        # Do not log recipients, mail server exception text, codes or credentials.
        logging.getLogger('uvicorn.error').warning('J-hub 邮件投递失败：%s', type(exc).__name__)
        with database(write=True) as db:
            db.execute('DELETE FROM mail_codes WHERE digest=%s', (accounts._digest(code),))
            audit(db, 'system', '邮件投递失败', target or 'portal', type(exc).__name__)


def confirm(pool, slot, token, purpose, form):
    address = form.get('email', '').strip().lower()
    password = form.get('password', '')
    now = int(time.time())
    if purpose != 'bind':
        accounts.check_password(password, form.get('confirm', ''))
    with database(write=True) as db:
        row = db.execute('SELECT * FROM mail_codes WHERE email=%s AND purpose=%s AND expires>%s',
                         (address, purpose, now)).fetchone()
        if not row or not hmac.compare_digest(row['digest'], accounts._digest(form.get('code', '').strip())):
            raise Denied('验证码无效或已过期，请重新申请。')
        db.execute('DELETE FROM mail_codes WHERE email=%s AND purpose=%s', (address, purpose))
        existing = db.execute('SELECT * FROM owners WHERE email=%s OR login=%s', (address, address)).fetchone()
        target = row['slot']
        if purpose == 'register' and not slot and not existing:
            target = accounts.create_member(db, pool, address, form.get('label', ''), verified=True)
            accounts._set_password(db, target, password, False)
            audit(db, target, '邮箱注册会员', target)
        elif (purpose == 'recover' and existing and existing['email'] == address
              and target == existing['slot'] and target != ADMIN and not slot
              and accounts.effective_user(db, existing)):
            accounts._set_password(db, target, password, False)
            audit(db, target, '通过邮箱重置密码', target)
        elif purpose == 'bind' and slot == target and slot != ADMIN and (not existing or existing['slot'] == slot):
            user = accounts.require_user(db, slot, token, form.get('current', ''))
            if user['email']:
                raise Denied('邮箱已绑定。')
            db.execute('UPDATE owners SET email=%s WHERE slot=%s', (address, slot))
            audit(db, slot, '验证并绑定邮箱', slot)
        else:
            raise Denied('无法完成验证，请重新申请或联系管理员。')
        return target
