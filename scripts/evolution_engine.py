#!/usr/bin/env python3
# Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
# SPDX-License-Identifier: GPL-3.0-or-later
# See COPYRIGHT and LICENSE for copying terms and the no-warranty notice.
"""WhatsApp engine choice.

The default is the Evolution API build tested with PostForge, with PostForge's patches. The
alternative is Evolution's latest stable release: untested, and from 2.4 on it needs a free
Evolution account, which the person activates in Evolution Manager (PostForge never handles it).
Leaving the tested build backs up the WhatsApp data first. Coming back restores that backup only
when the newer version changed the database, renaming the replaced data until the restore succeeds.
"""
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / 'lib'))
import component_updates
import operation_guard
import pmlib
from desktop_status import activation_required
from telegram_settings import atomic_write, read_values

ROOT = Path(__file__).resolve().parent.parent
ENV_KEY = 'PM_EVOLUTION_IMAGE'
REPOSITORY = 'evoapicloud/evolution-api'
TESTED_IMAGE = component_updates.EVOLUTION_PIN
TESTED_VERSION = component_updates.EVOLUTION_VERSION
ACCOUNT_FROM = (2, 4, 0)
IMAGE = re.compile(r'evoapicloud/evolution-api:v(\d+\.\d+\.\d+)@sha256:[0-9a-f]{64}')
BACKUPS = ROOT / 'backups' / 'evolution-engine'
KEEP_BACKUPS = 2
SERVICE = 'evolution-api'


def requires_account(version):
    parsed = component_updates.stable_version(version or '')
    return bool(parsed and parsed >= ACCOUNT_FROM)


def chosen(env):
    """('tested' | 'latest' | 'custom', version or None) for the configured image."""
    image = (env.get(ENV_KEY) or '').strip()
    if not image or image == TESTED_IMAGE:
        return 'tested', TESTED_VERSION
    match = IMAGE.fullmatch(image)
    return ('latest', match.group(1)) if match else ('custom', None)


def backups():
    """Newest first: (dump, metadata) saved before the engine was switched."""
    found = []
    for meta in sorted(BACKUPS.glob('evolution-*.json'), reverse=True):
        dump = meta.with_suffix('.dump')
        try:
            data = json.loads(meta.read_text())
        except (OSError, ValueError):
            continue
        if dump.is_file() and isinstance(data, dict):
            found.append((dump, data))
    return found


def tested_backup():
    return next(((dump, data) for dump, data in backups() if data.get('engine') == 'tested'), None)


def status():
    env = read_values(ROOT / '.env')
    engine, version = chosen(env)
    latest = component_updates.latest_evolution_release()
    newer = bool(latest) and component_updates.stable_version(latest) > component_updates.stable_version(TESTED_VERSION)
    saved = tested_backup()
    return {'engine': engine, 'version': version, 'tested_version': TESTED_VERSION,
            'requires_account': requires_account(version),
            'latest': latest, 'latest_checked': latest is not None, 'latest_available': newer,
            'latest_requires_account': requires_account(latest),
            'backup_created': saved[1].get('created') if saved else None}


def progress(stage, percent, done=False, error=None):
    import service_control
    service_control.progress('engine', stage, percent, done=done, error=error)


def command(args, timeout):
    import service_control
    return service_control.command(args, timeout)


def compose(*args):
    done = command(['docker', 'compose', *args], 600)
    if done.returncode:
        raise pmlib.PMError('Docker could not update the WhatsApp engine. Check Docker and try again. / '
                            'Docker no pudo actualizar el motor de WhatsApp. Revisa Docker y vuelve a intentar.')


def pull(version):
    """Download Evolution's release and pin it by digest, so the choice cannot drift."""
    tag = REPOSITORY + ':v' + version
    if command(['docker', 'pull', tag], 1200).returncode:
        raise pmlib.PMError('Evolution %s could not be downloaded. Check the internet connection and try again. / '
                            'No se pudo descargar Evolution %s. Revisa la conexión a internet y vuelve a intentar.' % (version, version))
    inspected = command(['docker', 'image', 'inspect', tag, '--format', '{{json .RepoDigests}}'], 30)
    try:
        digests = [item for item in json.loads(inspected.stdout) if item.startswith(REPOSITORY + '@sha256:')]
    except (TypeError, ValueError):
        digests = []
    image = tag + '@' + digests[0].rsplit('@', 1)[1] if digests else ''
    if not IMAGE.fullmatch(image):
        raise pmlib.PMError('Evolution %s could not be verified. Nothing was changed. / '
                            'No se pudo verificar Evolution %s. No se cambió nada.' % (version, version))
    return image


def migrations(env):
    rows = pmlib.psql('SELECT migration_name FROM evolution._prisma_migrations WHERE finished_at IS NOT NULL', env)
    return {row[0] for row in rows if row and row[0]}


def backup(env, engine, version):
    applied = sorted(migrations(env))  # Evolution is stopped, so this matches the dump
    BACKUPS.mkdir(mode=0o700, parents=True, exist_ok=True)
    base = BACKUPS / ('evolution-%s-%s-%s' % (datetime.now().strftime('%Y%m%d-%H%M%S-%f'), engine, version or 'custom'))
    dump = base.with_suffix('.dump')
    failure = pmlib.PMError('The WhatsApp data could not be backed up, so the engine was not changed. / '
                            'No se pudieron respaldar los datos de WhatsApp, así que el motor no cambió.')
    try:
        handle = os.fdopen(os.open(dump, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o600), 'wb')
    except OSError:
        raise failure from None
    with handle:
        try:
            failed = subprocess.run(['docker', 'exec', 'pm-postgres', 'pg_dump', '-U', env.get('POSTGRES_USER', 'postiz'),
                                     '-d', env.get('POSTGRES_DB', 'postiz'), '-Fc', '-n', 'evolution'],
                                    stdout=handle, stderr=subprocess.DEVNULL, timeout=900).returncode
        except (OSError, subprocess.SubprocessError):
            failed = True
    if failed or dump.stat().st_size == 0:
        dump.unlink(missing_ok=True)
        raise failure
    atomic_write(base.with_suffix('.json'), json.dumps({'engine': engine, 'version': version, 'created': int(time.time()),
                                                        'migrations': applied}))
    for old, data in [item for item in backups() if item[1].get('engine') == engine][KEEP_BACKUPS:]:
        old.unlink(missing_ok=True)
        old.with_suffix('.json').unlink(missing_ok=True)
    return dump


