# Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
# SPDX-License-Identifier: GPL-3.0-or-later
import base64
import sys
from pathlib import Path
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / 'lib'))
import desktop_status
import pmlib
import plan_post
from datetime import datetime, timezone, timedelta

class DesktopStatusTests(unittest.TestCase):
    def setUp(self):
        # Synthetic planner fixtures have no real video to probe. Real-file
        # orientation is exercised separately by test_media_preview.py.
        orientation=patch.object(pmlib,'display_dimensions',side_effect=lambda path,width,height:(width,height))
        orientation.start();self.addCleanup(orientation.stop)

    def test_linked_whatsapp_never_creates_or_replaces_session(self):
        replies = [(200, {'instance': {'state': 'open'}}),
                   (200, [{'ownerJid': '593900000001@s.whatsapp.net', 'profileName': 'Synthetic Shop'}])]
        with patch.object(pmlib, 'http', side_effect=replies) as api:
            result = desktop_status.whatsapp({'AUTHENTICATION_API_KEY': 'synthetic'}, connect=True)
        self.assertTrue(result['connected'])
        self.assertNotIn('qr', result)
        self.assertEqual(result['number'], '+593900000001')
        self.assertEqual(result['profile_name'], 'Synthetic Shop')
        self.assertEqual([call.args[0] for call in api.call_args_list], ['GET', 'GET'])

    def test_whatsapp_logout_requires_confirmation_and_falls_back_to_delete(self):
        with self.assertRaises(ValueError):
            desktop_status.whatsapp_logout({}, {})
        replies = [(400, {}), (200, {}), (200, {'instance': {'state': 'close'}})]
        with patch.object(pmlib, 'http', side_effect=replies) as api, \
             patch('operation_guard.assert_idle'), patch.object(desktop_status, 'keep_audience') as keep:
            result = desktop_status.whatsapp_logout({'AUTHENTICATION_API_KEY': 'synthetic'}, {'confirmed': True})
        keep.assert_called_once()
        self.assertFalse(result['connected'])
        urls = [call.args[1] for call in api.call_args_list]
        self.assertIn('/instance/logout/status-engine', urls[0])
        self.assertIn('/instance/delete/status-engine', urls[1])

    def test_qr_is_embedded_and_non_image_response_is_rejected(self):
        png = b'\x89PNG\r\n\x1a\n' + b'synthetic'
        replies = [(200, {'instance': {'state': 'close'}}), (200, {'base64': base64.b64encode(png).decode()})]
        with patch.object(pmlib, 'http', side_effect=replies):
            self.assertTrue(desktop_status.whatsapp({}, True)['qr'].startswith('data:image/png;base64,'))
        replies[1] = (200, {'base64': base64.b64encode(b'<script>bad</script>').decode()})
        with patch.object(pmlib, 'http', side_effect=replies), self.assertRaises(pmlib.PMError):
            desktop_status.whatsapp({}, True)

    def test_long_short_preview_counts_stories_and_announces_separate_trim(self):
        now = datetime.now(timezone.utc)
        plan = plan_post.plan({}, 'Post everywhere tomorrow at 9am; caption: Exact test', ['sample.mp4'], 'English', now)
        plan['youtube_trim'] = True
        with patch.object(pmlib, 'Postiz') as api, patch.object(pmlib, 'normalize_media', return_value=('video','sample.mp4')), \
             patch.object(pmlib, 'is_short', return_value=False), patch.object(pmlib, 'ffprobe', return_value=(205,'h264','aac',720,1280)):
            api.return_value.integrations.return_value = [{'id': n, 'identifier': n, 'name': n} for n in ('youtube','facebook','instagram')]
            result = plan_post.run({}, plan, True)
            self.assertEqual(result['youtube_trim_seconds'],179)
            self.assertTrue(result['short'])
            self.assertTrue(any('2:59' in note for note in result['warnings']))
            self.assertEqual([t['parts'] for t in result['targets'] if t['placement']=='story'],[4,4])
            api.return_value.upload.assert_not_called()

    def test_youtube_upload_is_trimmed_without_changing_facebook_media(self):
        now = datetime.now(timezone.utc)
        plan = plan_post.plan({}, 'YouTube and Facebook tomorrow at 9am, posts only; caption: Exact test', ['original.mp4'], 'English', now)
        plan['youtube_trim'] = True
        with patch.object(pmlib, 'Postiz') as api, patch.object(pmlib, 'normalize_media', return_value=('video','original.mp4')), \
             patch.object(pmlib, 'is_short', return_value=False), \
             patch.object(pmlib, 'ffprobe', side_effect=lambda path: (179 if path.endswith('trimmed.mp4') else 205,'h264','aac',720,1280)), \
             patch.object(pmlib, 'to_mp4', return_value='trimmed.mp4') as trim, patch.object(pmlib, 'append_log'):
            api.return_value.integrations.return_value = [{'id': n, 'identifier': n, 'name': n} for n in ('youtube','facebook')]
            api.return_value.upload.side_effect = lambda path: {'id':path,'path':'/uploads/'+path}
            api.return_value.create_draft.return_value = [{'postId':'synthetic'}]
            plan_post.run({}, plan, False)
            trim.assert_called_once()
            self.assertEqual(trim.call_args.kwargs['max_seconds'],179)
            calls = {c.args[0]['identifier']:c.args[2][0]['path'] for c in api.return_value.create_draft.call_args_list}
            self.assertEqual(calls['youtube'],'/uploads/trimmed.mp4')
            self.assertEqual(calls['facebook'],'/uploads/original.mp4')

    def test_automatic_horizontal_youtube_keeps_full_original(self):
        plan=plan_post.plan({},'YouTube tomorrow at 9am; caption: Exact test',['sample.mp4'],'English',datetime.now(timezone.utc))
        plan.update(youtube_mode='auto',youtube_trim=True)
        with patch.object(pmlib,'Postiz') as api, patch.object(pmlib,'normalize_media',return_value=('video','original.mp4')), \
             patch.object(pmlib,'is_short',return_value=False),patch.object(pmlib,'ffprobe',return_value=(205,'h264','aac',1920,1080)), \
             patch.object(pmlib,'display_dimensions',return_value=(1920,1080)),patch.object(pmlib,'to_mp4') as trim, \
             patch.object(pmlib,'append_log'):
            api.return_value.integrations.return_value=[{'id':'youtube','identifier':'youtube','name':'YouTube'}]
            api.return_value.upload.return_value={'id':'original','path':'/uploads/original.mp4'}
            api.return_value.create_draft.return_value=[{'postId':'synthetic'}]
            result=plan_post.run({},plan,False)
            self.assertFalse(result['short']);self.assertIsNone(result['youtube_trim_seconds']);trim.assert_not_called()
            self.assertEqual(api.return_value.create_draft.call_args.args[2][0]['path'],'/uploads/original.mp4')

    def test_regular_mode_does_not_promise_to_override_youtube_short_classification(self):
        plan=plan_post.plan({},'YouTube tomorrow at 9am; caption: Exact test',['sample.mp4'],'English',datetime.now(timezone.utc))
        plan.update(youtube_mode='regular',youtube_trim=False)
        with patch.object(pmlib,'Postiz') as api,patch.object(pmlib,'normalize_media',return_value=('video','sample.mp4')), \
             patch.object(pmlib,'is_short',return_value=True):
            api.return_value.integrations.return_value=[{'id':'youtube','identifier':'youtube','name':'YouTube'}]
            with self.assertRaisesRegex(pmlib.PMError,'classify'):
                plan_post.run({},plan,True)
            api.return_value.upload.assert_not_called()

    def test_text_status_color_survives_queue_and_is_used_at_delivery(self):
        import tempfile
        import whatsapp_pending
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(whatsapp_pending, "QUEUE_FILE", str(Path(folder)/"queue.json")), \
             patch.object(pmlib, "whatsapp_scratch", return_value=folder), \
             patch.object(pmlib, "load_env", return_value={"WA_STATUS_AUDIENCE":"test"}), \
             patch.object(whatsapp_pending.subprocess, "run") as send:
            item_id = whatsapp_pending.enqueue("Synthetic text", [], [], datetime.now(timezone.utc), background="#8244aa")
            item = whatsapp_pending._read()[0]
            self.assertEqual(item["id"], item_id)
            self.assertEqual(item["background"], "#8244aa")
            whatsapp_pending._send_item(item)
            args = send.call_args.args[0]
            self.assertEqual(args[args.index("--bg")+1], "#8244aa")

    def test_approval_requires_connected_whatsapp_before_queue_change(self):
        import desktop_bridge
        with patch.object(pmlib, "load_env", return_value={}), \
             patch.object(desktop_status, "whatsapp", return_value={"connected":False}), \
             patch("whatsapp_pending.approve") as approve, \
             self.assertRaisesRegex(pmlib.PMError, "Connect WhatsApp"):
            desktop_bridge.dispatch("approve_status", {"id":"synthetic"})
        approve.assert_not_called()

