"""MySQL-only membership store. Schema and seed data are owned by Flyway."""
from __future__ import annotations

import os
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from sqlalchemy import URL, create_engine
from sqlalchemy.exc import SQLAlchemyError


@lru_cache(maxsize=1)
def engine():
    source = os.getenv('JHUB_MYSQL_PASSWORD_FILE')
    password = Path(source).read_text().strip() if source else os.environ['JHUB_MYSQL_PASSWORD']
    if not password:
        raise RuntimeError('缺少会员数据库密码')
    url = URL.create('mysql+pymysql', username='jhub_app', password=password, database='jhub',
                     host=os.environ['JHUB_MYSQL_HOST'], port=int(os.getenv('JHUB_MYSQL_PORT', '3306')))
    ca = os.getenv('JHUB_MYSQL_CA')
    # Default Compose: private network, encrypted transport enforced by MySQL.
    tls = {'ca': ca, 'check_hostname': True} if ca else {'check_hostname': False}
    return create_engine(url, pool_size=8, max_overflow=12, pool_timeout=10, pool_pre_ping=True,
                         pool_recycle=900, isolation_level='READ COMMITTED', hide_parameters=True,
                         connect_args={'charset': 'utf8mb4', 'binary_prefix': True, 'ssl': tls,
                                       'connect_timeout': 3, 'read_timeout': 30, 'write_timeout': 15})


class Transaction:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, statement, parameters=()):
        result = self.connection.exec_driver_sql(statement, parameters)
        return result.mappings() if result.returns_rows else result


@contextmanager
def database(*, write=False):
    with engine().begin() as connection:
        db = Transaction(connection)
        if write:
            # Serialize cross-account changes (shared invite, identity namespace,
            # workspace queue, subscription and settlement) across connections.
            # Independent AI counters lock only their own member row instead.
            db.execute('SELECT id FROM portal_state WHERE id=1 FOR UPDATE').one()
        yield db


def ready():
    try:
        with database() as db:
            return bool(db.execute('SELECT initialized FROM portal_state WHERE id=1').one()['initialized'])
    except SQLAlchemyError:
        return False
