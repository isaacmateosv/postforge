# Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
# SPDX-License-Identifier: GPL-3.0-or-later
"""WhatsApp engine choice: digest pinning, backup before leaving the tested build, safe return."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / 'lib'))
import desktop_bridge
import desktop_status
import evolution_engine as engine
import pmlib

DIGEST = 'sha256:' + 'ab' * 32
LATEST = 'evoapicloud/evolution-api:v2.4.0@' + DIGEST
LICENSE = {'error': 'service not activated', 'code': 'LICENSE_REQUIRED'}


class Docker:
    """Records docker and SQL calls; each answer can be overridden per test."""
    def __init__(self, migrations=('20240101_init',), pull=0, dump=0, restore=0, up=0):
        self.calls, self.sql = [], []
        self.applied, self.pull, self.dump, self.restore, self.up = list(migrations), pull, dump, restore, up

    def command(self, args, timeout=15):
        self.calls.append(' '.join(args))
        if args[:2] == ['docker', 'pull']:
            return SimpleNamespace(returncode=self.pull, stdout='')
        if args[:3] == ['docker', 'image', 'inspect']:
            return SimpleNamespace(returncode=0, stdout=json.dumps(['evoapicloud/evolution-api@' + DIGEST]))
        if args[:3] == ['docker', 'compose', 'up']:
            return SimpleNamespace(returncode=self.up, stdout='')
        return SimpleNamespace(returncode=0, stdout='')

    def run(self, args, **kwargs):
        if 'pg_dump' in args:
            self.calls.append('pg_dump')
            if not self.dump:
                kwargs['stdout'].write(b'PGDMP')
            return SimpleNamespace(returncode=self.dump)
        if 'pg_restore' in args:
            self.calls.append('pg_restore')
            return SimpleNamespace(returncode=self.restore)
        raise AssertionError(args)

    def psql(self, sql, env):
        self.sql.append(sql)
        if '_prisma_migrations' in sql:
            return [[name] for name in self.applied]
        return []


class EngineChoice(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        (self.root / 'run').mkdir()
        self.env = self.root / '.env'
        self.env.write_text('POSTGRES_USER=postiz\nAUTHENTICATION_API_KEY=synthetic\n')
        self.progress = []
        for target, value in (('ROOT', self.root), ('BACKUPS', self.root / 'backups/evolution-engine')):
            patcher = patch.object(engine, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for target, value in (('progress', lambda *args, **kwargs: self.progress.append((args, kwargs))),
                              ('wait_ready', lambda timeout=300: None)):
            patcher = patch.object(engine, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(engine.pmlib, 'load_env', return_value={'POSTGRES_USER': 'postiz'})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.folder.cleanup)

    def docker(self, docker, latest='2.4.0'):
        stack = [patch.object(engine, 'command', docker.command), patch.object(engine.subprocess, 'run', docker.run),
                 patch.object(engine.pmlib, 'psql', docker.psql),
                 patch.object(engine.component_updates, 'latest_evolution_release', return_value=latest)]
        for item in stack:
            item.start()
            self.addCleanup(item.stop)
        return docker

    def saved_backup(self, migrations, engine_name='tested', version='2.3.7', stamp='20261201-100000-000000'):
        folder = self.root / 'backups/evolution-engine'
        folder.mkdir(parents=True, exist_ok=True)
        base = folder / ('evolution-%s-%s-%s' % (stamp, engine_name, version))
        base.with_suffix('.dump').write_bytes(b'PGDMP')
        base.with_suffix('.json').write_text(json.dumps({'engine': engine_name, 'version': version, 'created': 1796100000,
                                                         'migrations': list(migrations)}))
        return base.with_suffix('.dump')

    def test_account_is_required_from_evolution_2_4(self):
        self.assertFalse(engine.requires_account('2.3.8'))
        self.assertTrue(engine.requires_account('2.4.0'))
        self.assertTrue(engine.requires_account('2.10.1'))
        self.assertFalse(engine.requires_account('2.4.0-rc1'))
        self.assertFalse(engine.requires_account(None))

    def test_choice_comes_from_the_env_image(self):
        self.assertEqual(engine.chosen({}), ('tested', '2.3.7'))
        self.assertEqual(engine.chosen({engine.ENV_KEY: engine.TESTED_IMAGE}), ('tested', '2.3.7'))
        self.assertEqual(engine.chosen({engine.ENV_KEY: LATEST}), ('latest', '2.4.0'))
        self.assertEqual(engine.chosen({engine.ENV_KEY: 'evoapicloud/evolution-api:latest'}), ('custom', None))

    def test_license_answer_is_recognised_only_with_its_code(self):
        self.assertTrue(desktop_status.activation_required(503, LICENSE))
        self.assertTrue(desktop_status.activation_required(503, json.dumps(LICENSE)))
        self.assertFalse(desktop_status.activation_required(200, LICENSE))
        self.assertFalse(desktop_status.activation_required(503, {'error': 'starting'}))
        with patch.object(desktop_status.pmlib, 'http', return_value=(503, LICENSE)):
            self.assertEqual(desktop_status.whatsapp({'AUTHENTICATION_API_KEY': 'synthetic'}),
                             {'connected': False, 'state': 'activation_required'})

    def test_status_offers_latest_only_when_newer_and_names_the_account(self):
        for latest, available, account in (('2.3.8', True, False), ('2.3.7', False, False), ('2.4.0', True, True)):
            with patch.object(engine.component_updates, 'latest_evolution_release', return_value=latest):
                result = engine.status()
            self.assertEqual((result['latest_available'], result['latest_requires_account']), (available, account), latest)
            self.assertEqual((result['engine'], result['version'], result['requires_account']), ('tested', '2.3.7', False))
        with patch.object(engine.component_updates, 'latest_evolution_release', return_value=None):
            result = engine.status()
        self.assertEqual((result['latest_checked'], result['latest_available']), (False, False))

    def test_change_needs_a_known_engine_and_confirmation(self):
        for payload in ({'engine': 'latest'}, {'engine': 'nightly', 'confirmed': True}, {'engine': 'latest', 'confirmed': 'yes'}):
            with self.assertRaises(ValueError):
                engine.apply(payload)

    def test_switch_to_latest_pins_digest_backs_up_then_starts(self):
        docker = self.docker(Docker())
        result = engine.apply({'engine': 'latest', 'confirmed': True})
        order = [call for call in docker.calls if call.startswith(('docker pull', 'docker compose', 'pg_dump'))]
        self.assertEqual(order, ['docker pull evoapicloud/evolution-api:v2.4.0', 'docker compose stop evolution-api',
                                 'pg_dump', 'docker compose up -d evolution-api'])
        self.assertIn('PM_EVOLUTION_IMAGE=' + LATEST + '\n', self.env.read_text())
        self.assertIn('AUTHENTICATION_API_KEY=synthetic', self.env.read_text())
        dump, meta = engine.backups()[0]
        self.assertEqual((meta['engine'], meta['version'], meta['migrations']), ('tested', '2.3.7', ['20240101_init']))
        if sys.platform != 'win32':
            self.assertEqual(dump.stat().st_mode & 0o777, 0o600)
        self.assertEqual((result['engine'], result['version'], result['requires_account']), ('latest', '2.4.0', True))
        self.assertTrue(self.progress[-1][1]['done'])
        self.assertIsNone(self.progress[-1][1].get('error'))

    def test_failed_download_changes_nothing(self):
        docker = self.docker(Docker(pull=1))
        with self.assertRaises(pmlib.PMError):
            engine.apply({'engine': 'latest', 'confirmed': True})
        self.assertFalse(any(call.startswith('docker compose') for call in docker.calls))
        self.assertNotIn('PM_EVOLUTION_IMAGE', self.env.read_text())

    def test_failed_backup_restarts_the_running_engine_and_keeps_env(self):
        docker = self.docker(Docker(dump=1))
        with self.assertRaises(pmlib.PMError):
            engine.apply({'engine': 'latest', 'confirmed': True})
        self.assertEqual(docker.calls[-1], 'docker compose up -d evolution-api')
        self.assertNotIn('PM_EVOLUTION_IMAGE', self.env.read_text())
        self.assertEqual(engine.backups(), [])
        self.assertEqual(list((self.root / 'backups/evolution-engine').glob('*.dump')), [])
        self.assertTrue(self.progress[-1][1]['error'])

    def test_already_on_the_latest_release_is_a_no_op(self):
        self.env.write_text(self.env.read_text() + 'PM_EVOLUTION_IMAGE=' + LATEST + '\n')
        docker = self.docker(Docker())
        self.assertEqual(engine.apply({'engine': 'latest', 'confirmed': True})['engine'], 'latest')
        self.assertEqual(docker.calls, [])

    def test_update_between_newer_releases_keeps_the_tested_backup(self):
        self.env.write_text(self.env.read_text() + 'PM_EVOLUTION_IMAGE=evoapicloud/evolution-api:v2.3.8@' + DIGEST + '\n')
        self.saved_backup(['20240101_init'])
        docker = self.docker(Docker())
        engine.apply({'engine': 'latest', 'confirmed': True})
        self.assertNotIn('pg_dump', docker.calls)
        self.assertEqual(engine.tested_backup()[1]['created'], 1796100000)
        self.assertIn('PM_EVOLUTION_IMAGE=' + LATEST, self.env.read_text())

    def test_return_without_schema_changes_skips_the_restore(self):
        self.env.write_text(self.env.read_text() + 'PM_EVOLUTION_IMAGE=' + LATEST + '\n')
        self.saved_backup(['20240101_init'])
        docker = self.docker(Docker(migrations=['20240101_init']))
        result = engine.apply({'engine': 'tested', 'confirmed': True})
        self.assertNotIn('pg_restore', docker.calls)
        self.assertNotIn('PM_EVOLUTION_IMAGE', self.env.read_text())
        self.assertEqual(docker.calls[-1], 'docker compose up -d evolution-api')
        self.assertEqual(result['engine'], 'tested')

    def test_return_restores_the_backup_when_the_newer_engine_migrated(self):
        self.env.write_text(self.env.read_text() + 'PM_EVOLUTION_IMAGE=' + LATEST + '\n')
        saved = self.saved_backup(['20240101_init'])
        docker = self.docker(Docker(migrations=['20240101_init', '20261101_license']))
        engine.apply({'engine': 'tested', 'confirmed': True})
        self.assertEqual([call for call in docker.calls if call in ('pg_dump', 'pg_restore')], ['pg_dump', 'pg_restore'])
        self.assertRegex(docker.sql[-2], r'^ALTER SCHEMA evolution RENAME TO evolution_replaced_\d+; CREATE SCHEMA evolution;$')
        self.assertRegex(docker.sql[-1], r'^DROP SCHEMA evolution_replaced_\d+ CASCADE;$')
        self.assertIn('docker exec pm-redis redis-cli -n 1 FLUSHDB', docker.calls)
        self.assertNotIn('PM_EVOLUTION_IMAGE', self.env.read_text())
        self.assertTrue(saved.is_file())
        self.assertEqual([meta['engine'] for _, meta in engine.backups()], ['latest', 'tested'])

    def test_failed_restore_puts_the_replaced_data_back(self):
        self.env.write_text(self.env.read_text() + 'PM_EVOLUTION_IMAGE=' + LATEST + '\n')
        self.saved_backup(['20240101_init'])
        docker = self.docker(Docker(migrations=['20240101_init', '20261101_license'], restore=1))
        with self.assertRaises(pmlib.PMError):
            engine.apply({'engine': 'tested', 'confirmed': True})
        self.assertRegex(docker.sql[-1], r'^DROP SCHEMA evolution CASCADE; ALTER SCHEMA evolution_replaced_\d+ RENAME TO evolution;$')
        self.assertNotIn('docker exec pm-redis redis-cli -n 1 FLUSHDB', docker.calls)
        self.assertIn('PM_EVOLUTION_IMAGE=' + LATEST, self.env.read_text())
        self.assertEqual(docker.calls[-1], 'docker compose up -d evolution-api')

    def test_return_refuses_without_a_backup_once_the_schema_changed(self):
        self.env.write_text(self.env.read_text() + 'PM_EVOLUTION_IMAGE=' + LATEST + '\n')
        docker = self.docker(Docker(migrations=['20240101_init', '20261101_license']))
        with self.assertRaisesRegex(pmlib.PMError, 'no backup'):
            engine.apply({'engine': 'tested', 'confirmed': True})
        self.assertNotIn('pg_restore', docker.calls)
        self.assertIn('PM_EVOLUTION_IMAGE=' + LATEST, self.env.read_text())
        self.assertEqual(docker.calls[-1], 'docker compose up -d evolution-api')

    def test_backups_keep_the_two_newest_of_each_engine(self):
        self.saved_backup(['a'], stamp='20261101-100000-000000')
        self.saved_backup(['a'], stamp='20261102-100000-000000')
        self.saved_backup(['a'], engine_name='latest', version='2.4.0', stamp='20261103-100000-000000')
        self.docker(Docker())
        engine.backup({}, 'tested', '2.3.7')
        kinds = [(meta['engine'], dump.name[10:18]) for dump, meta in engine.backups()]
        self.assertEqual(len([kind for kind in kinds if kind[0] == 'tested']), 2)
        self.assertNotIn(('tested', '20261101'), kinds)
        self.assertIn(('latest', '20261103'), kinds)

    def test_maintenance_and_active_delivery_block_the_change(self):
        (self.root / 'run/whatsapp-pending.json').write_text(json.dumps([{'status': 'sending'}]))
        docker = self.docker(Docker())
        with self.assertRaisesRegex(ValueError, 'WhatsApp delivery'):
            engine.apply({'engine': 'latest', 'confirmed': True})
        self.assertEqual(docker.calls, [])

    def test_bridge_exposes_status_and_change(self):
        with patch.object(engine, 'status', return_value={'engine': 'tested'}) as status, \
             patch.object(engine, 'apply', return_value={'engine': 'latest'}) as change:
            self.assertEqual(desktop_bridge.dispatch('evolution_engine', {}), {'engine': 'tested'})
            self.assertEqual(desktop_bridge.dispatch('evolution_engine_apply', {'engine': 'latest', 'confirmed': True}),
                             {'engine': 'latest'})
        status.assert_called_once_with()
        change.assert_called_once_with({'engine': 'latest', 'confirmed': True})


if __name__ == '__main__':
    unittest.main()
