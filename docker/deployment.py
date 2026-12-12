"""Render a digest-locked release or an offline recovery drill. Never starts Docker."""
from __future__ import annotations

import argparse
import re
from pathlib import Path


def pinned(template, app, flyway, mysql):
    """Replace only image defaults in the source template. Keep comments and 1Panel variables."""
    for ref in (app, flyway, mysql):
        if not re.fullmatch(r'[a-z0-9][a-z0-9._/-]*@sha256:[0-9a-f]{64}', ref):
            raise ValueError('编排必须使用完整的镜像仓库名和 sha256 摘要')
    if flyway.split('@')[0] != app.split('@')[0] + '-flyway':
        raise ValueError('迁移镜像和应用镜像仓库不匹配')
    for pattern, ref in [
        (r'"\$\{JHUB_IMAGE:-[^}]+\}"', app),
        (r'"\$\{JHUB_FLYWAY_IMAGE:-[^}]+\}"', flyway),
        (r'mysql:8\.4', mysql),
    ]:
        template, replaced = re.subn(r'(?m)^( +image: )' + pattern + '$', r'\1"' + ref + '"', template)
        if replaced != 1:
            raise ValueError('编排模板已变更，无法唯一确定待锁定的镜像')
    return '# 已固定应用、Flyway 和 MySQL 镜像摘要。\n' + template


CHECK_STATE = """
from pathlib import Path
for name in ('mysql-instance', 'mysql-password', 'revoke-on-restore'):
    if not Path(name).is_file():
        raise SystemExit('缺少已还原的网关数据或撤销标记，请先执行 restore 或 mark-restore')
"""
CHECK_WORKSPACE = """
import sqlite3, yaml
from pathlib import Path
cfg = yaml.safe_load(Path('config.yaml').read_text()) or {}
db = Path((cfg.get('storage') or {}).get('db_path', 'data/creatorhub.db')).resolve()
with sqlite3.connect(db.as_uri() + '?mode=ro', uri=True) as conn:
    if conn.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
        raise SystemExit('SQLite 完整性检查失败')
    conn.execute('SELECT 1 FROM publishtask LIMIT 1')
print('工作台 SQLite 检查通过')
"""
CHECK_GATEWAY = """
from saas.accounts import initialize
from saas.database import database
initialize()
with database() as db:
    for table in ('sessions', 'mail_codes', 'owners', 'orders'):
        n = db.execute('SELECT COUNT(*) AS n FROM ' + table).one()['n']
        if table in ('sessions', 'mail_codes') and n:
            raise SystemExit('旧会话或验证码未撤销')
        print(table, n)
print('网关恢复检查通过')
"""


def drill(compose):
    """Use fresh project-scoped resources. Never start production endpoints or task loops."""
    services = compose['services']
    gateway = services['gateway']
    names = [s.strip() for s in gateway['environment']['JHUB_WORKSPACES'].split(',')]
    if set(services) != {'mysql', 'db-init', 'flyway', 'gateway', *names} or not all(
            re.fullmatch(r'team-[a-z0-9-]+', name) for name in names):
        raise ValueError('演练仅支持标准会员编排及其扩容版本')
    volumes = compose['volumes']
    if any(volumes.values()):
        raise ValueError('演练只允许使用项目独立的新卷')
    # Whitelist fields so custom ports, extra networks, hooks and credentials do not carry over.
    result = {'services': {}, 'networks': {'db': {'internal': True}}, 'volumes': volumes}
    for name, source in services.items():
        service = result['services'][name] = {
            'image': source['image'], 'volumes': source['volumes'], 'restart': 'no',
        }
        for mount in service['volumes']:
            label = mount.split(':', 1)[0] if isinstance(mount, str) else mount['source']
            if label not in volumes or isinstance(mount, dict) and mount['type'] != 'volume':
                raise ValueError('演练不支持宿主目录挂载')
        if name in ('mysql', 'flyway', 'gateway'):
            service['networks'] = ['db']
        else:
            service['network_mode'] = 'none'
        if name == 'mysql':
            for key in ('environment', 'command', 'healthcheck', 'stop_grace_period', 'depends_on'):
                service[key] = source[key]
        elif name == 'flyway':
            service.update(command=['validate'], environment=source['environment'], depends_on=source['depends_on'])
        else:
            script = CHECK_STATE if name == 'db-init' else CHECK_GATEWAY if name == 'gateway' else CHECK_WORKSPACE
            service.update(entrypoint=['python', '-c', script], healthcheck={'disable': True}, cap_drop=['ALL'])
            if name == 'gateway':
                service['environment'] = {k: source['environment'][k] for k in
                                          ('JHUB_MYSQL_HOST', 'JHUB_MYSQL_PASSWORD_FILE', 'JHUB_WORKSPACES')}
                service['depends_on'] = {'mysql': {'condition': 'service_healthy'}}
                for dependency in ['flyway', *names]:
                    service['depends_on'][dependency] = {'condition': 'service_completed_successfully'}
            elif name in names:
                service['environment'] = {'JHUB_WORKSPACE': name}
                service['depends_on'] = {'flyway': {'condition': 'service_completed_successfully'}}
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='生成固定版本的 1Panel 编排或独立的离线演练编排')
    actions = parser.add_subparsers(dest='action', required=True)
    release = actions.add_parser('pin')
    release.add_argument('file', type=Path)
    for image in ('app', 'flyway', 'mysql'):
        release.add_argument(image, help='镜像名@sha256:摘要')
    actions.add_parser('drill').add_argument('file', type=Path, help='与备份匹配的原始编排')
    args = parser.parse_args()
    original = args.file.read_text(encoding='utf-8')
    if args.action == 'pin':
        print(pinned(original, args.app, args.flyway, args.mysql), end='')
    else:
        import yaml

        print('# 仅用于新项目离线演练，不启动 Web 服务和后台任务。')
        print(yaml.safe_dump(drill(yaml.safe_load(original)), sort_keys=False, allow_unicode=True))
