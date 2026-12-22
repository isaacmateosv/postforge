# SPDX-License-Identifier: GPL-3.0-or-later
"""No delivery fails silently, no Status goes out twice, and one odd message never stops the chat."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import delivery_watch as watch
import operation_guard
import plan_post
import pmlib
import wa_inbox
import whatsapp_pending

FINE = {"posts": [], "channels": [], "whatsapp": "open", "services": True, "recovery": True, "disk": 10 ** 12}


class Folder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup)
        self.root = Path(folder.name); (self.root / "run").mkdir()
        for target in (patch.multiple(pmlib, ROOT=folder.name, RUN_DIR=str(self.root / "run"), UPLOADS_DIR=str(self.root / "uploads")),
                       patch.object(whatsapp_pending, "QUEUE_FILE", str(self.root / "run/whatsapp-pending.json")),
                       patch.object(watch, "STATE", self.root / "run/delivery-watch.json"), patch.object(watch, "log"),
                       patch.object(wa_inbox, "ui_language", return_value="English")):
            target.start(); self.addCleanup(target.stop)

    def status(self, **values):
        item = dict({"id": "s1", "when": "2020-01-01T00:00:00+00:00", "status": "pending", "approved": True, "approval_source": "desktop-review", "media": []}, **values)
        whatsapp_pending._write([item])


class Watcher(Folder):
    def setUp(self):
        super().setUp()
        self.now = time.time(); self.sent = []; self.works = True
        self.check(FINE)

    def check(self, found, minutes=1):
        self.now += minutes * 60
        def deliver(env, notify, text):
            if self.works:
                self.sent.append(text)
            return self.works
        watch.tick({}, now=self.now, observe=lambda env, slow: dict(found, **({} if slow else {"channels": None, "disk": None, "recovery": None})), deliver=deliver)

    def test_a_failed_post_is_told_once_with_its_reason(self):
        error = json.dumps({"cause": {"failure": {"message": "Please re-authenticate your YouTube account"}}})
        post = dict(FINE, posts=[{"id": "p", "state": "ERROR", "network": "youtube", "at": "2026-11-18T02:05:00Z", "error": error}])
        self.check(post); self.check(post); self.check(dict(FINE, posts=None)); self.check(post)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("YouTube did not publish", self.sent[0]); self.assertIn("Please re-authenticate", self.sent[0])

    def test_a_notice_nobody_received_is_sent_again(self):
        late = dict(FINE, posts=[{"id": "p", "state": "QUEUE", "network": "facebook", "at": "2026-11-18T02:05:00Z", "error": ""}])
        self.works = False; self.check(late); self.check(late)
        self.works = True; self.check(late)
        self.assertEqual(len(self.sent), 1); self.assertIn("has not confirmed", self.sent[0])

    def test_short_outages_stay_quiet_and_long_ones_repeat_after_recovery(self):
        down = dict(FINE, whatsapp="closed", services=False)
        self.check(down); self.check(down); self.assertEqual(self.sent, [])
        self.check(down, 6); self.assertEqual(len(self.sent), 1)
        self.assertIn("WhatsApp is disconnected", self.sent[0]); self.assertIn("Postiz is not answering", self.sent[0])
        self.check(FINE); self.check(down); self.check(down, 6); self.assertEqual(len(self.sent), 2)

    def test_a_frozen_database_is_reported_even_while_postiz_shows_its_page(self):
        def http(method, url, *args, **kwargs):
            return 200, {"instance": {"state": "open"}}
        with patch.object(pmlib, "psql", side_effect=pmlib.PMError("No answer after 20 seconds")), patch.object(pmlib, "http", side_effect=http):
            found = watch.observe({}, True)
        self.assertIs(found["database"], False); self.assertIsNone(found["channels"])
        self.check(found); self.check(found, 6); self.check(found, 6)
        self.assertEqual(len(self.sent), 1); self.assertIn("restart Docker Desktop", self.sent[0])

    def test_the_notice_reaches_the_own_chat_without_the_database(self):
        with patch.object(watch, "CHAT", self.root / "run/chat.json"), \
             patch.object(wa_inbox, "own_identity", return_value=("engine", "id", "593", set())) as look:
            watch.remember_chat({}); look.side_effect = pmlib.PMError("no database")
            with patch.object(pmlib, "http", return_value=(201, {})) as send:
                self.assertTrue(watch.deliver({}, None, "notice"))
            self.assertEqual(send.call_args.args[3]["number"], "593")

    def test_a_command_that_never_answers_ends(self):
        with self.assertRaisesRegex(pmlib.PMError, "No answer"):
            pmlib.run([sys.executable, "-c", "import time; time.sleep(30)"], timeout=1)

    def test_logins_warn_a_week_and_two_days_ahead(self):
        def at(days):
            stamp = datetime.fromtimestamp(self.now + 1200 + days * 86400, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            return dict(FINE, channels=[{"id": "f", "network": "facebook", "refresh_needed": False, "unfinished": False, "expires": stamp}])
        far = at(9); self.check(far, 20); self.assertEqual(self.sent, [])
        self.check(far, 3 * 1440); self.check(far, 20); self.assertEqual(len(self.sent), 1)
        self.check(far, 5 * 1440); self.check(far, 20); self.assertEqual(len(self.sent), 2)

    def test_statuses_that_wait_or_failed_and_a_stopped_recovery_job(self):
        self.status(status="needs_review", review_at=1); self.check(FINE)
        self.assertIn("could not be confirmed", self.sent[-1])
        self.status(id="s2", approved=False); self.check(FINE); self.assertIn("still needs your approval", self.sent[-1])
        self.check(dict(FINE, recovery=False), 20); self.assertIn("recovery job", self.sent[-1])

    def test_a_missing_recovery_job_is_not_mistaken_for_unknown(self):
        import subprocess
        for code, out, expected in ((0, "Total: 0\n", False), (0, "Total: 1\n", True), (1, "", None)):
            with patch.object(watch.subprocess, "run", return_value=subprocess.CompletedProcess([], code, out, "")):
                self.assertIs(watch.recovery_running(), expected)

    def test_an_intentional_stop_is_silent(self):
        (self.root / "run/publishing-paused").touch()
        self.check(dict(FINE, services=False), 10); self.check(dict(FINE, services=False), 10)
        self.assertEqual(self.sent, [])

    def test_history_is_not_news_on_the_first_run(self):
        watch.STATE.unlink()
        self.check(dict(FINE, posts=[{"id": "old", "state": "ERROR", "network": "tiktok", "at": "2026-11-18T02:05:00Z", "error": "x"}]))
        self.assertEqual(self.sent, [])


class Delivery(Folder):
    def test_an_unlinked_phone_makes_an_approved_status_wait_instead_of_fail(self):
        self.status()
        with patch.object(pmlib, "http", return_value=(200, {"instance": {"state": "close"}})), patch.object(whatsapp_pending, "_send_item") as send:
            whatsapp_pending.process({}); send.assert_not_called()
            self.assertEqual(whatsapp_pending._read()[0]["status"], "pending")
            with patch.object(pmlib, "http", side_effect=pmlib.PMError("off")):
                whatsapp_pending.process({}); send.assert_not_called()
            with patch.object(pmlib, "http", return_value=(200, {"instance": {"state": "open"}})):
                whatsapp_pending.process({}); send.assert_called_once()

    def test_another_process_never_disturbs_a_send_in_progress(self):
        self.status(status="sending"); entered, leave = threading.Event(), threading.Event()
        def sender():
            with operation_guard.maintenance(pmlib.ROOT):
                entered.set(); leave.wait(5)
        thread = threading.Thread(target=sender); thread.start(); entered.wait(5)
        self.assertEqual(whatsapp_pending.recover_interrupted(), 0)
        self.assertEqual(whatsapp_pending._read()[0]["status"], "sending")
        leave.set(); thread.join()
        whatsapp_pending.process({})  # its sender is gone: it stops blocking updates and asks the owner
        self.assertEqual(whatsapp_pending._read()[0]["status"], "needs_review")

    def test_an_unreadable_queue_is_never_overwritten(self):
        path = Path(whatsapp_pending.QUEUE_FILE); path.write_text('[{"id": "a"')
        with self.assertRaises(pmlib.PMError):
            whatsapp_pending.approve("a")
        self.assertEqual(path.read_text(), '[{"id": "a"')

    def test_a_request_waits_for_a_status_on_its_way(self):
        entered = threading.Event()
        def sender():
            with operation_guard.maintenance(pmlib.ROOT):
                entered.set(); time.sleep(1.2)
        thread = threading.Thread(target=sender); thread.start(); entered.wait(5)
        with self.assertRaises(operation_guard.Busy):
            with operation_guard.maintenance(pmlib.ROOT): pass
        with operation_guard.maintenance(pmlib.ROOT, wait=10): pass
        thread.join()


class Chat(unittest.TestCase):
    def test_unusual_separators_inside_a_message_do_not_break_the_reader(self):
        for mark in (" ", " ", "\x85", "\x0b", "\x0c", "\x1c"):
            with patch.object(pmlib, "run", return_value='["a' + mark + 'b"]\nsecond'):
                self.assertEqual(pmlib.psql("", {}), [['["a' + mark + 'b"]'], ["second"]])

    def test_a_newly_linked_phone_never_replays_its_history(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(wa_inbox, "STATE_FILE", folder + "/none.json"), \
             patch.object(wa_inbox, "own_identity", return_value=("i", "id", "5", set())), patch.object(whatsapp_pending, "process"), \
             patch.object(pmlib, "whatsapp_scratch", return_value=folder), patch.object(wa_inbox, "messages_since", return_value=[]) as read:
            wa_inbox.one_pass({}, wa_inbox.load_state(), True)
            self.assertGreater(read.call_args.args[3], time.time() - 120)

    def test_a_half_saved_approval_cannot_be_approved_again(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(pmlib, "RUN_DIR", folder), patch.object(wa_inbox, "CONFIRM_DIR", folder + "/plans"), \
             patch.object(wa_inbox, "NUMBER_FILE", folder + "/n"), patch.object(wa_inbox, "reply") as reply, patch.object(wa_inbox, "log"), \
             patch.object(pmlib, "JOBS_DIR", folder + "/jobs"), patch.object(wa_inbox, "ui_language", return_value="English"), \
             patch.object(plan_post, "plan", return_value={"lang": "English"}):
            soon = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
            wa_inbox.save_confirmation("Facebook tomorrow", [], None, {"caption": "x", "when_utc": soon}, "English")
            refused = pmlib.PMError("link down"); refused.nothing_created = True
            for error, left in ((refused, 1), (OSError("reset"), 0)):
                with patch.object(plan_post, "run", side_effect=error):
                    wa_inbox.act({}, ("i", "id", "5", set()), {}, "approve plan 1", [], folder, {}, False)
                self.assertEqual(len(wa_inbox.confirmation_paths()), left)
            self.assertIn("only partly saved", reply.call_args.args[4])


if __name__ == "__main__":
    unittest.main()
