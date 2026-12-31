# Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
# SPDX-License-Identifier: GPL-3.0-or-later
# See COPYRIGHT and LICENSE for copying terms and the no-warranty notice.
"""Move the linked WhatsApp session to another computer, so nobody has to scan a QR again.

Evolution keeps the session in two places: its own Postgres schema (credentials, contacts, receipts)
and one Redis hash with the Signal keys. Both change with every message, so they are copied with
Evolution stopped. WhatsApp accepts one computer per linked device: once the copy exists, the session is
parked here. Evolution only loads instances carrying its own client name, so parking changes that name;
nothing is deleted, the phone stays linked, and `unpark` undoes it.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import time

import pmlib
import postiz_transfer as transfer
from pmlib import PMError

CONTAINER = "pm-evolution-api"
SCHEMA, PREVIOUS = "evolution", "evolution_before_move"
CLIENT, PARKED = "evolution", "evolution-moved"  # CLIENT: DATABASE_CONNECTION_CLIENT_NAME in docker-compose.yml
MEMBERS = ("session.json", "evolution.dump", "signal-keys.dump")


def _name(env):
    return "'" + env.get("WA_INSTANCE", "status-engine").replace("'", "''") + "'"


def _schema_exists(env, name=SCHEMA):
    return bool(transfer.sql(env, "SELECT 1 FROM pg_namespace WHERE nspname='%s'" % name))


def _key(instance):
    if not re.fullmatch(r"[A-Za-z0-9-]{8,64}", instance or ""):
        raise PMError("The WhatsApp session has an unexpected identifier. / La sesión de WhatsApp tiene un identificador inesperado.")
    return "evolution:instance:" + instance


def _redis(*args, stdin=None):
    done = subprocess.run(["docker", "exec", "-i", "pm-redis", "redis-cli", "-n", "1", *args], input=stdin or b"",
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    # redis-cli reports a refused command on stdout with status 0.
    if done.returncode or done.stdout.startswith((b"ERR", b"(error)", b"WRONG", b"BUSY", b"NOAUTH")):
        raise PMError("The WhatsApp keys could not be read or written. / No se pudieron leer o escribir las claves de WhatsApp.")
    return done.stdout


def _hash_length(key):
    try:
        return int(_redis("HLEN", key))
    except ValueError:
        raise PMError("The WhatsApp keys could not be checked. / No se pudieron revisar las claves de WhatsApp.") from None


def _docker(action):
    done = subprocess.run(["docker", action, CONTAINER], capture_output=True, text=True, timeout=120)
    if done.returncode:
        raise PMError("Evolution did not %s. Check Docker and try again. / Evolution no respondió. Revisa Docker e intenta otra vez." % action)


def _facts(env):
    """What must be identical on the other computer."""
    rows = transfer.sql(env, 'SELECT i.id, md5(s.creds), (SELECT count(*) FROM evolution."Contact" c WHERE c."instanceId"=i.id) '
                             'FROM evolution."Instance" i JOIN evolution."Session" s ON s."sessionId"=i.id WHERE i.name=' + _name(env))
    if not rows or not rows[0][1]:
        raise PMError("WhatsApp is not linked on this computer, so there is no session to move. / "
                      "WhatsApp no está vinculado en este computador; no hay sesión que trasladar.")
    return {"instance": rows[0][0], "credentials": rows[0][1], "contacts": int(rows[0][2])}


def parked(env):
    """When this computer's session was moved away, as a Unix time; None while it is in use here."""
    rows = pmlib.psql("SELECT extract(epoch FROM \"updatedAt\" AT TIME ZONE 'utc')::bigint FROM evolution.\"Instance\" "
                      "WHERE name=%s AND \"clientName\"='%s'" % (_name(env), PARKED), env)
    return int(rows[0][0] or 0) if rows and rows[0] else None


def _rename_client(env, before, after):
    rows = transfer.sql(env, "WITH changed AS (UPDATE evolution.\"Instance\" SET \"clientName\"='%s', \"updatedAt\"=(now() AT TIME ZONE 'utc') "
                             "WHERE name=%s AND \"clientName\"='%s' RETURNING 1) SELECT count(*) FROM changed" % (after, _name(env), before))
    return int(rows[0][0]) == 1


def check(env):
    """Before a long backup starts: is there a linked session here that can be moved?"""
    if not transfer.running("pm-postgres") or not transfer.running("pm-redis") or not transfer.running(CONTAINER):
        raise PMError("Start the services first; moving WhatsApp needs them running. / "
                      "Inicia primero los servicios; el traslado de WhatsApp los necesita en ejecución.")
    if parked(env) is not None:
        raise PMError("This computer's WhatsApp was already moved to another one. / El WhatsApp de este computador ya se trasladó a otro.")
    facts = _facts(env)
    if not _hash_length(_key(facts["instance"])):
        raise PMError("The WhatsApp keys are missing. Link the phone again before moving. / Faltan las claves de WhatsApp. Vuelve a vincular el teléfono antes del traslado.")


