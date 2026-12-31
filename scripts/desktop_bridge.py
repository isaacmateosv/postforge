#!/usr/bin/env python3
# Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
# SPDX-License-Identifier: GPL-3.0-or-later
"""JSON-over-stdin bridge. Never opens a network listener or returns credentials."""
import contextlib
import io
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts/lib"))
import composer
import pmlib
import manage_posts


def dispatch(operation, payload):
    if operation in ("services_status", "services_action", "services_progress"):
        import service_control
        if operation == "services_action": return service_control.apply(payload)
        return service_control.task() if operation == "services_progress" else service_control.status()
    if operation == "services_prepare":
        import prepare_services, service_control
        return prepare_services.run_from_app(service_control.progress)
    if operation in ("evolution_engine", "evolution_engine_apply"):
        import evolution_engine
        return evolution_engine.apply(payload) if operation == "evolution_engine_apply" else evolution_engine.status()
    if operation in ("preferences","preferences_save"):
        import preferences
        return preferences.save(payload) if operation=="preferences_save" else preferences.status()
    if operation in ("places","places_save","places_remove","places_pages"):
        import places, preferences
        if operation=="places_pages":return places.pages(pmlib.load_env())
        return preferences.place_save(payload) if operation=="places_save" else preferences.place_remove(payload) if operation=="places_remove" else preferences.places_status()
    if operation=="requirements":
        import requirements_check
        return requirements_check.check()
    if operation in ("media_inspect", "media_frame"):
        import media_preview
        return media_preview.inspect(payload["path"]) if operation=="media_inspect" else media_preview.frame(payload["path"],payload.get("second",0))
    if operation in ("backup_start", "backup_status", "backup_recent"):
        import backup_assistant
        if operation=="backup_recent":return backup_assistant.recent()
        return backup_assistant.start(payload) if operation == "backup_start" else backup_assistant.status(payload["id"])
    if operation == "updates":
        import desktop_updates
        return desktop_updates.check(payload.get("components") is True,installed=payload.get("installed_version"))
    if operation == "update_download":
        import desktop_update_install
        return desktop_update_install.download(installed=payload.get("installed_version"))
    if operation in ("whatsapp_audience", "whatsapp_audience_save"):
        import whatsapp_audience
        return whatsapp_audience.status() if operation=="whatsapp_audience" else whatsapp_audience.save(payload)
    if operation in ("network_status", "network_apply"):
        import network_settings
        return network_settings.status(check=True,force=payload.get("force") is True) if operation=="network_status" else network_settings.apply(payload)
    env = pmlib.load_env()
    if operation == "reconnect_link":
        import desktop_status
        return desktop_status.reconnect_link(env,payload)
    if operation == "connections":
        import desktop_status
        return desktop_status.connections(env,renew=payload.get("renew") is True)
    if operation == "whatsapp_receipts":
        import desktop_status
        return desktop_status.receipts(env,payload)
    if operation == "whatsapp_use_here":
        import desktop_status
        return desktop_status.whatsapp_use_here(env, payload)
    if operation == "whatsapp_logout":
        import desktop_status
        return desktop_status.whatsapp_logout(env, payload)
    if operation == "whatsapp_finish":
        import desktop_status
        import subprocess
        result = desktop_status.whatsapp(env)
        if not result["connected"]:
            raise pmlib.PMError("WhatsApp is not linked yet.")
        outcome = subprocess.run([sys.executable, str(ROOT / "scripts/lib/wa_settings.py")], capture_output=True, timeout=25)
        try:
            restored = desktop_status.restore_audience(env, result.get("number", ""))
        except (pmlib.PMError, OSError, ValueError):
            restored = None  # the kept audience stays on disk for the next link to retry
        return dict(result, receipts_ready=outcome.returncode == 0, audience_restored=restored)
    if operation in ("dashboard", "whatsapp_state", "whatsapp_connect"):
        import desktop_status
        return desktop_status.dashboard(env) if operation == "dashboard" else desktop_status.whatsapp(env, connect=operation == "whatsapp_connect")
    if operation == "options":
        result = composer.options(env)
        raw = env.get("FRONTEND_URL", env.get("POSTIZ_LOCAL_URL", "http://localhost:4200"))
        parsed = urlsplit(raw)
        if (parsed.username or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment
                or not parsed.hostname or parsed.scheme not in ("https", "http")
                or (parsed.scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1"))):
            raise pmlib.PMError("Configure a valid Postiz origin.")
        result["calendar_url"] = raw.rstrip("/") + "/launches"
        result["version"] = (ROOT / "VERSION").read_text().strip()
        result["workspace"] = str(ROOT)
        return result
    if operation == "preview":
        return composer.preview(env, payload)
    if operation == "revise":
        return composer.revise(env, payload["review_id"], payload.get("edited"), payload.get("youtube_title"), payload.get("regenerate_title", False), payload.get("post_at"))
    if operation == "submit":
        return composer.submit(env, payload["review_id"], payload["mode"])
    if operation in ("cleanup_preview", "cleanup"):
        client = pmlib.Postiz(env)
        return (manage_posts.snapshot(env, payload["scope"], client) if operation == "cleanup_preview"
                else manage_posts.clear(env, payload, client))
    if operation == "help":
        language = "es" if payload.get("language") == "es" else "en"
        level = "technical" if payload.get("technical") else "quick"
        return {"markdown": (ROOT / "docs/help" / (level + "-" + language + ".md")).read_text()}
    if operation == "approve_status":
        import desktop_status
        if not desktop_status.whatsapp(env)["connected"]:
            raise pmlib.PMError("Connect WhatsApp before approving this Status. / Vincula WhatsApp antes de aprobar este Estado.")
        import host_agent
        import whatsapp_pending
        host_agent.start()
        identifier = whatsapp_pending.approve(payload["id"], source="desktop-review")
        if not identifier:
            raise pmlib.PMError("This Status is no longer waiting for approval.")
        return {"approved": identifier}
    if operation == "status_resolve":
        import whatsapp_pending
        action = payload.get("action")
        if action == "retry":
            import desktop_status
            if not desktop_status.whatsapp(env)["connected"]:
                raise pmlib.PMError("Connect WhatsApp before sending this Status again. / Vincula WhatsApp antes de volver a enviar este Estado.")
        identifier = whatsapp_pending.resolve(payload.get("id"), action)
        if not identifier:
            raise pmlib.PMError("This Status is no longer waiting for review. / Este Estado ya no espera revisión.")
        if action == "retry":
            import host_agent
            host_agent.start()
        return {"resolved": identifier, "action": action}
    if operation.startswith("telegram_"):
        import telegram_settings
        if operation == "telegram_resume":
            import service_control
            service_control.revive()
            return telegram_settings.status()
        actions = {"telegram_status": lambda: telegram_settings.status(),
                   "telegram_inspect": lambda: telegram_settings.inspect(payload),
                   "telegram_detect": lambda: telegram_settings.detect(payload),
                   "telegram_save": lambda: telegram_settings.save(payload),
                   "telegram_disconnect": lambda: telegram_settings.disconnect(payload)}
        if operation in actions:
            return actions[operation]()
    raise pmlib.PMError("Unknown desktop operation.")


def main():
    try:
        message = json.loads(sys.stdin.buffer.read(1_048_577))
        with contextlib.redirect_stdout(io.StringIO()):
            result = dispatch(message["operation"], message.get("payload") or {})
        response = {"ok": True, "result": result}
    except Exception as error:
        response = {"ok": False, "error": str(error)[:1200] if isinstance(error, (pmlib.PMError, ValueError))
                    else "The local planner could not complete this request. Check local services and setup."}
    print(json.dumps(response, ensure_ascii=False))


if __name__ == "__main__":
    main()
