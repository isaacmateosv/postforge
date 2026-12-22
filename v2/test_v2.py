# Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
# SPDX-License-Identifier: GPL-3.0-or-later
import os
import concurrent.futures
import threading
import time
import unittest
from urllib.parse import urlsplit
from unittest.mock import Mock, patch

import check_gateway
import ngrok_policy
import postforge_v2 as web
import telegram_worker as bot


class PreviewTests(unittest.TestCase):
    def test_slow_dns_has_bounded_wait_and_refresh_reuses_workers(self):
        release = threading.Event()
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=len(web.PROBES))
        try:
            with patch.object(web, "PROBE_POOL", pool), patch.object(web, "PROBE_TASKS", {}), \
                 patch.object(web, "PROBE_DEADLINE", 0.02), \
                 patch.object(web, "reachable", side_effect=lambda url: release.wait(3)) as check:
                started = time.monotonic()
                for _ in range(3):
                    self.assertFalse(any(web.services().values()))
                self.assertLess(time.monotonic() - started, 0.5)
                self.assertEqual(check.call_count, len(web.PROBES))
        finally:
            release.set()
            pool.shutdown(wait=True)

    def test_ping_interval_changes_start_a_full_interval_and_off_never_sends(self):
        state={"heartbeat":0}
        self.assertFalse(bot.heartbeat_due(state,60,1000))
        self.assertFalse(bot.heartbeat_due(state,60,4599))
        self.assertTrue(bot.heartbeat_due(state,60,4600))
        self.assertFalse(bot.heartbeat_due(state,30,4700))
        self.assertEqual(state['heartbeat'],4700)
        self.assertFalse(bot.heartbeat_due(state,0,8000))
        self.assertFalse(bot.heartbeat_due(state,0,800000))

    def test_google_policy_is_fail_closed_and_uses_exact_addresses(self):
        for values in ([], ["*@example.org"], ['x@example.org" || true']):
            with self.subTest(values=values), self.assertRaises(ValueError):
                ngrok_policy.make_policy(values)
        policy = ngrok_policy.make_policy(["Owner@example.org", "owner@example.org"])
        authenticate, deny = policy["on_http_request"]
        self.assertEqual(authenticate["actions"][0]["config"]["provider"], "google")
        self.assertEqual(deny["expressions"],
                         ['!(actions.ngrok.oauth.identity.email in ["owner@example.org"])'])
        self.assertEqual(deny["actions"][0]["config"]["status_code"], 403)

    def test_postiz_redirect_is_not_an_outer_login(self):
        postiz = "https://postiz.example.org/"
        gate = urlsplit("https://login.example.org/sso")
        self.assertFalse(check_gateway.gate_response(307, "/auth/login", postiz, gate))
        self.assertFalse(check_gateway.gate_response(200, "", postiz, gate))
        self.assertFalse(check_gateway.gate_response(302, "https://login.example.org/sso-evil", postiz, gate))
        self.assertTrue(check_gateway.gate_response(302, "https://login.example.org/sso/start", postiz, gate))
        self.assertTrue(check_gateway.gate_response(401, "", postiz, gate))

    def test_postiz_link_rejects_unsafe_urls(self):
        for url in ("javascript:alert(1)", "http://example.org", "https://a:b@example.org",
                    "https://example.org/path", "https://example.org/?redirect=1"):
            with self.subTest(url=url), patch.dict(os.environ, {"POSTIZ_BROWSER_URL": url}):
                self.assertIsNone(web.browser_url())

    def test_dashboard_has_language_and_distinguishes_reachability(self):
        with patch.object(web, "services", return_value=dict(zip(web.PROBES, [True, False, True]))):
            page = web.dashboard(True).decode()
        self.assertIn('lang="es-EC"', page)
        self.assertIn("Sin respuesta", page)
        self.assertIn("se revisan por separado", page)

    def test_telegram_rejects_unauthorized_chat_and_callback(self):
        call = Mock()
        for update in (
            {"message": {"from": {"id": 8}, "chat": {"type": "private", "id": 8}, "text": "/status"}},
            {"message": {"from": {"id": 7}, "chat": {"type": "group", "id": 7}, "text": "/status"}},
            {"callback_query": {"id": "q", "from": {"id": 8},
                                "message": {"chat": {"type": "private", "id": 7}}, "data": "status"}},
        ):
            bot.handle(call, update, 7, False)
        call.assert_not_called()

    def test_owner_can_refresh_and_heartbeat_contains_health(self):
        call = Mock()
        update = {"callback_query": {"id": "q", "from": {"id": 7},
                                     "message": {"chat": {"type": "private", "id": 7}}, "data": "status"}}
        with patch.object(bot, "services", return_value={"Postiz API": False}):
            bot.handle(call, update, 7, False)
            bot.send_status(call, 7, True, heartbeat=True)
        self.assertEqual([entry.args[0] for entry in call.call_args_list],
                         ["answerCallbackQuery", "sendMessage", "sendMessage"])
        self.assertIn("Postiz API: sin respuesta", call.call_args.kwargs["text"])
        self.assertEqual(call.call_args.kwargs["chat_id"], 7)