class ConnectionHealthTests(unittest.TestCase):
    def health(self, **changes):
        import json
        item=dict(name='Synthetic channel',network='youtube',disabled=False,refresh_needed=False,
                  has_token=True,can_renew=True,expires='2099-11-01T20:02:17.53',
                  updated='2026-11-11T01:25:57.1',auth_error='2026-11-11T01:16:00.12')
        item.update(changes)
        with patch.object(pmlib,'Postiz') as client,patch.object(pmlib,'psql',return_value=[[json.dumps(item)]]):
            client.return_value.org_id='synthetic'
            return desktop_status.connections({})['items'][0]

    def test_reconnection_supersedes_old_auth_failure(self):
        self.assertEqual(self.health()['state'],'connected')

    def test_expired_token_with_refresh_is_pending_not_healthy(self):
        self.assertEqual(self.health(expires='2000-01-01T00:00:00')['state'],'renewal')
        self.assertEqual(self.health(expires='2000-01-01T00:00:00',can_renew=False)['state'],'reconnect')

    def test_missing_token_and_new_auth_failure_require_reconnection(self):
        self.assertEqual(self.health(has_token=False)['state'],'reconnect')
        self.assertEqual(self.health(auth_error='2026-11-11T02:00:00')['state'],'reconnect')
        self.assertEqual(self.health(refresh_needed=True)['state'],'reconnect')
        self.assertEqual(self.health(disabled=True)['state'],'paused')
        self.assertEqual(self.health(network='facebook',expires='2000-01-01T00:00:00')['state'],'reconnect')

    def test_a_login_that_cannot_renew_shows_its_last_two_weeks(self):
        soon=lambda days:(datetime.now(timezone.utc)+timedelta(days=days,hours=1)).isoformat()
        self.assertEqual(self.health(network='facebook',expires=soon(9))['days_left'],9)
        self.assertIsNone(self.health(network='facebook',expires=soon(40))['days_left'])
        self.assertIsNone(self.health(network='youtube',expires=soon(1))['days_left'])

    def link(self, network='facebook', url='https://www.facebook.com/v25.0/dialog/oauth?state=x', reachable=True, rows=None, identifier='channel-1', code=200):
        import json, network_settings
        rows=[[json.dumps({'network':network,'account':'page 1&x'})]] if rows is None else rows
        with patch.object(pmlib,'Postiz') as client,patch.object(pmlib,'psql',return_value=rows) as sql, \
             patch.object(network_settings,'status',return_value={'reachable':reachable,'needs_sync':False}), \
             patch.object(pmlib,'http',return_value=(code,{'url':url})) as api:
            client.return_value.org_id='org';client.return_value.base='http://localhost:4200/api/public/v1';client.return_value._key='k'
            return desktop_status.reconnect_link({},{'id':identifier}),sql,api

    def test_reconnect_opens_the_networks_own_login_for_that_account(self):
        result,sql,api=self.link()
        self.assertEqual(result['network'],'facebook')
        self.assertIn('"organizationId"=\'org\'',sql.call_args.args[0])
        self.assertTrue(api.call_args.args[1].endswith('/social/facebook?refresh=page%201%26x'))

    def test_reconnect_refuses_unknown_accounts_foreign_links_and_a_dead_address(self):
        for wrong in (dict(identifier="x' OR 1=1"),dict(identifier=''),dict(rows=[]),dict(network='mastodon'),dict(reachable=False),dict(code=500),
                      dict(url='http://www.facebook.com/x'),dict(url='https://www.facebook.com.evil.test/x'),dict(url='https://www.facebook.com@evil.test/'),dict(url=None)):
            with self.subTest(wrong),self.assertRaises(pmlib.PMError):self.link(**wrong)

    def refresh_fixture(self, failed=False, renew=True, code=200):
        import json
        before=dict(id='synthetic-channel',name='Synthetic',network='youtube',disabled=False,
                    refresh_needed=False,has_token=True,can_renew=True,expires='2000-01-01T00:00:00',updated='2026-11-11T01:25:57',auth_error=None)
        after=dict(before,expires='2099-01-01T00:00:00') if not failed else dict(before,refresh_needed=True)
        with patch.object(pmlib,'Postiz') as client,patch.object(pmlib,'psql',side_effect=[[[json.dumps(before)]],[[json.dumps(after)]]]),patch.object(pmlib,'http',return_value=(code,[])) as api:
            client.return_value.org_id='synthetic-org';client.return_value.base='http://localhost:4200/api/public/v1';client.return_value._key='synthetic-key'
            result=desktop_status.connections({},renew=renew)
        return result,api

    def test_manual_check_renews_expired_token_via_read_only_analytics(self):
        result,api=self.refresh_fixture()
        self.assertEqual(result['items'][0]['state'],'connected')
        self.assertEqual(api.call_args.args[0],'GET')
        self.assertTrue(api.call_args.args[1].endswith('/analytics/synthetic-channel?date=1'))
        self.assertNotIn('synthetic-key',str(result))

    def test_http_success_does_not_override_failed_renewal_metadata(self):
        result,api=self.refresh_fixture(failed=True)
        self.assertEqual(result['items'][0]['state'],'reconnect');self.assertEqual(api.call_count,1)

    def test_background_polling_never_renews_tokens(self):
        result,api=self.refresh_fixture(renew=False)
        self.assertEqual(result['items'][0]['state'],'renewal');api.assert_not_called()

    def test_failed_local_request_is_reported_without_assuming_reconnection(self):
        result,_=self.refresh_fixture(failed=False,code=503)
        self.assertTrue(result['checks_incomplete'])

    def test_receipts_validate_filters_and_limit_database_rows(self):
        import json
        with patch.object(pmlib,'psql',return_value=[[json.dumps({'at':2000000000})]]*6) as query:
            result=desktop_status.receipts({},dict(page=2,period='7',kind='video'))
        self.assertEqual(len(result['items']),5);self.assertTrue(result['has_more'])
        self.assertIn('LIMIT 6 OFFSET 10',query.call_args.args[0])
        self.assertIn("='videoMessage'",query.call_args.args[0])
        with self.assertRaises(pmlib.PMError):desktop_status.receipts({},dict(period="7; DROP TABLE"))

