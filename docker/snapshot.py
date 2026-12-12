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
if sys.argv[1] == 'portal-state':
    # First startup must invalidate sessions in MySQL before accepting traffic.
    open('revoke-on-restore', 'w').close()
'''


def docker(*args):
    return subprocess.check_output(['docker', *args], text=True).strip()


def volumes(project):
    if not re.fullmatch('[a-z0-9][a-z0-9_-]*', project):
        raise SystemExit('请指定准确的 Compose 项目名')
    names = docker('volume', 'ls', '-q', '--filter', 'label=com.docker.compose.project=' + project).splitlines()
    found = {}
    for name in names:
        label = docker('volume', 'inspect', '-f', '{{index .Labels "com.docker.compose.volume"}}', name)
        if not re.fullmatch('portal-state|mysql-data|mysql-config|flyway-secret|(?:state|key)-[a-z0-9-]+', label) or label in found:
            raise SystemExit('项目中有未知或重复的卷，拒绝继续')
        if docker('ps', '-q', '--filter', 'volume=' + name):
            raise SystemExit('请先停止整套编排，再进行备份或恢复')
        found[label] = name
    keys = {label[4:] for label in found if label.startswith('key-')}
    states = {label[6:] for label in found if label.startswith('state-')}
    required = {'portal-state', 'mysql-data', 'mysql-config', 'flyway-secret'}
    if not keys or keys != states or not required.issubset(found):
        raise SystemExit('未找到完整的会员系统卷组')
    return found


def service_image(project, service):
    containers = docker('ps', '-aq', '--filter', 'label=com.docker.compose.project=' + project,
                        '--filter', 'label=com.docker.compose.service=' + service,
                        '--filter', 'label=com.docker.compose.oneoff=False').splitlines()
    if len(containers) != 1:
        raise SystemExit(f'找不到唯一的 {service} 容器，请使用 compose stop 而不是 down')
    return docker('inspect', '-f', '{{.Image}}', containers[0])


def checksum(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def main(args):
    os.umask(0o077)
    group = volumes(args.project)
    image = docker('image', 'inspect', '-f', '{{.Id}}', args.image)
    if image != service_image(args.project, 'gateway'):
        raise SystemExit('所选镜像与网关容器版本不一致')
    # An offline physical MySQL backup requires the exact database build too.
    images = {name: service_image(args.project, name) for name in ('gateway', 'mysql', 'flyway')}
    manifest = args.directory / 'manifest.json'

    def run(name, script, *, source=None, destination=None):
        mount = 'type=volume,src=' + group[name] + ',dst=/state,volume-nocopy'
        if source is None:
            mount += ',readonly'
        user = '999:999' if name == 'mysql-data' else '10001:10001'
        subprocess.run(['docker', 'run', '--rm', '-i', '--network=none', '--read-only', '--cap-drop=ALL',
                        '--security-opt=no-new-privileges', '--user=' + user, '--mount', mount,
                        '--entrypoint=python', image, '-c', script, name],
                       stdin=source or subprocess.DEVNULL, stdout=destination, check=True)

    if args.action == 'backup':
        args.directory.mkdir(mode=0o700, parents=True, exist_ok=False)
        hashes = {}
        for name in group:
            path = args.directory / (name + '.tar.gz')
            with path.open('xb') as file:
                run(name, ARCHIVE, destination=file)
            hashes[name] = checksum(path)
        manifest.write_text(json.dumps({'version': 2, 'images': images, 'volumes': hashes}, indent=2) + '\n')
    else:
        info = json.loads(manifest.read_text())
        if info['version'] != 2 or set(info['volumes']) != set(group) or info['images'] != images:
            raise SystemExit('快照版本、卷组或镜像不一致；请使用备份时的编排和相同镜像')
        for name in group:
            if checksum(args.directory / (name + '.tar.gz')) != info['volumes'][name]:
                raise SystemExit('快照校验失败：' + name)
            run(name, "import os,sys; sys.exit('目标卷非空，拒绝覆盖') if os.listdir('/state') else None")
        for name in group:
            with (args.directory / (name + '.tar.gz')).open('rb') as source:
                run(name, EXTRACT, source=source)
    print(f'{args.action}: {len(group)} 个卷处理完成。编排保持停止状态。')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='离线备份完整会员系统，或恢复到新建的空编排')
    parser.add_argument('action', choices=('backup', 'restore'))
    parser.add_argument('project', help='Compose 项目名')
    parser.add_argument('directory', type=Path, help='加密磁盘上的快照目录')
    parser.add_argument('--image', required=True, help='已下载的 J-hub 镜像，恢复时需与原快照完全一致')
    main(parser.parse_args())
