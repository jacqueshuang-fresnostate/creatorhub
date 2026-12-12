"""Offline Compose job: provision per-installation MySQL credentials, not schema."""
import secrets
from pathlib import Path

MYSQL = Path('/var/lib/jhub-db')
FLYWAY = Path('/var/lib/jhub-flyway/password')
GATEWAY = Path('/var/lib/jhub/mysql-password')


def write(path, value, mode=0o600):
    with path.open('x', encoding='ascii') as handle:
        path.chmod(mode)
        handle.write(value + '\n')


def main():
    root, init = MYSQL / 'credentials' / 'root', MYSQL / '01-users.sql'
    files = (root, init, FLYWAY, GATEWAY)
    if any(path.exists() for path in files):
        if not all(path.is_file() and path.stat().st_size for path in files):
            raise RuntimeError('数据库凭据卷不完整，请核对项目名并恢复成套备份，不能重新生成部分密码。')
        return
    if GATEWAY.with_name('mysql-instance').exists():
        raise RuntimeError('检测到历史 MySQL 标识但凭据丢失，请恢复备份。')
    # The official MySQL entrypoint reads these as UID 999. Only the database
    # receives this directory. The other two services receive one password each.
    root.parent.mkdir(mode=0o755, exist_ok=True)
    root.parent.chmod(0o755)
    app, flyway = secrets.token_hex(32), secrets.token_hex(32)
    write(root, secrets.token_hex(32), 0o444)
    write(FLYWAY, flyway)
    write(GATEWAY, app)
    write(init, f"""CREATE USER 'jhub_app'@'%' IDENTIFIED BY '{app}' REQUIRE SSL;
CREATE USER 'jhub_flyway'@'%' IDENTIFIED BY '{flyway}' REQUIRE SSL;
GRANT ALL ON jhub.* TO 'jhub_flyway'@'%' WITH GRANT OPTION;""", 0o444)


if __name__ == '__main__':
    main()