def snapshot(env, target):
    """Copy the session into `target`. Evolution must be stopped, or the two halves may disagree."""
    if transfer.running(CONTAINER):
        raise PMError("Evolution must be stopped while its session is copied.")
    facts = _facts(env)
    key = _key(facts["instance"])
    facts["keys"] = _hash_length(key)
    if not facts["keys"]:
        raise PMError("The WhatsApp keys are missing. Link the phone again before moving. / Faltan las claves de WhatsApp. Vuelve a vincular el teléfono antes del traslado.")
    with tempfile.TemporaryDirectory(dir=str(Path(target).parent)) as temporary:
        work = Path(temporary)
        (work / "evolution.dump").write_bytes(transfer.pg(env, ["pg_dump", "--schema=" + SCHEMA, "--no-owner", "--no-privileges", "-Fc"]))
        # DUMP is binary and carries its own checksum, which RESTORE verifies. --raw ends it with one newline.
        (work / "signal-keys.dump").write_bytes(_redis("--raw", "DUMP", key)[:-1])
        (work / "session.json").write_text(json.dumps(facts))
        with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as output, tarfile.open(fileobj=output, mode="w") as archive:
            for name in MEMBERS:
                archive.add(work / name, arcname=name)
    return facts


class Moving:
    """Stops Evolution while the backup is sealed. `done` parks the session; without it Evolution resumes as before."""

    def __init__(self, env):
        self.env = env

    def __enter__(self):
        _docker("stop")
        return self

    def done(self):
        if not _rename_client(self.env, CLIENT, PARKED):
            raise PMError("WhatsApp could not be released on this computer, so the move was cancelled. / "
                          "No se pudo liberar WhatsApp en este computador; se canceló el traslado.")

    def __exit__(self, *failure):
        try:
            _docker("start")
        except (PMError, subprocess.SubprocessError):
            if failure[0] is None:
                return  # the backup is complete and the session is parked; Start services brings Evolution back
            raise


def unpark(env):
    """Use the session on this computer again, for a move that was never completed."""
    if not _rename_client(env, PARKED, CLIENT):
        raise PMError("WhatsApp was not moved from this computer. / WhatsApp no se trasladó desde este computador.")
    if transfer.running(CONTAINER):
        _docker("restart")


def _need_redis():
    if not transfer.running("pm-redis"):
        pmlib.run(["docker", "compose", "--env-file", os.path.join(pmlib.ROOT, ".env"),
                   "-f", os.path.join(pmlib.ROOT, "docker-compose.yml"), "up", "-d", "redis"])
    for _ in range(30):
        if subprocess.run(["docker", "exec", "pm-redis", "redis-cli", "ping"], capture_output=True).stdout.strip() == b"PONG":
            return
        time.sleep(1)
    raise PMError("Redis did not become ready")


def restore(env, path):
    """Install a moved session. All or nothing: on any failure the previous Evolution data is back."""
    if transfer.running(CONTAINER):
        raise PMError("Evolution must be stopped while a session is restored.")
    with tempfile.TemporaryDirectory(prefix="postforge-whatsapp-") as temporary:
        work = Path(temporary)
        with tarfile.open(path) as archive:
            transfer.safe_extract(archive, str(work), MEMBERS)
        facts = json.loads((work / "session.json").read_text())
        key = _key(facts["instance"])
        transfer.need_postgres()
        started = not transfer.running("pm-redis")
        _need_redis()
        kept = _schema_exists(env)
        if kept:
            transfer.sql(env, 'DROP SCHEMA IF EXISTS %s CASCADE' % PREVIOUS)
            transfer.sql(env, "ALTER SCHEMA %s RENAME TO %s" % (SCHEMA, PREVIOUS))
        try:
            transfer.pg(env, ["pg_restore", "--no-owner", "--no-privileges", "--single-transaction"],
                        stdin=(work / "evolution.dump").read_bytes())
            _redis("-X", "payload", "RESTORE", key, "0", "payload", "REPLACE", stdin=(work / "signal-keys.dump").read_bytes())
            found = _facts(env)
            found["keys"] = _hash_length(key)
            if any(found[name] != facts[name] for name in ("instance", "credentials", "contacts", "keys")):
                raise PMError("The WhatsApp session did not arrive complete. / La sesión de WhatsApp no llegó completa.")
        except BaseException:
            transfer.sql(env, "DROP SCHEMA IF EXISTS %s CASCADE" % SCHEMA)
            if kept:
                transfer.sql(env, "ALTER SCHEMA %s RENAME TO %s" % (PREVIOUS, SCHEMA))
            raise
        finally:
            if started:  # a clean stop also flushes the append-only file
                subprocess.run(["docker", "stop", "pm-redis"], capture_output=True, timeout=60)
    return found
