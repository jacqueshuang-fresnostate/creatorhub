"""Host-side, offline backup and non-destructive restore of a complete J-hub pool.

Use only trusted snapshots on encrypted storage. Never mounts the Docker socket into
an application container. The operator must stop the stack and start it afterwards.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

# The image already contains Python 3.12. Skip ephemeral Chromium sockets and links;
# restoring symlinks or devices from a member volume would be unsafe.
ARCHIVE = '''
import os,sys,tarfile
os.chdir('/state')
with tarfile.open(fileobj=sys.stdout.buffer, mode='w|gz') as archive:
    archive.dereference = False
    for item in sorted(os.listdir('.')):
        archive.add(item, filter=lambda entry: entry if entry.isfile() or entry.isdir() else None)
'''
EXTRACT = '''
import os,sys,tarfile
os.chdir('/state')
if os.listdir('.'):
    sys.exit('目标卷不是空卷')
with tarfile.open(fileobj=sys.stdin.buffer, mode='r|gz') as archive:
    for item in archive:
        if not (item.isfile() or item.isdir()):
            sys.exit('不支持的文件类型')
        archive.extract(item, filter='data')
'''
MARK_RESTORE = '''
from pathlib import Path
root = Path('/state')
if not all((root / f).is_file() and (root / f).stat().st_size for f in ('mysql-instance', 'mysql-password')):
    raise SystemExit('未找到已初始化的网关数据，请检查还原的卷')
(root / 'revoke-on-restore').touch()
'''


def docker(*args):
    return subprocess.check_output(['docker', *args], text=True).strip()


def volumes(project, expected):
    names = docker('volume', 'ls', '-q', '--filter', 'label=com.docker.compose.project=' + project).splitlines()
    found = {}
    for name in names:
        label = docker('volume', 'inspect', '-f', '{{index .Labels "com.docker.compose.volume"}}', name)
        if label not in expected or label in found:
            raise SystemExit('项目中有未知或重复的卷，拒绝继续')
        if docker('ps', '-q', '--filter', 'volume=' + name):
            raise SystemExit('请先停止整套编排，再进行备份或恢复')
        found[label] = name
    if expected != set(found):
        raise SystemExit('会员系统缺卷：' + ', '.join(sorted(expected - set(found))))
    return found


def inspect_service(project, service):
    containers = docker('ps', '-aq', '--filter', 'label=com.docker.compose.project=' + project,
                        '--filter', 'label=com.docker.compose.service=' + service,
                        '--filter', 'label=com.docker.compose.oneoff=False').splitlines()
    if len(containers) != 1:
        raise SystemExit(f'找不到唯一的 {service} 容器，请使用 compose stop 而不是 down')
    info = json.loads(docker('inspect', '-f', '{{json .}}', containers[0]))
    if info['State']['Running']:
        raise SystemExit('请先停止整套编排，再进行备份或恢复')
    return info


def environment(info, key):
    return next((s.split('=', 1)[1] for s in info['Config']['Env'] if s.startswith(key + '=')), '')


def inventory(project):
    """Use the stopped gateway as the source of truth, even when a whole volume pair is gone."""
    if not re.fullmatch('[a-z0-9][a-z0-9_-]*', project):
        raise SystemExit('请指定准确的 Compose 项目名')
    gateway = inspect_service(project, 'gateway')
    workspaces = [name.strip() for name in environment(gateway, 'JHUB_WORKSPACES').split(',')]
    if len(workspaces) != len(set(workspaces)) or not all(re.fullmatch('team-[a-z0-9-]+', n) for n in workspaces):
        raise SystemExit('网关工作台清单缺失、重复或不符合标准编排名')
    layout = {
        'gateway': {'/var/lib/jhub': 'portal-state'},
        'db-init': {'/var/lib/jhub': 'portal-state', '/var/lib/jhub-db': 'mysql-config',
                    '/var/lib/jhub-flyway': 'flyway-secret'},
        'mysql': {'/var/lib/mysql': 'mysql-data', '/docker-entrypoint-initdb.d': 'mysql-config'},
        'flyway': {'/run/jhub-flyway': 'flyway-secret'},
    }
    for name in workspaces:
        suffix = name[5:]
        layout['gateway']['/run/jhub/' + name] = 'key-' + suffix
        layout[name] = {'/var/lib/jhub': 'state-' + suffix, '/var/lib/jhub-bridge': 'key-' + suffix}
    group = volumes(project, {label for mounts in layout.values() for label in mounts.values()})
    images = {}
    for name, mounts in layout.items():
        info = gateway if name == 'gateway' else inspect_service(project, name)
        images[name] = info['Image']
        if name in workspaces and environment(info, 'JHUB_WORKSPACE') != name:
            raise SystemExit(f'{name} 的工作台标识不匹配')
        if name not in ('mysql', 'flyway') and images[name] != gateway['Image']:
            raise SystemExit(f'{name} 与网关镜像不一致')
        actual = {m['Destination']: m.get('Name') for m in info['Mounts'] if m['Type'] != 'tmpfs'}
        if actual != {destination: group[label] for destination, label in mounts.items()}:
            raise SystemExit(f'{name} 挂载与预期卷组不一致')
    return group, images, workspaces


def verify_manifest(info, group, images, workspaces):
    # v2 recorded only three service IDs. All current workers must still match the gateway.
    version = info['version']
    if version == 2:
        images = {name: images[name] for name in ('gateway', 'mysql', 'flyway')}
    elif version != 3 or info.get('workspaces') != workspaces:
        raise SystemExit('快照版本或工作台清单不一致，请使用备份时的编排')
    if set(info['volumes']) != set(group) or info['images'] != images:
        raise SystemExit('快照卷组或镜像不一致，请使用备份时的编排和相同镜像')


def checksum(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def main(args):
    os.umask(0o077)
    if (args.action == 'mark-restore') != (args.directory is None):
        raise SystemExit('backup 和 restore 需要快照目录，mark-restore 只能指定已停机的还原项目及镜像')
    group, images, workspaces = inventory(args.project)
    image = docker('image', 'inspect', '-f', '{{.Id}}', args.image)
    if image != images['gateway']:
        raise SystemExit('所选镜像与网关容器版本不一致')

    def run(name, script, *, source=None, destination=None, writable=False):
        mount = 'type=volume,src=' + group[name] + ',dst=/state,volume-nocopy'
        if not writable:
            mount += ',readonly'
        user = '999:999' if name == 'mysql-data' else '10001:10001'
        subprocess.run(['docker', 'run', '--rm', '-i', '--network=none', '--read-only', '--cap-drop=ALL',
                        '--security-opt=no-new-privileges', '--user=' + user, '--mount', mount,
                        '--entrypoint=python', image, '-c', script, name],
                       stdin=source or subprocess.DEVNULL, stdout=destination, check=True)

    if args.action == 'mark-restore':
        run('portal-state', MARK_RESTORE, writable=True)
        print('已标记恢复，网关首次启动时将撤销旧会话和验证码。编排保持停止状态。')
        return

    manifest = args.directory / 'manifest.json'
    if args.action == 'backup':
        args.directory.mkdir(mode=0o700, parents=True, exist_ok=False)
        hashes = {}
        for name in group:
            path = args.directory / (name + '.tar.gz')
            with path.open('xb') as file:
                run(name, ARCHIVE, destination=file)
            hashes[name] = checksum(path)
        manifest.write_text(json.dumps({'version': 3, 'images': images, 'workspaces': workspaces,
                                        'volumes': hashes}, indent=2) + '\n')
    else:
        info = json.loads(manifest.read_text())
        verify_manifest(info, group, images, workspaces)
        for name in group:
            if checksum(args.directory / (name + '.tar.gz')) != info['volumes'][name]:
                raise SystemExit('快照校验失败：' + name)
            run(name, "import os,sys; sys.exit('目标卷非空，拒绝覆盖') if os.listdir('/state') else None")
        for name in group:
            with (args.directory / (name + '.tar.gz')).open('rb') as source:
                run(name, EXTRACT, source=source, writable=True)
        run('portal-state', MARK_RESTORE, writable=True)
    print(f'{args.action}: {len(group)} 个卷处理完成。编排保持停止状态。')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='离线备份完整会员系统，或恢复到新建的空编排')
    parser.add_argument('action', choices=('backup', 'restore', 'mark-restore'))
    parser.add_argument('project', help='Compose 项目名')
    parser.add_argument('directory', nargs='?', type=Path, help='加密磁盘上的快照目录，1Panel 原生还原后标记时省略')
    parser.add_argument('--image', required=True, help='已下载的 J-hub 镜像，恢复时需与原快照完全一致')
    main(parser.parse_args())
