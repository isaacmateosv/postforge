# Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
# SPDX-License-Identifier: GPL-3.0-or-later
"""Backups work out of the box: built-in encryption that OpenSSL can still read, and the
WhatsApp Status audience carried to the restored installation."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / 'lib'))
import backup_assistant as backup
import credentials
import desktop_status
import pmlib

# Set by CI after building the app, or by hand: PM_DESKTOP_EXE=desktop/target/release/postforge-desktop
CONFIGURED = os.environ.get('PM_DESKTOP_EXE', '')
OWNER = '15550001111'
CONTACTS = [{'jid': '15550002222@s.whatsapp.net', 'name': 'Ana'}, {'jid': '15550003333@s.whatsapp.net', 'name': None}]


class BuiltInEncryption(unittest.TestCase):
    def test_the_app_helper_is_used_when_the_app_runs_the_runtime(self):
        with tempfile.TemporaryDirectory() as folder:
            helper = Path(folder) / 'postforge-desktop'
            helper.write_bytes(b'')
            with patch.dict(os.environ, {'PM_DESKTOP_EXE': str(helper)}):
                encrypt = credentials.encryption_command('encrypt', 'in', 'out')
                decrypt = credentials.encryption_command('decrypt', 'in', 'out')
            self.assertEqual(encrypt[:5], [str(helper), '--pm-crypt', 'encrypt', 'in', 'out'])
            self.assertRegex(encrypt[5], r'^[0-9a-f]{16}$')
            self.assertEqual(decrypt, [str(helper), '--pm-crypt', 'decrypt', 'in', 'out'])

    def test_outside_the_app_openssl_keeps_the_same_format(self):
        with patch.dict(os.environ, {'PM_DESKTOP_EXE': '/missing/postforge-desktop'}):
            self.assertEqual(credentials.encryption_command('decrypt', 'in', 'out'),
                             ['openssl', 'enc', '-d', '-aes-256-cbc', '-pbkdf2', '-iter', '600000', '-salt', '-pass', 'stdin', '-in', 'in', '-out', 'out'])

    def test_missing_encryption_is_explained(self):
        with patch.dict(os.environ, {'PM_DESKTOP_EXE': ''}), patch.object(credentials.subprocess, 'run', side_effect=FileNotFoundError):
            with self.assertRaisesRegex(RuntimeError, 'needs the PostForge app or OpenSSL'):
                credentials.run_openssl('encrypt', 'long passphrase here', 'in', 'out')

    @unittest.skipUnless(CONFIGURED, 'set PM_DESKTOP_EXE to a built PostForge desktop app')
    def test_backups_from_the_app_and_from_openssl_open_each_other(self):
        self.assertTrue(os.path.isfile(CONFIGURED), 'PM_DESKTOP_EXE does not point to the built app')
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            source = folder / 'source'
            source.write_bytes(os.urandom(300_001))
            backup.seal(source, folder / 'app.pfbackup', 'long passphrase here')
            backup.unseal(folder / 'app.pfbackup', folder / 'app.out', 'long passphrase here')
            self.assertEqual((folder / 'app.out').read_bytes(), source.read_bytes())
            with self.assertRaises(ValueError):
                backup.unseal(folder / 'app.pfbackup', folder / 'wrong.out', 'a wrong passphrase')
            credentials.run_openssl('encrypt', 'long passphrase here', source, folder / 'credentials.enc')
            with self.assertRaisesRegex(RuntimeError, 'bad decrypt'):
                credentials.run_openssl('decrypt', 'a wrong passphrase', folder / 'credentials.enc', folder / 'wrong-credentials')
            self.assertFalse((folder / 'wrong-credentials').exists())
            if not shutil.which('openssl'):
                self.skipTest('OpenSSL is not installed here; the app helper alone passed')
            with patch.dict(os.environ, {'PM_DESKTOP_EXE': ''}):
                backup.unseal(folder / 'app.pfbackup', folder / 'openssl.out', 'long passphrase here')
                backup.seal(source, folder / 'openssl.pfbackup', 'long passphrase here')
            self.assertEqual((folder / 'openssl.out').read_bytes(), source.read_bytes())
            backup.unseal(folder / 'openssl.pfbackup', folder / 'from-openssl.out', 'long passphrase here')
            self.assertEqual((folder / 'from-openssl.out').read_bytes(), source.read_bytes())


class WhatsAppAudienceInBackups(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        patcher = patch.object(pmlib, 'RUN_DIR', self.folder.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.carryover = Path(self.folder.name) / desktop_status.AUDIENCE_CARRYOVER

    def test_backup_keeps_the_audience_and_skips_it_without_whatsapp(self):
        with patch.object(desktop_status, 'audience_snapshot', return_value={'owner': OWNER, 'contacts': CONTACTS}):
            self.assertEqual(backup.whatsapp_audience({}), {'owner': OWNER, 'contacts': CONTACTS})
        with patch.object(desktop_status, 'audience_snapshot', side_effect=pmlib.PMError('schema "evolution" does not exist')):
            self.assertEqual(backup.whatsapp_audience({}), {})

    def test_only_a_number_and_whatsapp_contacts_are_accepted_from_a_backup(self):
        mixed = CONTACTS + [{'jid': '1203630@g.us', 'name': 'group'}, {'jid': "x'; DROP TABLE", 'name': 'bad'}, 'text', {'name': 'no jid'}]
        self.assertEqual(desktop_status.valid_audience({'owner': OWNER, 'contacts': mixed}), {'owner': OWNER, 'contacts': CONTACTS})
        long_name = desktop_status.valid_audience({'owner': OWNER, 'contacts': [{'jid': CONTACTS[0]['jid'], 'name': 'n' * 500}]})
        self.assertEqual(len(long_name['contacts'][0]['name']), 200)
        for kept in (None, [], {'owner': '+1 555', 'contacts': CONTACTS}, {'owner': OWNER, 'contacts': 'all'},
                     {'owner': OWNER, 'contacts': [{'jid': 'status@broadcast'}]}):
            self.assertIsNone(desktop_status.valid_audience(kept), kept)

    def test_carryover_is_private_and_waits_for_the_same_phone(self):
        self.assertEqual(desktop_status.save_carryover({'owner': OWNER, 'contacts': CONTACTS}), 2)
        if sys.platform != 'win32':
            self.assertEqual(self.carryover.stat().st_mode & 0o777, 0o600)
        with patch.object(desktop_status.pmlib, 'psql', return_value=[['19990000000@s.whatsapp.net']]) as psql:
            self.assertEqual(desktop_status.restore_audience_now({}), 0)
        self.assertEqual(psql.call_count, 1)
        self.assertTrue(self.carryover.exists())
        with patch.object(desktop_status.pmlib, 'psql', side_effect=[[[OWNER + ':12@s.whatsapp.net']], [['2']]]):
            self.assertEqual(desktop_status.restore_audience_now({}), 2)
        self.assertFalse(self.carryover.exists())

    def test_nothing_to_restore_now_without_a_carryover(self):
        with patch.object(desktop_status.pmlib, 'psql') as psql:
            self.assertEqual(desktop_status.restore_audience_now({}), 0)
        psql.assert_not_called()


if __name__ == '__main__':
    unittest.main()
