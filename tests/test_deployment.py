"""Offline checks for 1Panel templates and snapshots. Never connects to a Docker daemon."""
import argparse
import importlib.util
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = (ROOT / 'docker-compose.saas.yml').read_text(encoding='utf-8')


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'docker' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


deployment = load_script('deployment')
snapshot = load_script('snapshot')
expand = load_script('expand').expand


class DeploymentTest(unittest.TestCase):
    def test_migration_gates_all_workers_including_expansion(self):
        for count in (2, 4, 27):
            compose = yaml.safe_load(TEMPLATE)
            if count > 2:
                compose = expand(compose, count)
            names = compose['services']['gateway']['environment']['JHUB_WORKSPACES'].split(',')
            self.assertEqual(len(names), count)
            for name in ['gateway', *names]:
                self.assertEqual(compose['services'][name]['depends_on']['flyway']['condition'],
                                 'service_completed_successfully')

    def test_release_pins_every_image_and_preserves_other_settings(self):
        app = 'ghcr.io/example/j-hub@sha256:' + '1' * 64
        flyway = 'ghcr.io/example/j-hub-flyway@sha256:' + '2' * 64
        mysql = 'mysql@sha256:' + '3' * 64
        locked = deployment.pinned(TEMPLATE, app, flyway, mysql)
        self.assertNotIn(':latest', locked)
        compose = expand(yaml.safe_load(locked), 4)
        for name, service in compose['services'].items():
            self.assertEqual(service['image'], {'mysql': mysql, 'flyway': flyway}.get(name, app))
        self.assertIn('${JHUB_PUBLIC_ORIGIN:-}', locked)
        for bad in ('', 'app:latest', app[:-1], app + '\n'):
            with self.assertRaises(ValueError):
                deployment.pinned(TEMPLATE, bad, flyway, mysql)
        with self.assertRaises(ValueError):
            deployment.pinned(TEMPLATE.replace('mysql:8.4', 'mysql:9'), app, flyway, mysql)

    def test_drill_never_starts_application_or_publishes_ports(self):
        compose = expand(yaml.safe_load(TEMPLATE), 3)
        drill = deployment.drill(compose)
        self.assertEqual(drill['networks'], {'db': {'internal': True}})
        self.assertEqual(drill['volumes'], compose['volumes'])
        for name, service in drill['services'].items():
            self.assertNotIn('ports', service)
            self.assertEqual(service['restart'], 'no')
            self.assertEqual(service['image'], compose['services'][name]['image'])
            if name in ('mysql', 'gateway', 'flyway'):
                self.assertEqual(service['networks'], ['db'])
            else:
                self.assertEqual(service['network_mode'], 'none')
            if name.startswith('team-'):
                self.assertEqual(service['entrypoint'], ['python', '-c', deployment.CHECK_WORKSPACE])
        gateway = drill['services']['gateway']
        self.assertEqual(gateway['entrypoint'], ['python', '-c', deployment.CHECK_GATEWAY])
        self.assertEqual(set(gateway['environment']), {'JHUB_MYSQL_HOST', 'JHUB_MYSQL_PASSWORD_FILE', 'JHUB_WORKSPACES'})
        self.assertEqual(drill['services']['flyway']['command'], ['validate'])
        compose['volumes']['state-a'] = {'external': True}
        with self.assertRaises(ValueError):
            deployment.drill(compose)

    def test_drill_checks_freshly_restored_marker_and_sqlite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def run(script):
                return subprocess.run([sys.executable, '-c', script], cwd=root, capture_output=True, text=True, check=False)

            (root / 'mysql-instance').write_text('db')
            (root / 'mysql-password').write_text('secret')
            self.assertNotEqual(run(deployment.CHECK_STATE).returncode, 0)
            marked = run(snapshot.MARK_RESTORE.replace("Path('/state')", "Path.cwd()"))
            self.assertEqual(marked.returncode, 0, marked.stderr)
            self.assertTrue((root / 'revoke-on-restore').exists())
            self.assertEqual(run(deployment.CHECK_STATE).returncode, 0)
            (root / 'config.yaml').write_text('storage: {db_path: custom.db}')
            self.assertNotEqual(run(deployment.CHECK_WORKSPACE).returncode, 0)
            self.assertFalse((root / 'custom.db').exists())
            db = sqlite3.connect(root / 'custom.db')
            db.execute('CREATE TABLE publishtask(id INTEGER PRIMARY KEY)')
            db.close()
            checked = run(deployment.CHECK_WORKSPACE)
            self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_drill_verifies_both_session_and_mail_code_revocation(self):
        for stale in (None, 'sessions', 'mail_codes'):
            accounts, database, connection = Mock(), Mock(), Mock()
            database.database.return_value = nullcontext(connection)

            def count(query, accounts=accounts, stale=stale):
                accounts.initialize.assert_called_once_with()
                result = Mock()
                result.one.return_value = {'n': int(query.split()[-1] == stale)}
                return result

            connection.execute.side_effect = count
            modules = {'saas.accounts': accounts, 'saas.database': database}
            with (self.subTest(stale=stale), patch.dict(sys.modules, modules), patch('builtins.print'),
                  self.assertRaises(SystemExit) if stale else nullcontext()):
                exec(deployment.CHECK_GATEWAY, {})  # noqa: S102 - fixed local recovery command, imports mocked


