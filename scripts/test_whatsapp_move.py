# Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Moving the WhatsApp session: one computer at a time, and nothing lost when a step fails."""
import sys
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / 'lib'))
import backup_assistant as backup
import desktop_status
import operation_guard
import pmlib
import whatsapp_move as move
import whatsapp_pending

LOGIN = {'POSTGRES_USER': 'u', 'POSTGRES_DB': 'd', 'POSTGRES_PASSWORD': 'here', 'DATABASE_URL': 'postgresql://u:here@postgres:5432/d'}
FACTS = {'instance': 'abcdefgh-1', 'credentials': 'x', 'contacts': 2}


class Release(unittest.TestCase):
    def run_move(self, release, fail=None):
        steps = []
        with patch.object(move, '_docker', side_effect=steps.append), \
                patch.object(move, '_rename_client', side_effect=lambda env, a, b: steps.append(b) or release):
            try:
                with move.Moving({}) as moving:
                    if fail:
                        raise fail
                    moving.done()
            except (pmlib.PMError, OSError) as error:
                steps.append(type(error).__name__)
        return steps

    def test_evolution_is_stopped_first_and_parked_before_it_returns(self):
        self.assertEqual(self.run_move(True), ['stop', move.PARKED, 'start'])

    def test_a_failed_backup_leaves_the_session_here(self):
        self.assertEqual(self.run_move(True, OSError('disk full')), ['stop', 'start', 'OSError'])

    def test_a_session_that_cannot_be_released_cancels_the_move(self):
        self.assertEqual(self.run_move(False), ['stop', move.PARKED, 'start', 'PMError'])

    def test_nothing_is_copied_while_evolution_runs(self):
        with patch.object(move.transfer, 'running', return_value=True), tempfile.TemporaryDirectory() as folder:
            for action in (lambda: move.snapshot({}, Path(folder) / 'a'), lambda: move.restore({}, Path(folder) / 'a')):
                with self.assertRaisesRegex(pmlib.PMError, 'must be stopped'):
                    action()


class Restore(unittest.TestCase):
    def attempt(self, keys):
        """Snapshot with mocked stores, then restore where `keys` Signal keys arrive."""
        queries = []

        def sql(env, query, db=None):
            queries.append(query)
            return [['1']] if 'pg_namespace' in query else []
        with tempfile.TemporaryDirectory() as folder, patch.object(move.transfer, 'running', return_value=False), \
                patch.object(move.transfer, 'need_postgres'), patch.object(move, '_need_redis'), patch.object(move.transfer, 'sql', side_effect=sql), \
                patch.object(move.transfer, 'pg', return_value=b'dump'), patch.object(move, '_redis', return_value=b'\x04\r\n\x00\n\n') as redis, \
                patch.object(move, '_facts', side_effect=lambda env: dict(FACTS)), patch.object(move, '_hash_length', side_effect=[7, keys]), \
                patch.object(move.subprocess, 'run'):
            move.snapshot({}, Path(folder) / 'whatsapp.tar')
            try:
                move.restore({}, Path(folder) / 'whatsapp.tar')
                error = None
            except pmlib.PMError as failure:
                error = str(failure)
            return queries, error, redis.call_args.kwargs['stdin']

    def test_binary_keys_lose_only_the_newline_redis_cli_adds(self):
        _, error, sent = self.attempt(7)
        self.assertIsNone(error)
        self.assertEqual(sent, b'\x04\r\n\x00\n')

    def test_an_incomplete_session_puts_the_previous_one_back(self):
        queries, error, _ = self.attempt(6)
        self.assertIn('did not arrive complete', error)
        self.assertEqual(queries[-2:], ['DROP SCHEMA IF EXISTS evolution CASCADE', 'ALTER SCHEMA evolution_before_move RENAME TO evolution'])

    def test_a_key_name_from_a_backup_is_checked(self):
        for name in ('', 'x', '*', 'abcdefgh 1', "abcdefgh'--"):
            with self.assertRaises(pmlib.PMError):
                move._key(name)


class OldComputer(unittest.TestCase):
    def test_it_says_moved_and_refuses_a_qr(self):
        for answer in ((200, {'instance': {'instanceName': 'status-engine'}}), (404, {})):
            with patch.object(desktop_status.pmlib, 'http', return_value=answer) as http, patch.object(move, 'parked', return_value=5):
                self.assertEqual(desktop_status.whatsapp({}), {'connected': False, 'state': 'moved', 'moved_at': 5})
                with self.assertRaisesRegex(pmlib.PMError, 'moved to another computer'):
                    desktop_status.whatsapp({}, connect=True)
            self.assertTrue(all(call.args[0] == 'GET' for call in http.call_args_list))

    def test_an_approved_status_waits_instead_of_failing(self):
        for state, expected in ((None, False), ('close', False), ('open', True)):
            with patch.object(pmlib, 'http', return_value=(200, {'instance': {'state': state}})):
                self.assertEqual(whatsapp_pending.reachable({}), expected)

    def test_using_it_here_again_needs_confirmation(self):
        with patch.object(move, 'unpark') as unpark, patch.object(operation_guard, 'maintenance', return_value=nullcontext()):
            with self.assertRaises(ValueError):
                desktop_status.whatsapp_use_here({}, {})
            unpark.assert_not_called()
            desktop_status.whatsapp_use_here({}, {'confirmed': True})
            unpark.assert_called_once()


class DatabaseLogin(unittest.TestCase):
    def test_a_used_computer_keeps_its_own_login_and_gets_everything_else(self):
        text = backup.keep_database_login('JWT_SECRET=keep\nPOSTGRES_PASSWORD=old\nDATABASE_URL=old\n# POSTGRES_USER=note\n', LOGIN)
        self.assertNotIn('old', text)
        self.assertIn('JWT_SECRET=keep\n', text)
        for key, value in LOGIN.items():
            self.assertEqual(text.count('\n' + key + '=' + value + '\n'), 1)

    def test_an_unknown_login_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'login is missing'):
            backup.keep_database_login('', dict(LOGIN, DATABASE_URL=''))


if __name__ == '__main__':
    unittest.main()