def restore(env, dump):
    """Replace the evolution schema with a backup; the replaced data is kept until the restore succeeds."""
    held = 'evolution_replaced_%d' % int(time.time())
    pmlib.psql('ALTER SCHEMA evolution RENAME TO %s; CREATE SCHEMA evolution;' % held, env)
    try:
        with open(dump, 'rb') as handle:
            failed = subprocess.run(['docker', 'exec', '-i', 'pm-postgres', 'pg_restore', '-U', env.get('POSTGRES_USER', 'postiz'),
                                     '-d', env.get('POSTGRES_DB', 'postiz'), '-n', 'evolution', '--no-owner', '--single-transaction'],
                                    stdin=handle, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1800).returncode
    except (OSError, subprocess.SubprocessError):
        failed = True
    if failed:
        pmlib.psql('DROP SCHEMA evolution CASCADE; ALTER SCHEMA %s RENAME TO evolution;' % held, env)
        raise pmlib.PMError('The WhatsApp data of the tested engine could not be restored. Nothing was changed. / '
                            'No se pudieron restaurar los datos de WhatsApp del motor probado. No se cambió nada.')
    pmlib.psql('DROP SCHEMA %s CASCADE;' % held, env)
    # Evolution caches sessions and instances in Redis database 1 (CACHE_REDIS_URI).
    command(['docker', 'exec', 'pm-redis', 'redis-cli', '-n', '1', 'FLUSHDB'], 30)


def write_image(path, image):
    content = re.sub(r'(?m)^\s*' + ENV_KEY + r'\s*=.*\n?', '', path.read_text())
    if image:
        content = content.rstrip() + '\n' + ENV_KEY + '=' + image + '\n'
    atomic_write(path, content)


def wait_ready(timeout=300):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            code, body = pmlib.http('GET', 'http://localhost:8080/', timeout=5)
            if code == 200 or activation_required(code, body):
                return
        except pmlib.PMError:
            pass
        time.sleep(3)
    raise pmlib.PMError('Evolution did not start in time. Open Publishing services and check again. / '
                        'Evolution no inició a tiempo. Abre Servicios de publicación y vuelve a comprobar.')


def apply(payload):
    engine = payload.get('engine')
    if engine not in ('tested', 'latest') or payload.get('confirmed') is not True:
        raise ValueError('Review and confirm the WhatsApp engine change. / Revisa y confirma el cambio de motor de WhatsApp.')
    path = ROOT / '.env'
    with operation_guard.maintenance(ROOT):
        operation_guard.assert_idle(ROOT)
        if not path.is_file() or path.is_symlink():
            raise ValueError('Configure or restore this installation first. / Primero configura o restaura esta instalación.')
        env = pmlib.load_env()
        current, version = chosen(read_values(path))
        stopped = False
        try:
            if engine == 'latest':
                target = component_updates.latest_evolution_release()
                if not target or component_updates.stable_version(target) <= component_updates.stable_version(TESTED_VERSION):
                    raise pmlib.PMError('No stable Evolution release newer than the tested one is available. / '
                                        'No hay una versión estable de Evolution más reciente que la probada.')
                if current == 'latest' and version == target:
                    return status()
                progress('Downloading Evolution %s / Descargando Evolution %s' % (target, target), 10)
                image = pull(target)
                progress('Pausing WhatsApp / Pausando WhatsApp', 40)
                compose('stop', SERVICE); stopped = True
                if current != 'latest':
                    progress('Backing up WhatsApp data / Respaldando los datos de WhatsApp', 55)
                    backup(env, current, version)
                write_image(path, image)
            else:
                if current == 'tested':
                    return status()
                saved = tested_backup()
                progress('Pausing WhatsApp / Pausando WhatsApp', 20)
                compose('stop', SERVICE); stopped = True
                if migrations(env) - set(saved[1].get('migrations', []) if saved else []):
                    if not saved:
                        raise pmlib.PMError('The newer Evolution changed the WhatsApp data and no backup of the tested engine '
                                            'exists, so it cannot return safely. / El Evolution más reciente cambió los datos de '
                                            'WhatsApp y no hay un respaldo del motor probado, así que no puede volver de forma segura.')
                    progress('Restoring WhatsApp data / Restaurando los datos de WhatsApp', 45)
                    backup(env, current, version)  # the newer engine's data, should anything need it later
                    restore(env, saved[0])
                write_image(path, None)
            progress('Starting the WhatsApp engine / Iniciando el motor de WhatsApp', 75)
            compose('up', '-d', SERVICE); stopped = False
            wait_ready()
        except Exception as error:
            if stopped:  # .env still names the engine that was running: bring it back
                command(['docker', 'compose', 'up', '-d', SERVICE], 600)
            message = str(error) if isinstance(error, (ValueError, pmlib.PMError)) else \
                'The WhatsApp engine change needs review. / Revisa el cambio de motor de WhatsApp.'
            progress(message, 0, done=True, error=message)
            raise
        progress('Complete / Completado', 100, done=True)
    return status()
