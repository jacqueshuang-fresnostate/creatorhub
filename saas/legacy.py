"""One-time, read-only import of a stopped v0–v2 SQLite gateway into fresh MySQL.

Only application data is copied. Flyway owns the target schema. No legacy
session or email verification code crosses this trust boundary.
"""
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path

SOURCE = Path('portal.sqlite3')
OWNER = ('login', 'label', 'salt', 'verifier', 'temporary', 'active', 'failures', 'locked_until',
         'workspace', 'binding', 'email', 'plan', 'valid_until', 'otp_step', 'gift_plan', 'gift_until')
TABLES = {
    'invites': 'id digest created expires used_by revoked',
    'orders': 'id slot plan cents channel created status checkout checkout_url reference paid ends refunded refund_ref instructions',
    'payment_events': 'event_id received order_id',
    'usage': 'slot month ai',
    'audit': 'id created actor action target detail',
    'mail_requests': 'address created',
}


def import_legacy(db):
    if not SOURCE.exists():
        return False
    with closing(sqlite3.connect('file:portal.sqlite3?mode=ro', uri=True)) as source:
        source.row_factory = sqlite3.Row
        source.execute('PRAGMA trusted_schema=OFF')
        source.execute('BEGIN')
        if source.execute('PRAGMA user_version').fetchone()[0] > 2 or source.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
            raise RuntimeError('无法识别旧会员库版本或完整性检查失败，未导入')
        tables = {r[0] for r in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        admin = False
        for row in source.execute('SELECT * FROM owners ORDER BY rowid'):
            record = dict(row)
            slot = record['slot']
            # Before the shared portal was introduced the ID was the workspace name.
            record.setdefault('workspace', None if slot == 'admin' else slot)
            record['binding'] = record.get('binding') or secrets.token_hex(32)
            fields = [key for key in OWNER if key in record]
            values = tuple(record[key] for key in fields)
            if slot == 'admin':
                if not record.get('verifier') or not record.get('salt'):
                    raise RuntimeError('旧管理员凭据不完整，请先恢复旧系统')
                admin = True
                updates = ','.join(key + '=%s' for key in fields)
                db.execute(f"UPDATE owners SET {updates} WHERE slot='admin'", values)
            else:
                params = ','.join(['%s'] * len(fields))
                db.execute(f"INSERT INTO owners(slot,{','.join(fields)}) VALUES(%s,{params})", (slot, *values))
        if not admin:
            raise RuntimeError('旧会员库缺少管理员，不能在已有数据上初始化新管理员')
        for name, columns in TABLES.items():
            if name not in tables:
                continue
            fields = columns.split()
            destination = 'ai_usage' if name == 'usage' else name
            insert_fields = fields
            if name == 'orders':
                # SQLite orders predate editable names. Preserve the imported tier's label.
                names = {row['code']: row['name'] for row in db.execute('SELECT code,name FROM plans')}
                insert_fields = [*fields, 'plan_name']
            statement = f"INSERT INTO {destination} ({','.join(insert_fields)}) VALUES ({','.join(['%s'] * len(insert_fields))})"
            for row in source.execute(f"SELECT {','.join(fields)} FROM {name} ORDER BY rowid"):
                values = (*row, names[row['plan']]) if name == 'orders' else tuple(row)
                db.execute(statement, values)
        if 'security' in tables:
            for row in source.execute('SELECT otp FROM security WHERE id=1'):
                db.execute('UPDATE portal_state SET otp=%s WHERE id=1', (row['otp'],))
    return True
