#!/usr/bin/env python3
# Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
# SPDX-License-Identifier: GPL-3.0-or-later
# See COPYRIGHT and LICENSE for copying terms and the no-warranty notice.
"""Download the service versions this PostForge release supports.

PostForge runs its services from the images that docker-compose.yml declares: pinned digests and
tested tags, including the WhatsApp engine choice in .env. Pulling them before the first start
gets the newest build of every supported version, makes that start quick, and shows any Docker or
network problem early. It never starts, stops or reconfigures a service.

    python3 scripts/prepare_services.py           download every supported image
    python3 scripts/prepare_services.py --check   only list them and whether each is downloaded
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / 'lib'))
import file_lock
import pmlib

ROOT = Path(__file__).resolve().parent.parent
PULL_TIMEOUT = 1800


def command(args, timeout):
    try:
        return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return subprocess.CompletedProcess(args, 1, '', '')


def images():
    """Every image the services use, as Docker Compose resolves them for this installation."""
    if (ROOT / '.env').is_file():
        done = command(['docker', 'compose', 'config', '--images'], 60)
    else:
        # First use: nothing is configured yet, and two services read .env. Resolve the same
        # declarations with the example settings in a temporary project folder.
        with tempfile.TemporaryDirectory(prefix='postforge-prepare-') as folder:
            shutil.copyfile(ROOT / '.env.example', Path(folder) / '.env')
            done = command(['docker', 'compose', '-f', str(ROOT / 'docker-compose.yml'),
                            '--project-directory', folder, 'config', '--images'], 60)
    found = sorted({line.strip() for line in done.stdout.splitlines() if line.strip()})
    if done.returncode or not found:
        raise pmlib.PMError('Docker could not read the PostForge services. Start Docker and try again. / '
                            'Docker no pudo leer los servicios de PostForge. Inicia Docker y vuelve a intentar.')
    return found


def label(image):
    """postgres:15-alpine, postiz-app, evolution-api:v2.3.8 — without registry or digest."""
    return image.split('@')[0].rsplit('/', 1)[-1]


def downloaded(image):
    return command(['docker', 'image', 'inspect', image, '--format', '{{.Id}}'], 30).returncode == 0


def check():
    found = [{'image': image, 'name': label(image), 'downloaded': downloaded(image)} for image in images()]
    return {'images': found, 'ready': all(item['downloaded'] for item in found)}


def prepare(progress=lambda stage, percent: None):
    lock = ROOT / 'run' / 'prepare-services.lock'
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        with file_lock.exclusive(str(lock), blocking=False):
            listed = images()
            failed = []
            for index, image in enumerate(listed):
                name = label(image)
                progress('Downloading %d of %d: %s / Descargando %d de %d: %s' % (index + 1, len(listed), name, index + 1, len(listed), name),
                         5 + 90 * index // len(listed))
                if command(['docker', 'pull', image], PULL_TIMEOUT).returncode:
                    failed.append(name)
    except (BlockingIOError, PermissionError):
        raise pmlib.PMError('The supported versions are already downloading. / Las versiones compatibles ya se están descargando.') from None
    if failed:
        raise pmlib.PMError('Could not download %s. Check the internet connection and Docker, then try again. / '
                            'No se pudo descargar %s. Revisa la conexión a internet y Docker, y vuelve a intentar.'
                            % (', '.join(failed), ', '.join(failed)))
    return check()


def run_from_app(progress):
    """The desktop bridge's entry: progress goes to the shared service-progress file."""
    try:
        result = prepare(lambda stage, percent: progress('prepare', stage, percent))
    except Exception as error:
        message = str(error) if isinstance(error, pmlib.PMError) else 'Downloading the supported versions failed. / Falló la descarga de las versiones compatibles.'
        progress('prepare', message, 0, done=True, error=message)
        raise
    progress('prepare', 'Complete / Completado', 100, done=True)
    return result


def main():
    if sys.argv[1:] == ['--check']:
        result = check()
        for item in result['images']:
            print(('✓ ' if item['downloaded'] else '○ ') + item['image'])
        return 0 if result['ready'] else 1
    if sys.argv[1:]:
        print(__doc__.strip())
        return 2
    try:
        result = prepare(lambda stage, percent: print(stage.split(' / ')[0], flush=True))
    except pmlib.PMError as error:
        print('✖ ' + str(error).split(' / ')[0], file=sys.stderr)
        return 1
    print('✔ %d supported images are ready.' % len(result['images']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
