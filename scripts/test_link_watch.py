# SPDX-License-Identifier: GPL-3.0-or-later
"""The host agent keeps a temporary Postiz link working without anyone watching it."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parent / 'lib'))
import link_watch as watch

TEMPORARY = 'https://old-synthetic-link.trycloudflare.com'
RENEWED = 'https://new-synthetic-link.trycloudflare.com'
NOW = 1_800_000_000.0


def seen(**overrides):
    found = {'provider': 'trycloudflare', 'url': TEMPORARY, 'reachable': False, 'needs_sync': False,
             'gone': False, 'internet': True, 'local': True}
    found.update(overrides)
    return found


class DecideTests(unittest.TestCase):
    def test_a_working_or_permanent_link_needs_nothing(self):
        self.assertEqual(watch.decide({}, seen(reachable=True), NOW)[0], 'ok')
        self.assertEqual(watch.decide({}, seen(provider='cloudflare'), NOW)[0], 'idle')
        self.assertEqual(watch.decide({}, seen(provider='ngrok', gone=True), NOW)[0], 'idle')

    def test_a_deleted_quick_tunnel_is_renewed_at_once(self):
        self.assertEqual(watch.decide({}, seen(gone=True), NOW), ('renew', 'Cloudflare deleted the temporary link'))

    def test_a_restarted_connector_is_adopted_not_rotated(self):
        self.assertEqual(watch.decide({}, seen(needs_sync=True), NOW)[0], 'sync')
        self.assertEqual(watch.decide({}, seen(needs_sync=True, reachable=True), NOW)[0], 'sync')

    def test_no_renewal_while_offline_or_with_postiz_stopped(self):
        for found in (seen(gone=True, internet=False), seen(gone=True, local=False), seen(needs_sync=True, internet=False)):
            self.assertEqual(watch.decide({}, found, NOW)[0], 'wait')

    def test_an_unexplained_outage_gets_ten_minutes_to_recover_by_itself(self):
        self.assertEqual(watch.decide({}, seen(), NOW)[0], 'wait')
        self.assertEqual(watch.decide({'failing_since': NOW - 599}, seen(), NOW)[0], 'wait')
        self.assertEqual(watch.decide({'failing_since': NOW - 600}, seen(), NOW)[0], 'renew')

    def test_failed_renewals_back_off_but_a_clock_jump_cannot_stall_them(self):
        self.assertEqual(watch.decide({'next_attempt': NOW + 60}, seen(gone=True), NOW)[0], 'wait')
        self.assertEqual(watch.decide({'next_attempt': NOW - 1}, seen(gone=True), NOW)[0], 'renew')
        self.assertEqual(watch.decide({'next_attempt': NOW + 86400}, seen(gone=True), NOW)[0], 'renew')

    def test_tunnel_gone_reads_only_the_latest_registration(self):
        refused = ('INF Registered tunnel connection connIndex=0\n'
                   'ERR Register tunnel error from server side error="Unauthorized: Tunnel not found"\n')
        self.assertTrue(watch.tunnel_gone(refused))
        self.assertFalse(watch.tunnel_gone(refused + 'INF Registered tunnel connection connIndex=0\n'))
        self.assertFalse(watch.tunnel_gone('WRN Serve tunnel error error="connection with edge closed"\n'))


class TickTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name) / 'link-watch.json'
        for target, value in ((watch, 'STATE'), (watch, 'log')):
            patcher = patch.object(target, value, self.state) if value == 'STATE' else patch.object(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.notices = []
        self.env = {'FRONTEND_URL': TEMPORARY, 'KEEP': 'yes'}

    def tick(self, found, outcome=None, now=NOW, error=None):
        calls = []

        def observe(env):
            if error:
                raise error
            return found

        def act(action):
            calls.append(action)
            return outcome or {'ok': False, 'busy': False, 'error': 'not expected'}
        with patch.object(watch, 'refresh', side_effect=lambda env: env.update(FRONTEND_URL=RENEWED)):
            result = watch.tick(self.env, notify=self.notices.append, now=now, observe=observe, act=act)
        return result, calls

    def test_a_deleted_link_is_renewed_and_the_owner_told(self):
        result = self.tick(seen(gone=True), {'ok': True, 'url': RENEWED, 'previous_url': TEMPORARY})
        self.assertEqual(result, ('renew', ['renew']))
        # Telegram posting compares the agent's settings with the live link.
        self.assertEqual(self.env, {'FRONTEND_URL': RENEWED, 'KEEP': 'yes'})
        self.assertEqual(len(self.notices), 1)
        self.assertIn(RENEWED, self.notices[0])
        state = watch.load(self.state)
        self.assertEqual((state['state'], state['url'], state['previous_url']), ('watching', RENEWED, TEMPORARY))
        self.assertNotIn('attempts', state)

    def test_a_restarted_connector_is_synchronized(self):
        self.assertEqual(self.tick(seen(needs_sync=True), {'ok': True, 'url': RENEWED})[1], ['sync'])

    def test_checks_run_at_most_once_a_minute(self):
        self.assertEqual(self.tick(seen(reachable=True)), ('ok', []))
        self.assertEqual(self.tick(seen(gone=True), now=NOW + 59), (None, []))
        self.assertEqual(self.tick(seen(gone=True), {'ok': True, 'url': RENEWED}, now=NOW + 60)[1], ['renew'])

    def test_a_failure_backs_off_and_warns_once(self):
        failure = {'ok': False, 'busy': False, 'error': 'Cloudflare did not supply a temporary URL in time.'}
        self.assertEqual(self.tick(seen(gone=True), failure)[0], 'failed')
        state = watch.load(self.state)
        self.assertEqual((state['state'], state['attempts'], state['next_attempt']), ('retry', 1, NOW + 300))
        self.assertEqual(self.notices, [])
        self.assertEqual(self.tick(seen(gone=True), failure, now=NOW + 120), ('wait', []))
        self.assertEqual(watch.load(self.state)['state'], 'retry')
        self.assertEqual(self.tick(seen(gone=True), failure, now=NOW + 301)[1], ['renew'])
        self.assertEqual(watch.load(self.state)['next_attempt'], NOW + 301 + 600)
        self.assertEqual(len(self.notices), 1)
        self.assertIn('could not renew', self.notices[0])
        self.tick(seen(gone=True), failure, now=NOW + 1000)
        self.assertEqual(len(self.notices), 1)

    def test_busy_services_postpone_without_counting_as_a_failure(self):
        busy = {'ok': False, 'busy': True, 'error': 'A scheduled post is publishing or about to publish.'}
        self.assertEqual(self.tick(seen(gone=True), busy)[0], 'busy')
        state = watch.load(self.state)
        self.assertEqual(state['state'], 'busy')
        self.assertNotIn('next_attempt', state)
        self.assertNotIn('attempts', state)
        self.assertEqual(self.tick(seen(gone=True), busy, now=NOW + 60)[1], ['renew'])
        self.assertEqual(self.notices, [])

    def test_a_link_that_recovers_by_itself_clears_the_outage(self):
        self.assertEqual(self.tick(seen()), ('wait', []))
        self.assertEqual(watch.load(self.state)['failing_since'], NOW)
        self.tick(seen(reachable=True), now=NOW + 60)
        state = watch.load(self.state)
        self.assertEqual(state['state'], 'watching')
        self.assertNotIn('failing_since', state)

    def test_a_broken_check_never_stops_the_agent(self):
        self.assertEqual(self.tick(None, error=RuntimeError('docker is restarting')), (None, []))

    def test_permanent_addresses_are_never_touched(self):
        self.assertEqual(self.tick(seen(provider='cloudflare', gone=True)), ('idle', []))


class ActTests(unittest.TestCase):
    def test_the_switch_runs_in_its_own_process_without_stale_urls(self):
        done = subprocess.CompletedProcess([], 0, stdout='noise\n{"ok": true, "url": "%s"}\n' % RENEWED, stderr='')
        with patch.dict(watch.os.environ, {'FRONTEND_URL': TEMPORARY}), patch.object(watch.subprocess, 'run', return_value=done) as run:
            self.assertEqual(watch.act('renew'), {'ok': True, 'url': RENEWED})
            self.assertEqual(run.call_args.args[0][-3:], ['trycloudflare', '--auto', '--rotate'])
            self.assertNotIn('FRONTEND_URL', run.call_args.kwargs['env'])
            watch.act('sync')
            self.assertEqual(run.call_args.args[0][-2:], ['trycloudflare', '--auto'])

    def test_a_crashed_switch_reports_its_last_error_line(self):
        crashed = subprocess.CompletedProcess([], 1, stdout='', stderr='Traceback\nRuntimeError: Docker could not apply\n')
        with patch.object(watch.subprocess, 'run', return_value=crashed):
            self.assertEqual(watch.act('renew'), {'ok': False, 'busy': False, 'error': 'RuntimeError: Docker could not apply'})


class SummaryTests(unittest.TestCase):
    def test_the_app_sees_renewal_only_while_the_agent_runs(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'run').mkdir()
            watch.save({'state': 'retry', 'error': 'offline', 'next_attempt': NOW}, root / 'run/link-watch.json')
            summary = watch.summary(root)
            self.assertEqual((summary['active'], summary['state'], summary['error']), (False, 'retry', 'offline'))


if __name__ == '__main__':
    unittest.main()
