# Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Tell the owner when a delivery did not happen, or soon will not.

Postiz keeps its own notifications inside its web page, so a failed post used to be visible only to
someone who looked. The host agent calls tick() on every loop; once a minute it compares what should
have gone out with what did, and sends each new problem once, by Telegram or else to the owner's own
WhatsApp chat. A notice that reached neither is tried again. It never publishes, retries or edits
anything, with one exception: it renews a Threads login that Postiz's own timer missed.
"""
import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import pmlib
import whatsapp_pending

STATE = Path(pmlib.RUN_DIR) / "delivery-watch.json"
CHAT = Path(pmlib.RUN_DIR) / "delivery-chat.json"
CHECK_SECONDS = 60
SLOW_SECONDS = 900         # checks that rarely change: logins, disk, Postiz's recovery job
LATE_SECONDS = 15 * 60     # the slowest post so far was confirmed 2 minutes after its time
DOWN_SECONDS = 5 * 60      # an update or restart is shorter
WARN_DAYS = (7, 2)
LOW_DISK = 5 * 1024 ** 3
NAMES = {"facebook": "Facebook", "instagram": "Instagram", "youtube": "YouTube", "tiktok": "TikTok", "threads": "Threads"}
NO_RENEWAL = ("facebook", "instagram")
POSTS = ('SELECT jsonb_build_object(\'id\', p.id, \'state\', p.state, \'network\', i."providerIdentifier", '
         '\'at\', to_char(p."publishDate", \'YYYY-MM-DD"T"HH24:MI:SS"Z"\'), \'error\', left(coalesce(p.error, \'\'), 600))::text '
         'FROM public."Post" p JOIN public."Integration" i ON i.id = p."integrationId" '
         'WHERE p."deletedAt" IS NULL AND p."parentPostId" IS NULL AND ('
         '(p.state = \'ERROR\' AND p."updatedAt" > (now() AT TIME ZONE \'utc\') - interval \'2 days\') OR '
         '(p.state = \'QUEUE\' AND p."publishDate" < (now() AT TIME ZONE \'utc\') - interval \'%d seconds\'))' % LATE_SECONDS)
CHANNELS = ('SELECT jsonb_build_object(\'id\', id, \'network\', "providerIdentifier", \'refresh_needed\', "refreshNeeded", '
            '\'unfinished\', "inBetweenSteps", \'expires\', to_char("tokenExpiration", \'YYYY-MM-DD"T"HH24:MI:SS"Z"\'))::text '
            'FROM public."Integration" WHERE "deletedAt" IS NULL AND NOT disabled')


def log(message):
    print(time.strftime("%Y-%m-%d %H:%M:%S") + " delivery-watch: " + message, flush=True)


def load():
    try:
        data = json.loads(STATE.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(state):
    STATE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = STATE.with_suffix(".tmp")
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as handle:
        json.dump(state, handle)
    os.replace(temporary, STATE)


def moment(value):
    try:
        when = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).timestamp()
    except ValueError:
        return None


def local(env, value):
    """A stored UTC time as the owner reads it."""
    stamp = moment(value)
    if stamp is None:
        return "?"
    try:
        from zoneinfo import ZoneInfo
        zone = ZoneInfo(env.get("PM_TIMEZONE", "America/Guayaquil"))
    except Exception:
        zone = None
    return datetime.fromtimestamp(stamp, zone).strftime("%d/%m %H:%M")


def reason(error):
    """The human part of Postiz's stored failure."""
    try:
        value = json.loads(error)
        while isinstance(value, dict):
            value = value.get("cause") or value.get("failure") or value.get("message") or ""
        error = value
    except ValueError:
        if '"message":"' in error:  # cut short by the query
            error = error.split('"message":"', 1)[1].split('"', 1)[0]
    return " ".join(str(error).split())[:160]


