# Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
# SPDX-License-Identifier: GPL-3.0-or-later
"""First use: download the service versions this release supports, before anything is configured."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / 'lib'))
import desktop_bridge
import file_lock
import pmlib
import prepare_services as prepare

IMAGES = 'postgres:15-alpine\nredis:7-alpine\nevoapicloud/evolution-api@sha256:' + 'a' * 64 + '\n'


class Docker:
    def __init__(self, missing=(), failing=(), listing=IMAGES, listed=0):
        self.calls, self.missing, self.failing, self.listing, self.listed = [], set(missing), set(failing), listing, listed

    def command(self, args, timeout):
        self.calls.append(args)
        if 'config' in args:
            return subprocess.CompletedProcess(args, self.listed, self.listing, '')
        if args[:2] == ['docker', 'pull']:
            if args[2] in self.failing:
                return subprocess.CompletedProcess(args, 1, '', 'network unreachable')
            self.missing.discard(args[2])
            return subprocess.CompletedProcess(args, 0, '', '')
        if args[:3] == ['docker', 'image', 'inspect']:
            return subprocess.CompletedProcess(args, 1 if args[3] in self.missing else 0, '', '')
        raise AssertionError(args)


class PrepareServices(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        (self.root / 'docker-compose.yml').write_text('services: {}\n')
        (self.root / '.env.example').write_text('POSTGRES_USER=postiz\n')
        patcher = patch.object(prepare, 'ROOT', self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def use(self, docker):
        patcher = patch.object(prepare, 'command', docker.command)
        patcher.start()
        self.addCleanup(patcher.stop)
        return docker

    def test_first_use_resolves_images_with_the_example_settings(self):
        seen = {}
        docker = Docker()
        def command(args, timeout):
            folder = Path(args[args.index('--project-directory') + 1])
            seen.update(folder=folder, env=(folder / '.env').read_text())
            return docker.command(args, timeout)
        with patch.object(prepare, 'command', command):
            self.assertEqual(prepare.images(), sorted(IMAGES.split()))
        args = docker.calls[0]
        self.assertEqual(args[:4], ['docker', 'compose', '-f', str(self.root / 'docker-compose.yml')])
        self.assertEqual(seen['env'], 'POSTGRES_USER=postiz\n')
        self.assertFalse(seen['folder'].exists())
        self.assertFalse((self.root / '.env').exists())

    def test_a_configured_installation_uses_its_own_settings(self):
        (self.root / '.env').write_text('PM_EVOLUTION_IMAGE=custom\n')
        docker = self.use(Docker())
        prepare.images()
        self.assertEqual(docker.calls[0], ['docker', 'compose', 'config', '--images'])

    def test_unreadable_services_point_to_docker(self):
        self.use(Docker(listed=1, listing=''))
        with self.assertRaisesRegex(pmlib.PMError, 'Start Docker'):
            prepare.images()

    def test_names_drop_registry_and_digest(self):
        self.assertEqual(prepare.label('evoapicloud/evolution-api@sha256:' + 'a' * 64), 'evolution-api')
        self.assertEqual(prepare.label('evoapicloud/evolution-api:v2.3.8@sha256:' + 'a' * 64), 'evolution-api:v2.3.8')
        self.assertEqual(prepare.label('ghcr.io/gitroomhq/postiz-app:v2.1'), 'postiz-app:v2.1')
        self.assertEqual(prepare.label('postgres:15-alpine'), 'postgres:15-alpine')

    def test_every_supported_image_is_pulled_with_progress(self):
        docker = self.use(Docker(missing={'redis:7-alpine'}))
        self.assertFalse(prepare.check()['ready'])
        stages = []
        result = prepare.prepare(lambda stage, percent: stages.append((stage, percent)))
        pulled = [args[2] for args in docker.calls if args[:2] == ['docker', 'pull']]
        self.assertEqual(pulled, sorted(IMAGES.split()))
        self.assertEqual([stage.split(' / ')[0] for stage, _ in stages],
                         ['Downloading 1 of 3: evolution-api', 'Downloading 2 of 3: postgres:15-alpine', 'Downloading 3 of 3: redis:7-alpine'])
        self.assertEqual([percent for _, percent in stages], [5, 35, 65])
        self.assertTrue(result['ready'])
        self.assertEqual([item['name'] for item in result['images']], ['evolution-api', 'postgres:15-alpine', 'redis:7-alpine'])

    def test_a_failed_download_names_it_after_trying_the_rest(self):
        docker = self.use(Docker(failing={'postgres:15-alpine'}))
        with self.assertRaisesRegex(pmlib.PMError, r'Could not download postgres:15-alpine\.'):
            prepare.prepare()
        self.assertEqual(len([args for args in docker.calls if args[:2] == ['docker', 'pull']]), 3)

    def test_only_one_download_runs_at_a_time(self):
        docker = self.use(Docker())
        with file_lock.exclusive(str(self.root / 'run' / 'prepare-services.lock'), blocking=False):
            with self.assertRaisesRegex(pmlib.PMError, 'already downloading'):
                prepare.prepare()
        self.assertEqual(docker.calls, [])

    def test_the_app_sees_progress_completion_and_failure(self):
        self.use(Docker())
        steps = []
        progress = lambda action, stage, percent, done=False, error=None: steps.append((action, percent, done, error))
        prepare.run_from_app(progress)
        self.assertEqual(steps[-1], ('prepare', 100, True, None))
        steps.clear()
        self.use(Docker(failing={'redis:7-alpine'}))
        with self.assertRaises(pmlib.PMError):
            prepare.run_from_app(progress)
        self.assertEqual(steps[-1][:3], ('prepare', 0, True))
        self.assertIn('redis:7-alpine', steps[-1][3])

    def test_bridge_runs_it_with_service_progress(self):
        with patch.object(prepare, 'run_from_app', return_value={'ready': True}) as run:
            self.assertEqual(desktop_bridge.dispatch('services_prepare', {}), {'ready': True})
        import service_control
        run.assert_called_once_with(service_control.progress)


if __name__ == '__main__':
    unittest.main()
