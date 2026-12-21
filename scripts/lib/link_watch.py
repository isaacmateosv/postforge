# Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep a temporary (TryCloudflare) Postiz link working without anyone watching it.

Cloudflare deletes a quick tunnel that stays disconnected for a while (a network drop, a sleeping
Mac). cloudflared then retries forever with "Tunnel not found", the address never comes back and
publishing stops until someone requests a new link. A restarted connector has the opposite problem:
it serves a new address that Postiz does not know yet.

The host agent calls tick() on every loop. At most once a minute it checks the public link and, when
the link is gone, renews it through the same transactional switch the app uses
(network_settings.apply), which also moves scheduled posts' media links to the new address. It never
renews while the Mac is offline or Postiz is stopped, waits while something is publishing, and backs
off after failures.
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent.parent.parent
for _folder in (ROOT / "scripts" / "lib", ROOT / "scripts"):
    if str(_folder) not in sys.path:
        sys.path.append(str(_folder))

STATE = ROOT / "run" / "link-watch.json"
CHECK_SECONDS = 60                 # how often the public link is checked
GRACE_SECONDS = 600                # an unexplained outage this long counts as a lost link
BACKOFF = (300, 600, 1200, 2400, 3600)
URL_KEYS = ("NGROK_DOMAIN", "FRONTEND_URL", "NEXT_PUBLIC_BACKEND_URL", "MAIN_URL", "POSTFORGE_GATEWAY_HOST")
_announced = False


def load(path=None):
    try:
        data = json.loads((path or STATE).read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(state, path=None):
    path = path or STATE
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(state))
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def log(message):
    print(time.strftime("%Y-%m-%d %H:%M:%S") + " link-watch: " + message, flush=True)


def tunnel_gone(logs):
    """Cloudflare deleted the quick tunnel: its latest registration was refused and none succeeded since."""
    gone = logs.rfind("Tunnel not found")
    return gone >= 0 and logs.rfind("Registered tunnel connection") < gone


def tunnel_log():
    result = subprocess.run(["docker", "logs", "--tail", "60", "pm-tunnel"],
                            capture_output=True, text=True, timeout=10)
    return result.stdout + "\n" + result.stderr


def internet_up(host="api.trycloudflare.com", port=443, timeout=5):
    """Cloudflare hands out new links from this host; without it a renewal can only fail."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def local_up(env):
    import tunnel_url
    return tunnel_url.probe(env.get("POSTIZ_LOCAL_URL", "http://localhost:4200")) is not None


def observe(env):
    import network_settings
    status = network_settings.status(check=True, force=True)
    found = {"provider": status.get("provider"), "url": status.get("url"),
             "reachable": bool(status.get("reachable")), "needs_sync": bool(status.get("needs_sync"))}
    if found["provider"] == "trycloudflare" and not (found["reachable"] and not found["needs_sync"]):
        found.update(gone=tunnel_gone(tunnel_log()), internet=internet_up(), local=local_up(env))
    return found


def decide(state, found, now):
    """Return (action, reason): idle, ok, wait, sync or renew."""
    if found.get("provider") != "trycloudflare":
        return "idle", "permanent address"
    if found.get("reachable") and not found.get("needs_sync"):
        return "ok", "the public link works"
    if now < state.get("next_attempt", 0) <= now + BACKOFF[-1]:
        return "wait", "retrying after a failed renewal"
    if not found.get("internet"):
        return "wait", "this computer is offline"
    if not found.get("local"):
        return "wait", "Postiz is not running"
    if found.get("needs_sync"):
        return "sync", "the tunnel restarted with a new address"
    if found.get("gone"):
        return "renew", "Cloudflare deleted the temporary link"
    if now - state.get("failing_since", now) >= GRACE_SECONDS:
        return "renew", "the public link has not answered for 10 minutes"
    return "wait", "the link may come back by itself"


def _clean_env():
    return {key: value for key, value in os.environ.items() if key not in URL_KEYS}


def act(action):
    """Run the app's transactional switch in its own process; returns {ok, busy, url|error}."""
    command = [sys.executable, "-B", str(ROOT / "scripts" / "network_settings.py"), "trycloudflare", "--auto"]
    if action == "renew":
        command.append("--rotate")
    try:
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=1200, env=_clean_env())
    except (OSError, subprocess.SubprocessError) as error:
        return {"ok": False, "busy": False, "error": "the link switch did not run: " + str(error)[:200]}
    lines = result.stdout.strip().splitlines()
    try:
        outcome = json.loads(lines[-1])
        if isinstance(outcome, dict):
            return outcome
    except (IndexError, ValueError):
        pass
    detail = (result.stderr.strip().splitlines() or ["the link switch stopped without a result"])[-1]
    return {"ok": False, "busy": False, "error": detail[:300]}