def recovery_running():
    """Whether Postiz's recovery job runs; None when the scheduler can't say."""
    query = 'WorkflowId="missing-post-workflow" AND ExecutionStatus="Running"'
    try:
        done = subprocess.run(["docker", "exec", "pm-temporal", "sh", "-c",
                               "temporal workflow count --address $(hostname -i):7233 --query '" + query + "'"],
                              capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    total = re.search(r"Total:\s*(\d+)", done.stdout + done.stderr)
    return int(total[1]) > 0 if done.returncode == 0 and total else None


def observe(env, slow):
    """What is true now. A part that cannot be read is None, never "fine"."""
    found = {"posts": None, "channels": None, "whatsapp": None, "services": None, "recovery": None, "disk": None, "database": None}
    try:
        found["posts"] = [json.loads(row[0]) for row in pmlib.psql(POSTS, env, timeout=20)]
        found["database"] = True
    except (pmlib.PMError, OSError):
        found["database"] = False
    except (ValueError, IndexError):
        pass
    try:
        code, body = pmlib.http("GET", "http://localhost:8080/instance/connectionState/" + env.get("WA_INSTANCE", "status-engine"),
                                {"apikey": env.get("AUTHENTICATION_API_KEY", "")}, timeout=5)
        found["whatsapp"] = "open" if code == 200 and isinstance(body, dict) and (body.get("instance") or {}).get("state") == "open" else "closed"
    except pmlib.PMError:
        found["whatsapp"] = "closed"
    try:
        found["services"] = pmlib.http("GET", env.get("POSTIZ_LOCAL_URL", "http://localhost:4200").rstrip("/") + "/api/", timeout=5)[0] == 200
    except pmlib.PMError:
        found["services"] = False
    if slow and found["database"]:
        try:
            found["channels"] = [json.loads(row[0]) for row in pmlib.psql(CHANNELS, env, timeout=20)]
        except (pmlib.PMError, OSError, ValueError, IndexError):
            pass
        found["recovery"] = recovery_running()
        remember_chat(env)
    if slow:
        found["disk"] = shutil.disk_usage(pmlib.ROOT).free
    return found


def problems(env, found, state, now, es):
    """Every current problem as {key: text}. A key is announced once while it lasts."""
    say = lambda en, spanish: spanish if es else en
    current = {}
    for post in found["posts"] or []:
        name = NAMES.get(post["network"].split("-")[0], post["network"])
        if post["state"] == "ERROR":
            current["post:" + post["id"]] = say(
                "✖ %s did not publish the post of %s. %s\nCheck the account before posting again, so it does not go out twice.",
                "✖ %s no publicó la publicación del %s. %s\nRevisa la cuenta antes de repetirla, para que no salga dos veces.") % (name, local(env, post["at"]), reason(post["error"]))
        else:
            current["late:" + post["id"]] = say(
                "⚠ %s has not confirmed the post of %s. It may still go out; check the Postiz calendar before posting it again.",
                "⚠ %s no ha confirmado la publicación del %s. Aún puede salir; revisa el calendario de Postiz antes de repetirla.") % (name, local(env, post["at"]))
    for item in whatsapp_pending.snapshot():
        due = moment(item.get("when"))
        if item.get("status") == "needs_review":
            current["status:%s:%s" % (item["id"], item.get("review_at"))] = say(
                "⚠ The WhatsApp Status of %s could not be confirmed. Check My status on your phone, then choose in PostForge whether to send it again.",
                "⚠ No se pudo confirmar el Estado de WhatsApp del %s. Revisa Mi estado en tu teléfono y elige en PostForge si se envía otra vez.") % local(env, item.get("when"))
        elif item.get("status") == "pending" and due and now - due > LATE_SECONDS:
            current["waiting:" + item["id"]] = (say(
                "⚠ The WhatsApp Status of %s is still waiting to be sent. PostForge sends it as soon as WhatsApp is linked and free.",
                "⚠ El Estado de WhatsApp del %s sigue esperando. PostForge lo enviará en cuanto WhatsApp esté vinculado y libre.")
                if item.get("approved") else say(
                "⚠ The WhatsApp Status of %s was not sent: it still needs your approval.",
                "⚠ El Estado de WhatsApp del %s no se envió: todavía necesita tu aprobación.")) % local(env, item.get("when"))
    for key, bad, text in (
            ("database", found.get("database") is False, say(
                "✖ Postiz's database is not answering, so nothing can publish. On the computer that runs PostForge, answer any system message asking for access for Docker; if there is none, restart Docker Desktop. Scheduled posts continue afterwards.",
                "✖ La base de datos de Postiz no responde, así que nada puede publicarse. En el computador donde corre PostForge, responde cualquier mensaje del sistema que pida acceso para Docker; si no hay ninguno, reinicia Docker Desktop. Las publicaciones programadas continúan después.")),
            ("services", found["services"] is False and found.get("database") is not False, say("⚠ Postiz is not answering. Scheduled posts wait until it returns. Open PostForge → Services.",
                                                         "⚠ Postiz no responde. Las publicaciones programadas esperan hasta que vuelva. Abre PostForge → Servicios.")),
            ("whatsapp", found["whatsapp"] == "closed" and bool(state.get("linked")), say(
                "⚠ WhatsApp is disconnected. Statuses wait until you link the phone again in PostForge.",
                "⚠ WhatsApp está desconectado. Los Estados esperan hasta que vuelvas a vincular el teléfono en PostForge."))):
        since = state.setdefault("since", {})
        if not bad:
            since.pop(key, None)
        elif now - since.setdefault(key, now) >= DOWN_SECONDS:
            current[key] = text
    if found["channels"] is None and found["disk"] is None:
        current.update({key: text for key, text in state.get("slow", {}).items()})
        return current
    slow = {}
    for channel in found["channels"] or []:
        network = channel["network"].split("-")[0]
        name, expires = NAMES.get(network, channel["network"]), moment(channel.get("expires")) if channel.get("expires") else None
        if channel["refresh_needed"] or channel["unfinished"]:
            slow["login:" + channel["id"]] = say("✖ %s needs you to connect it again. Its posts fail until then. Open PostForge → Connections and press Reconnect.",
                                                 "✖ Debes volver a conectar %s. Sus publicaciones fallarán hasta entonces. Abre PostForge → Conexiones y pulsa Reconectar.") % name
        elif expires and network in NO_RENEWAL:
            left = (expires - now) / 86400
            step = next((days for days in sorted(WARN_DAYS) if left <= days), None)
            if step:
                slow["expires:%s:%s:%s" % (channel["id"], channel["expires"], step)] = say(
                    "⚠ The %s connection expires on %s and cannot renew itself. Connect it again before then: PostForge → Connections → Reconnect.",
                    "⚠ La conexión de %s vence el %s y no se renueva sola. Vuelve a conectarla antes: PostForge → Conexiones → Reconectar.") % (name, local(env, channel["expires"]))
    if found["disk"] is not None and found["disk"] < LOW_DISK:
        slow["disk"] = say("⚠ This computer is almost out of disk space (%.1f GB free). Posting stops when it fills up.",
                           "⚠ Este computador casi no tiene espacio (%.1f GB libres). Las publicaciones se detienen si se llena.") % (found["disk"] / 1024 ** 3)
    if found["recovery"] is False:
        slow["recovery"] = say("⚠ Postiz's recovery job is not running, so a missed post would not be retried. Restart services in PostForge.",
                               "⚠ La tarea de recuperación de Postiz no está activa, así que no se reintentaría una publicación perdida. Reinicia los servicios en PostForge.")
    state["slow"] = slow
    current.update(slow)
    return current


def renew_threads(env, found, state, now):
    """Postiz renews Threads from a timer that does not survive a move; asking for its analytics renews
    it too. A login can't be renewed once it lapses, and a failed try marks it for reconnection, so
    this runs only in that window, at most every six hours, and only while Meta answers."""
    for channel in found["channels"] or []:
        expires = moment(channel.get("expires")) if channel.get("expires") else None
        if channel["network"] != "threads" or channel["refresh_needed"] or not expires or expires > now - 900:
            continue
        if now - state.get("renewed_at", 0) < 6 * 3600:
            return
        try:
            if pmlib.http("GET", "https://graph.threads.net/", timeout=8)[0] >= 500:
                return
            client = pmlib.Postiz(env)
            state["renewed_at"] = now
            pmlib.http("GET", client.base + "/analytics/" + channel["id"] + "?date=1", {"Authorization": client._key}, timeout=60)
            log("asked Postiz to renew the Threads login")
        except pmlib.PMError:
            return


def remember_chat(env):
    """Keep the owner's chat at hand: looking it up needs the database, which may be what failed."""
    import wa_inbox
    try:
        instance, _, number, _ = wa_inbox.own_identity(env)
        value = json.dumps([instance, number])
        if not CHAT.exists() or CHAT.read_text() != value:
            with os.fdopen(os.open(CHAT, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as handle:
                handle.write(value)
    except Exception:
        pass  # WhatsApp is optional


def own_chat(env, text):
    """The owner's own WhatsApp chat, for when Telegram is off or unreachable."""
    import wa_inbox
    try:
        instance, number = json.loads(CHAT.read_text())
    except (OSError, ValueError):
        instance, _, number, _ = wa_inbox.own_identity(env)
    code, _ = pmlib.http("POST", "http://localhost:8080/message/sendText/" + instance,
                         {"apikey": env.get("AUTHENTICATION_API_KEY", "")}, {"number": number, "text": wa_inbox.REPLY_MARK + "\n" + text}, timeout=30)
    if code >= 400:
        raise pmlib.PMError("own chat refused the notice")


def deliver(env, notify, text):
    for send in ([notify] if notify else []) + [lambda message: own_chat(env, message)]:
        try:
            send(text)
            return True
        except Exception:
            continue
    return False


def tick(env, notify=None, now=None, observe=observe, deliver=deliver):
    """One cheap step for the agent loop. Never raises: Statuses and Telegram must keep running."""
    try:
        return _tick(env, notify, time.time() if now is None else now, observe, deliver)
    except Exception as error:
        log("check skipped: " + (str(error)[:200] or type(error).__name__))
        return None


def _tick(env, notify, now, observe, deliver):
    state = load()
    if 0 <= now - state.get("checked_at", 0) < CHECK_SECONDS:
        return None
    if any((Path(pmlib.RUN_DIR) / name).exists() for name in ("publishing-paused", "idle-stop")):
        return None  # stopped on purpose
    first = "checked_at" not in state
    slow = not 0 <= now - state.get("slow_at", 0) < SLOW_SECONDS
    state["checked_at"] = now
    found = observe(env, slow)
    if slow:
        state["slow_at"] = now
        renew_threads(env, found, state, now)
    if found["whatsapp"] == "open":
        state["linked"] = True
    import wa_inbox
    current = problems(env, found, state, now, wa_inbox.ui_language() == "Spanish")
    told = state.get("told", {})
    if found["posts"] is None:  # unreadable is not resolved
        current.update({key: "" for key in told if key.startswith(("post:", "late:"))})
    if first:  # history from before this watcher existed is not news
        told = {key: now for key in current if key.startswith("post:")}
    fresh = [key for key in current if key not in told]
    if fresh and deliver(env, notify, "\n\n".join(current[key] for key in fresh[:8])):
        told.update({key: now for key in fresh[:8]})
        log("told the owner about %d problem(s)" % len(fresh[:8]))
    state["told"] = {key: at for key, at in told.items() if key in current}
    save(state)
    return fresh
