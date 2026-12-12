"""Render a larger, independent workbench pool; never access the Docker daemon."""
import argparse
import copy
import string
from pathlib import Path

import yaml


def expand(compose, count):
    services = compose['services']
    gateway = services['gateway']
    names = gateway['environment']['JHUB_WORKSPACES'].split(',')
    if count < len(names):
        raise ValueError('不支持缩容。请保留已有会员的全部数据卷和服务。')
    # A customized pre-upgrade template may lack the migration gate.
    for worker in [compose['x-workspace'], *(services[name] for name in names)]:
        worker.setdefault('depends_on', {})['flyway'] = {'condition': 'service_completed_successfully'}
    for i in range(len(names), count):
        suffix = string.ascii_lowercase[i] if i < 26 else str(i + 1)
        name = 'team-' + suffix
        network, key, state = 'net-' + suffix, 'key-' + suffix, 'state-' + suffix
        if (name in services or network in compose['networks'] or key in compose['volumes']
                or state in compose['volumes']):
            raise ValueError(f'{name} 命名冲突，未生成编排')
        names.append(name)
        compose['networks'][network] = {}
        compose['volumes'][key] = {}
        compose['volumes'][state] = {}
        gateway['networks'].append(network)
        gateway['volumes'].append(f'{key}:/run/jhub/{name}:ro')
        gateway['depends_on'][name] = {'condition': 'service_started'}
        worker = copy.deepcopy(compose['x-workspace'])
        worker['networks'] = [network]
        worker['volumes'] = [f'{state}:/var/lib/jhub', f'{key}:/var/lib/jhub-bridge']
        worker['environment'] = {'TZ': 'Asia/Shanghai', 'JHUB_WORKSPACE': name}
        services[name] = worker
    gateway['environment']['JHUB_WORKSPACES'] = ','.join(names)
    return compose


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='生成 J-hub 会员工作台扩容编排，输出至标准输出。')
    parser.add_argument('count', type=int, help='目标工作台总数，不是新增数量')
    parser.add_argument('--file', type=Path, default=Path(__file__).resolve().parents[1] / 'docker-compose.saas.yml')
    args = parser.parse_args()
    result = expand(yaml.safe_load(args.file.read_text(encoding='utf-8')), args.count)
    print(yaml.safe_dump(result, sort_keys=False, allow_unicode=True))