class FakeDocker:
    """Use real Compose mount declarations, project-scoped volume names and fake image IDs."""
    def __init__(self, compose):
        self.volumes = {'test_' + name: name for name in compose['volumes']}
        self.services = {}
        for name, service in compose['services'].items():
            mounts = []
            for mount in service['volumes']:
                if isinstance(mount, str):
                    label, target = mount.split(':')[:2]
                else:
                    label, target = mount['source'], mount['target']
                mounts.append({'Destination': target, 'Name': 'test_' + label, 'Type': 'volume'})
            self.services[name] = {
                'Image': name if name in ('mysql', 'flyway') else 'app',
                'Mounts': mounts,
                'State': {'Running': False},
                'Config': {'Env': [f'{k}={v}' for k, v in service.get('environment', {}).items()]},
            }

    def __call__(self, *args):
        if args[:2] == ('ps', '-aq'):
            name = next(arg for arg in args if arg.startswith('label=com.docker.compose.service=')).split('=')[-1]
            return name if name in self.services else ''
        if args[:2] == ('ps', '-q'):
            return ''
        if args[0] == 'inspect':
            return json.dumps(self.services[args[-1]])
        if args[:2] == ('volume', 'ls'):
            return '\n'.join(self.volumes)
        if args[:2] == ('volume', 'inspect'):
            return self.volumes[args[-1]]
        if args[:2] == ('image', 'inspect'):
            return args[-1]
        raise AssertionError(args)


class InventoryTest(unittest.TestCase):
    def setUp(self):
        self.fake = FakeDocker(yaml.safe_load(TEMPLATE))
        mock = patch.object(snapshot, 'docker', self.fake)
        mock.start()
        self.addCleanup(mock.stop)

    def test_complete_default_expanded_and_drill(self):
        self.assertEqual(len(snapshot.inventory('test')[0]), 8)
        expanded = expand(yaml.safe_load(TEMPLATE), 3)
        with patch.object(snapshot, 'docker', FakeDocker(expanded)):
            group, images, names = snapshot.inventory('test')
            self.assertEqual(len(group), 10)
            self.assertEqual(names, ['team-a', 'team-b', 'team-c'])
            self.assertEqual(set(images), set(expanded['services']))
        with patch.object(snapshot, 'docker', FakeDocker(deployment.drill(expanded))):
            self.assertEqual(snapshot.inventory('test'), (group, images, names))

    def test_reject_both_missing_volumes_even_when_remaining_pairs_match(self):
        del self.fake.volumes['test_key-b'], self.fake.volumes['test_state-b']
        with self.assertRaisesRegex(SystemExit, '缺卷'):
            snapshot.inventory('test')

    def test_reject_wrong_container_mount_and_image(self):
        for service, field, value in [
            ('team-b', 'Image', 'outdated-app'), ('db-init', 'Image', 'outdated-init'),
            ('team-b', 'Mounts', self.fake.services['team-a']['Mounts']),
            ('gateway', 'Mounts', self.fake.services['gateway']['Mounts'][:-1]),
            ('team-a', 'Config', {'Env': ['JHUB_WORKSPACE=team-b']}),
            ('mysql', 'State', {'Running': True}),
        ]:
            with (self.subTest(service=service, field=field), patch.dict(self.fake.services[service], {field: value}),
                  self.assertRaises(SystemExit)):
                snapshot.inventory('test')
        del self.fake.services['team-b']
        with self.assertRaisesRegex(SystemExit, 'team-b'):
            snapshot.inventory('test')

    def test_backup_restore_mark_and_legacy_compatibility(self):
        group, images, names = snapshot.inventory('test')
        with tempfile.TemporaryDirectory() as tmp, patch.object(snapshot.os, 'umask'), \
                patch.object(snapshot.subprocess, 'run') as run, patch('builtins.print'):
            root = Path(tmp) / 'backup'
            args = argparse.Namespace(action='backup', project='test', image='app', directory=root)
            snapshot.main(args)
            info = json.loads((root / 'manifest.json').read_text())
            self.assertEqual(info['version'], 3)
            self.assertEqual(info['images'], images)
            args.action = 'restore'
            snapshot.main(args)
            self.assertIn(snapshot.MARK_RESTORE, run.call_args.args[0])
            run.reset_mock()
            args.action = 'mark-restore'
            args.directory = None
            snapshot.main(args)
            self.assertEqual(run.call_count, 1)
            command = run.call_args.args[0]
            self.assertIn('src=test_portal-state', command[command.index('--mount') + 1])
            self.assertIn('--network=none', command)
            with self.assertRaises(SystemExit):
                snapshot.verify_manifest(info, group, images, list(reversed(names)))
            v2 = {'version': 2, 'volumes': info['volumes'], 'images': {k: images[k] for k in ('gateway', 'mysql', 'flyway')}}
            snapshot.verify_manifest(v2, group, images, names)
            for item in (info, v2):
                with self.assertRaises(SystemExit):
                    snapshot.verify_manifest(item, group, {**images, 'mysql': 'different'}, names)


if __name__ == '__main__':
    unittest.main()