def _spanish():
    return os.environ.get("TELEGRAM_LANGUAGE") == "es"


def renewed_message(url):
    if _spanish():
        return ("🔗 El enlace público de Postiz dejó de funcionar y PostForge lo renovó automáticamente.\n\n"
                f"Enlace nuevo: {url}\n\nYa puedes publicar y las publicaciones programadas usan el enlace nuevo. "
                "Tus redes siguen conectadas.")
    return ("🔗 Postiz’s public link stopped working, so PostForge renewed it automatically.\n\n"
            f"New link: {url}\n\nPosting works again and scheduled posts use the new link. "
            "Your social accounts stay connected.")


def failed_message(reason):
    if _spanish():
        return (f"⚠️ El enlace público de Postiz no funciona y PostForge aún no pudo renovarlo ({reason}). "
                "Seguirá intentándolo solo; revisa que Docker e internet estén funcionando.")
    return (f"⚠️ Postiz’s public link is down and PostForge could not renew it yet ({reason}). "
            "It keeps trying by itself; check that Docker and the internet are running.")


def announce(notify, text):
    if notify:
        try:
            notify(text)
        except Exception:
            log("could not send the Telegram notice")


def refresh(env):
    """The agent keeps one settings dict; posting compares it with the new public address."""
    import pmlib
    env.update(pmlib.load_env())


def tick(env, notify=None, now=None, observe=observe, act=act):
    """One cheap step for the agent loop. Never raises: Statuses and Telegram must keep running."""
    try:
        return _tick(env, notify, time.time() if now is None else now, observe, act)
    except Exception as error:
        log("check skipped: " + (str(error)[:200] or type(error).__name__))
        return None


def _tick(env, notify, now, observe, act):
    global _announced
    state = load()
    if 0 <= now - state.get("checked_at", 0) < CHECK_SECONDS:
        return None
    state["checked_at"] = now
    found = observe(env)
    if found.get("provider") == "trycloudflare" and not _announced:
        _announced = True
        log("keeping the temporary Postiz link working (checked every minute)")
    action, reason = decide(state, found, now)
    state["reason"] = reason
    if action in ("ok", "idle"):
        if state.get("state") not in (None, "watching"):
            log("the public link works again")
        save({"checked_at": now, "state": "watching", "reason": reason, "url": found.get("url"),
              "renewed_at": state.get("renewed_at")})
        return action
    state.setdefault("failing_since", now)
    if action == "wait":
        if state.get("state") != "retry" or now >= state.get("next_attempt", 0):
            state["state"] = "waiting"
        save(state)
        return action
    state["state"] = "renewing"
    save(state)
    log(reason + "; " + ("using the tunnel's new address" if action == "sync" else "requesting a new public link"))
    outcome = act(action)
    if outcome.get("ok"):
        url = outcome.get("url")
        save({"checked_at": now, "state": "watching", "reason": "renewed", "url": url,
              "previous_url": outcome.get("previous_url"), "renewed_at": time.time()})
        refresh(env)
        log("the public link works again at " + str(url))
        announce(notify, renewed_message(url))
        return action
    error = str(outcome.get("error") or "unknown error")[:300]
    if outcome.get("busy"):
        state.update(state="busy", error=error)
        save(state)
        log("renewal postponed until the current task finishes: " + error)
        return "busy"
    attempts = int(state.get("attempts", 0)) + 1
    delay = BACKOFF[min(attempts, len(BACKOFF)) - 1]
    state.update(state="retry", attempts=attempts, next_attempt=now + delay, error=error)
    if attempts >= 2 and not state.get("warned"):
        state["warned"] = True
        announce(notify, failed_message(error))
    save(state)
    log(f"renewal failed: {error}; next try in {delay // 60} min")
    return "failed"


def agent_running(root=None):
    folder = Path(root or ROOT) / "run" / "host-agent"
    try:
        pid = int((folder / "pid").read_text())
    except (OSError, ValueError):
        return False
    import file_lock
    import pmlib
    if not pmlib.pid_alive(pid):
        return False
    try:
        with file_lock.exclusive(str(folder / "lock"), blocking=False):
            return False
    except (BlockingIOError, PermissionError):
        return True


def summary(root=None):
    """For the app: is the agent keeping the temporary link alive, and how is it going?"""
    state = load(Path(root) / "run" / "link-watch.json" if root else None)
    return {"active": agent_running(root), "state": state.get("state", "watching"), "reason": state.get("reason"),
            "renewed_at": state.get("renewed_at"), "next_attempt": state.get("next_attempt"),
            "error": state.get("error")}