class TelegramSetupTest(unittest.TestCase):
    def test_discovery_requires_private_start_from_the_owner(self):
        from telegram_setup import pending_owners

        def update(owner, chat, message, kind="private"):
            return {"message": {"from": {"id": owner}, "chat": {"id": chat, "type": kind}, "text": message}}

        self.assertEqual(pending_owners([update(10, 10, "/start"), update(11, 10, "/start"),
                                         update(12, 12, "/status"), update(13, 13, "/start", "group")]), {10})

    def test_saves_bot_and_owner_separately_from_token(self):
        import os
        import tempfile
        from pathlib import Path
        from telegram_setup import save

        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder) / "telegram"
            token = "42:" + "synthetic" * 4
            save(directory, token, 17, "es", 15)
            self.assertEqual((directory / "token").read_text().strip(), token)
            settings = (directory / "settings.env").read_text()
            self.assertNotIn(token, settings)
            self.assertIn("TELEGRAM_BOT_ID=42", settings)
            self.assertIn("TELEGRAM_OWNER_ID=17", settings)
            if os.name != "nt":
                self.assertEqual(directory.stat().st_mode & 0o777, 0o700)
                self.assertEqual((directory / "settings.env").stat().st_mode & 0o777, 0o600)

class AgentLoop(unittest.TestCase):
    def test_local_failures_never_end_the_agent(self):
        import sys, tempfile, types
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            (folder / "token").write_text("123:" + "a" * 30)
            stop, handled = folder / "stop", []
            actions = Mock(); actions.tick.side_effect = OSError("docker"); actions.heartbeat_minutes.side_effect = ValueError()
            talk = Mock()
            def handle(update, more=False):
                handled.append((update["update_id"], more))
                if update["update_id"] == 1:
                    raise KeyError("bad")
            talk.handle.side_effect = handle
            batches = [[{"update_id": n, "message": {"media_group_id": "g"}} for n in (1, 2)] + [{"update_id": 3, "message": {}}]]
            def telegram(token, method, **_):
                if batches:
                    return batches.pop()
                stop.touch(); return []
            env = {"TELEGRAM_TOKEN_FILE": str(folder / "token"), "TELEGRAM_OWNER_ID": "7", "POSTFORGE_HOST_WORKER": "1", "POSTFORGE_STOP_FILE": str(stop)}
            modules = {"telegram_actions": types.SimpleNamespace(Actions=lambda *a: actions), "telegram_flow": types.SimpleNamespace(Conversation=lambda *a: talk)}
            with patch.dict(os.environ, env), patch.dict(sys.modules, modules), patch.object(bot, "STATE", folder / "telegram.json"), patch.object(bot, "telegram", telegram):
                bot.run()
            self.assertEqual(handled, [(1, True), (2, False), (3, False)])
            self.assertGreaterEqual(actions.tick.call_count, 2)


if __name__ == "__main__":
    unittest.main()
