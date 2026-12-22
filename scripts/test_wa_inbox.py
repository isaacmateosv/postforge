# SPDX-License-Identifier: GPL-3.0-or-later
"""The WhatsApp chat acts on the plan you meant, once, and keeps going when something fails."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
import pmlib
import wa_inbox
import whatsapp_pending

IDENT = ("engine", "id", "555", {"555@s.whatsapp.net"})


class Inbox(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup)
        self.run = Path(folder.name); self.replies = []; self.fail = 0
        def api(env, method, path, body=None, timeout=0):
            if "sendText" in path:
                if self.fail:
                    self.fail -= 1
                    return 500, None
                self.replies.append(body["text"])
            return 200, {"key": {"id": "sent%d" % len(self.replies)}}
        for target in (patch.object(pmlib, "RUN_DIR", folder.name), patch.object(wa_inbox, "STATE_FILE", str(self.run / "state.json")),
                       patch.object(wa_inbox, "CONFIRM_DIR", str(self.run / "plans")), patch.object(wa_inbox, "NUMBER_FILE", str(self.run / "number")),
                       patch.object(wa_inbox, "own_identity", return_value=IDENT), patch.object(wa_inbox, "evo_call", side_effect=api),
                       patch.object(wa_inbox, "ui_language", return_value="English"), patch.object(wa_inbox, "log"),
                       patch.object(wa_inbox.time, "sleep"), patch.object(whatsapp_pending, "process", return_value=[]),
                       patch.object(pmlib, "whatsapp_scratch", return_value=folder.name)):
            target.start(); self.addCleanup(target.stop)
        self.state = {"since": time.time() - 60, "done": [], "sent": []}

    def plan(self, caption, age=0):
        soon = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        identifier = wa_inbox.save_confirmation("Facebook tomorrow", [], None, {"caption": caption, "when_utc": soon, "targets": [], "notes": [], "networks": ["facebook"]}, "English")
        path = self.run / "plans" / (identifier + ".json"); stamp = time.time() - age; os.utime(path, (stamp, stamp))
        return identifier

    def receive(self, *texts):
        now = time.time() - 30
        rows = [{"id": "m%d" % index, "key": {"id": "k%d" % index}, "type": "conversation", "ts": now + index, "message": {"conversation": text}} for index, text in enumerate(texts)]
        with patch.object(wa_inbox, "messages_since", return_value=rows):
            wa_inbox.one_pass({}, self.state, False)

    def test_a_plan_number_keeps_meaning_the_same_plan(self):
        first = self.plan("first", age=100); second = self.plan("second")
        self.assertEqual((wa_inbox.confirmation_ref(first), wa_inbox.confirmation_ref(second)), ("1", "2"))
        self.assertEqual(wa_inbox.resolve_confirmation_ref("1")[1]["id"], first)
        self.receive("reject plan 1")
        self.assertEqual(wa_inbox.resolve_confirmation_ref("1"), (None, None))
        self.assertEqual(wa_inbox.resolve_confirmation_ref("2")[1]["id"], second)
        self.assertEqual(wa_inbox.confirmation_ref(self.plan("third")), "3")

    def test_latest_is_the_newest_and_an_unnumbered_approval_asks(self):
        newest = self.plan("newest"); self.plan("older", age=500); self.plan("oldest", age=900)
        self.assertEqual(wa_inbox.resolve_confirmation_ref("latest")[1]["id"], newest)
        with patch.object(wa_inbox.plan_post, "run") as run:
            self.receive("approve")
        run.assert_not_called()
        self.assertIn("Which one?", self.replies[0]); self.assertIn("`approve plan 1`: newest", self.replies[0])

    def test_an_approval_runs_once_even_if_its_reply_fails(self):
        self.plan("first", age=100); self.plan("second")
        self.fail = 99
        result = {"caption": "x", "targets": [], "notes": [], "warnings": [], "drafts": [{}], "when_local": "Tue"}
        with patch.object(wa_inbox.plan_post, "plan", return_value={"lang": "English"}), patch.object(wa_inbox.plan_post, "run", return_value=result) as run:
            self.receive("approve plan latest"); self.fail = 0
            self.receive("approve plan latest"); self.receive("approve plan latest")
        run.assert_called_once()
        self.assertEqual(len(wa_inbox.confirmation_paths()), 1)

    def test_a_failing_request_retries_without_blocking_the_next_or_repeating_forever(self):
        seen = []
        def act(env, ident, row, text, *rest):
            seen.append(text)
            if text == "bad":
                raise OSError("disk")
            return True
        with patch.object(wa_inbox, "act", side_effect=act):
            for _ in range(5):
                self.receive("bad", "good")
        self.assertEqual((seen.count("bad"), seen.count("good")), (wa_inbox.ATTEMPTS, 1))
        self.assertIn("couldn’t finish", self.replies[-1])

    def test_a_plan_that_was_never_shown_does_not_wait_for_approval(self):
        self.fail = 99
        result = {"caption": "x", "targets": [], "notes": [], "warnings": [], "drafts": [], "when_local": "Tue"}
        with patch.object(wa_inbox.plan_post, "plan", return_value={"lang": "English", "networks": ["facebook"]}), patch.object(wa_inbox.plan_post, "run", return_value=result):
            self.receive("Facebook tomorrow at 7pm; caption: hello")
        self.assertEqual(wa_inbox.confirmation_paths(), [])

    def test_its_own_replies_are_remembered_at_once(self):
        wa_inbox.reply({}, "engine", "555", "555", "caption", self.state, False)
        self.assertEqual(json.loads((self.run / "state.json").read_text())["sent"], ["sent1"])


class CarriedStatuses(unittest.TestCase):
    def test_unsent_statuses_move_and_wait_for_a_new_approval(self):
        with tempfile.TemporaryDirectory() as old, tempfile.TemporaryDirectory() as new:
            def place(folder):
                root = Path(folder); (root / "uploads/whatsapp-pending").mkdir(parents=True); (root / "uploads/whatsapp-pending/a.jpg").write_bytes(b"x")
                return patch.multiple(pmlib, RUN_DIR=folder, UPLOADS_DIR=str(root / "uploads")), patch.object(whatsapp_pending, "QUEUE_FILE", str(root / "queue.json"))
            a, b = place(old)
            with a, b:
                media = [str(Path(old) / "uploads/whatsapp-pending/a.jpg")]
                base = {"when": "2020-01-01T00:00:00+00:00", "caption": "c", "media": media, "approved": True, "approval_source": "desktop-review"}
                whatsapp_pending._write([dict(base, id="1", status="pending"), dict(base, id="2", status="sent"), dict(base, id="3", status="pending", media=["/etc/hosts"])])
                carried = json.loads(json.dumps(whatsapp_pending.carry()))
            self.assertEqual([(item["id"], item["media"]) for item in carried], [("1", ["whatsapp-pending/a.jpg"])])
            a, b = place(new)
            with a, b:
                hostile = [dict(carried[0], id="9", media=["../../etc/hosts"]), "text", {"id": 4}]
                self.assertEqual(whatsapp_pending.bring(carried + hostile), 1)
                self.assertEqual(whatsapp_pending.bring(carried), 0)
                item = whatsapp_pending._read()[0]
                self.assertFalse(whatsapp_pending._ready(item)); self.assertTrue(os.path.isfile(item["media"][0]))


if __name__ == "__main__":
    unittest.main()