class HeldStatusTests(unittest.TestCase):
    """A Status held after a failed or interrupted send: its reason, and the person's retry or discard."""
    def setUp(self):
        import whatsapp_pending
        linked = patch.object(whatsapp_pending, "reachable", return_value=True)
        linked.start(); self.addCleanup(linked.stop)

    def queue(self, folder, **item):
        import whatsapp_pending
        base = {"id": "aabbcc112233", "status": "needs_review", "approved": True, "approval_source": "reviewed-direct-schedule",
                "when": "2026-01-01T00:00:00Z", "review_reason": "delivery_unconfirmed", "review_detail": "synthetic",
                "review_at": 1, "attempt_at": 1, "delivery_part": 1, "delivery_parts": 2, "completed_parts": 1}
        base.update(item)
        whatsapp_pending._write([base])
        return whatsapp_pending

    def test_failed_send_records_the_scripts_own_reason(self):
        import subprocess, tempfile, whatsapp_pending
        failure = subprocess.CalledProcessError(2, ["broadcast"], stderr="warning: skipped 1 entry\n✖ Audience 'all' resolved to zero valid recipients.\n")
        item = {"id": "aabbcc112233", "status": "pending", "approved": True, "approval_source": "desktop-review", "when": "2026-01-01T00:00:00Z"}
        with tempfile.TemporaryDirectory() as folder, \
             patch.object(whatsapp_pending, "QUEUE_FILE", str(Path(folder)/"queue.json")), \
             patch.object(pmlib, "ROOT", folder), patch.object(pmlib, "RUN_DIR", folder), \
             patch.object(pmlib, "whatsapp_scratch", return_value=folder), \
             patch.object(pmlib, "load_env", return_value={"WA_STATUS_AUDIENCE": "all"}), \
             patch.object(whatsapp_pending.subprocess, "run", side_effect=failure), \
             patch.object(whatsapp_pending.sys, "stderr"):
            whatsapp_pending._write([item])
            whatsapp_pending.process({})
            held = whatsapp_pending._read()[0]
        self.assertEqual(held["status"], "needs_review")
        self.assertEqual(held["review_detail"], "Audience 'all' resolved to zero valid recipients.")

    def test_retry_queues_the_status_again_without_the_old_attempt(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            import whatsapp_pending
            with patch.object(whatsapp_pending, "QUEUE_FILE", str(Path(folder)/"queue.json")), \
                 patch.object(pmlib, "ROOT", folder), patch.object(pmlib, "RUN_DIR", folder), \
                 patch.object(whatsapp_pending, "_send_item") as send:
                self.queue(folder)
                self.assertEqual(whatsapp_pending.resolve("aabbcc112233", "retry"), "aabbcc112233")
                item = whatsapp_pending._read()[0]
                self.assertEqual((item["status"], item["approval_source"], item["retried_from"]), ("pending", "desktop-review", "delivery_unconfirmed"))
                for key in ("review_reason", "review_detail", "completed_parts", "delivery_parts"):
                    self.assertNotIn(key, item)
                whatsapp_pending.process({})
                send.assert_called_once()
                self.assertEqual(whatsapp_pending._read()[0]["status"], "sent")
                self.assertIsNone(whatsapp_pending.resolve("aabbcc112233", "retry"))

    def test_discard_cancels_only_a_held_status(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            import whatsapp_pending
            with patch.object(whatsapp_pending, "QUEUE_FILE", str(Path(folder)/"queue.json")), \
                 patch.object(pmlib, "ROOT", folder):
                self.queue(folder, status="pending")
                self.assertIsNone(whatsapp_pending.resolve("aabbcc112233", "discard"))
                self.queue(folder)
                self.assertEqual(whatsapp_pending.resolve("aabbcc112233", "discard"), "aabbcc112233")
                item = whatsapp_pending._read()[0]
                self.assertEqual((item["status"], item["approved"]), ("cancelled", False))
                with self.assertRaises(pmlib.PMError):
                    whatsapp_pending.resolve("aabbcc112233", "send-everywhere")

    def test_retry_requires_a_linked_whatsapp_before_any_queue_change(self):
        import desktop_bridge
        with patch.object(pmlib, "load_env", return_value={}), \
             patch.object(desktop_status, "whatsapp", return_value={"connected": False}), \
             patch("whatsapp_pending.resolve") as resolve, \
             self.assertRaisesRegex(pmlib.PMError, "Connect WhatsApp"):
            desktop_bridge.dispatch("status_resolve", {"id": "synthetic", "action": "retry"})
        resolve.assert_not_called()

class WhatsAppAudienceCarryoverTests(unittest.TestCase):
    """Deleting the Evolution instance drops its contacts; only the same number gets them back."""
    def setUp(self):
        import tempfile
        self.folder = tempfile.TemporaryDirectory(); self.addCleanup(self.folder.cleanup)
        run_dir = patch.object(pmlib, 'RUN_DIR', self.folder.name); run_dir.start(); self.addCleanup(run_dir.stop)
        self.kept = Path(self.folder.name) / desktop_status.AUDIENCE_CARRYOVER

    def keep(self):
        import json
        snapshot = {'owner': '593900000001:7@s.whatsapp.net', 'contacts': [{'jid': '593900000002@s.whatsapp.net', 'name': "O'Neil"}]}
        with patch.object(pmlib, 'psql', return_value=[[json.dumps(snapshot)]]):
            self.assertEqual(desktop_status.keep_audience({}), 1)

    def test_unlink_fallback_keeps_the_audience_privately_before_deleting(self):
        import json, stat
        calls = []
        def http(method, url, *args, **kwargs):
            calls.append(url.rsplit('/', 2)[-2]); return (400, {}) if 'logout' in url else (200, {})
        snapshot = {'owner': '593900000001@s.whatsapp.net', 'contacts': [{'jid': '593900000002@s.whatsapp.net', 'name': 'Synthetic'}]}
        with patch.object(pmlib, 'http', side_effect=http), patch.object(pmlib, 'psql', return_value=[[json.dumps(snapshot)]]), \
             patch('operation_guard.assert_idle'), patch.object(desktop_status, 'whatsapp', return_value={'connected': False}):
            desktop_status.whatsapp_logout({}, {'confirmed': True})
        self.assertEqual(calls, ['logout', 'delete'])
        self.assertEqual(json.loads(self.kept.read_text())['owner'], '593900000001')
        if sys.platform != 'win32':  # Windows has no POSIX owner-only mode bits
            self.assertEqual(stat.S_IMODE(self.kept.stat().st_mode), 0o600)

    def test_same_number_gets_its_audience_back_once(self):
        self.keep()
        with patch.object(pmlib, 'psql', return_value=[['1']]) as psql:
            self.assertEqual(desktop_status.restore_audience({}, '+593 900 000 001'), 1)
        sql = psql.call_args.args[0]
        self.assertIn("O''Neil", sql); self.assertIn('ON CONFLICT DO NOTHING', sql)
        self.assertFalse(self.kept.exists())

    def test_another_number_never_inherits_the_audience(self):
        self.keep()
        with patch.object(pmlib, 'psql') as psql:
            self.assertEqual(desktop_status.restore_audience({}, '+593900000009'), 0)
        psql.assert_not_called()
        self.assertFalse(self.kept.exists())

if __name__ == '__main__':unittest.main()
