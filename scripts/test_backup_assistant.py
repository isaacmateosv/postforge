# Copyright © 2026 Isaac Mateo Sarzosa Valencia and contributors.
# SPDX-License-Identifier: GPL-3.0-or-later
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import backup_assistant as backup

class BackupTests(unittest.TestCase):
    def test_authenticated_roundtrip_and_tampering(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);source=folder/'source';source.write_bytes(b'private configuration\n'*100)
            sealed=folder/'private.pfbackup';backup.seal(source,sealed,'long passphrase here')
            restored=folder/'restored';backup.unseal(sealed,restored,'long passphrase here')
            self.assertEqual(source.read_bytes(),restored.read_bytes())
            with self.assertRaises(ValueError):backup.unseal(sealed,folder/'wrong','wrong passphrase')
            data=bytearray(sealed.read_bytes());data[-34]^=1;sealed.write_bytes(data)
            with self.assertRaises(ValueError):backup.unseal(sealed,folder/'tampered','long passphrase here')
            self.assertFalse((folder/'tampered').exists())

    def test_rejects_archive_paths_and_links(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);archive=folder/'bad.tar'
            with tarfile.open(archive,'w') as tar:
                for name in ['manifest.json','credentials.env.enc','postiz.tar','../escape']:
                    info=tarfile.TarInfo(name);info.size=1;tar.addfile(info,io.BytesIO(b'x'))
            with self.assertRaises(ValueError):backup.extract(archive,folder/'out')
            self.assertFalse((folder/'escape').exists())

    def test_restore_requires_inspection_and_confirmation(self):
        with patch.object(backup.subprocess,'Popen') as spawn:
            for payload in [dict(action='restore',password='long passphrase here'),dict(action='restore',password='long passphrase here',confirmed=True,fingerprint='../x')]:
                with self.assertRaises(ValueError):backup.start(payload)
            spawn.assert_not_called()

    def test_missing_worker_is_reported(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(backup,'JOBS',Path(folder)):
            identifier='a'*32
            backup.write_status(identifier,state='running')
            path=Path(folder)/(identifier+'.json');value=json.loads(path.read_text());value['updated']=0;path.write_text(json.dumps(value))
            self.assertEqual(backup.status(identifier)['state'],'error')

    def test_worker_request_is_not_saved(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(backup,'JOBS',Path(folder)),patch.object(backup.subprocess,'Popen') as spawn:
            result=backup.start(dict(action='inspect',password='a private passphrase',file='/tmp/example.pfbackup'))
            record=(Path(folder)/(result['id']+'.json')).read_text()
            self.assertNotIn('passphrase',record)
            self.assertNotIn('example',record)
            self.assertIn(b'a private passphrase',spawn.return_value.stdin.write.call_args.args[0])

    def test_recent_only_returns_live_task_reference_without_request_secrets(self):
        import os
        with tempfile.TemporaryDirectory() as folder,patch.object(backup,'JOBS',Path(folder)):
            identifier='a'*32
            backup.write_status(identifier,state='running',action='inspect',pid=os.getpid())
            self.assertEqual(backup.recent(),{'task':{'id':identifier,'action':'inspect'}})
            backup.write_status(identifier,state='done',result={'file':'/private/finished.pfbackup'})
            self.assertEqual(backup.recent(),{'task':None})

class DatabaseReadyTests(unittest.TestCase):
    def test_waits_for_the_finished_server_not_the_one_that_creates_the_database(self):
        transfer=backup.transfer;asked=[]
        def run(command,**_):
            asked.append(command)
            # The temporary server answers through its socket at once; TCP answers on the third try.
            ready='-h' not in command or len(asked)>=3
            return subprocess.CompletedProcess(command,0 if ready else 2)
        with patch.object(transfer,'running',return_value=True),patch.object(transfer.subprocess,'run',run),patch.object(transfer.time,'sleep'):
            transfer.need_postgres()
        self.assertEqual(len(asked),3)


@unittest.skipUnless(os.name=='posix' and shutil.which('bash') and shutil.which('openssl'),'the folder format is for the Mac terminal')
class FolderImportTests(unittest.TestCase):
    """migrate.sh import, in a throwaway copy: Docker, the host agent and the data import are stand-ins."""
    OLD='POSTGRES_USER=old\nPOSTGRES_DB=old\nPOSTGRES_PASSWORD=%s\nDATABASE_URL=postgresql://old\nJWT_SECRET=%s\n'%('a'*32,'b'*48)
    NEW='POSTGRES_USER=new\nPOSTGRES_DB=new\nPOSTGRES_PASSWORD=%s\nDATABASE_URL=postgresql://new\nJWT_SECRET=%s\n'%('c'*32,'d'*48)

    def restore(self,current,initialized):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)/'postforge';source=Path(folder)/'backup';tools=Path(folder)/'bin'
            scripts=Path(__file__).resolve().parent
            shutil.copytree(scripts,root/'scripts',ignore=shutil.ignore_patterns('__pycache__','test_*'))
            (root/'v2').mkdir()
            for module in (scripts.parent/'v2').glob('*.py'):shutil.copy(module,root/'v2')
            for path in (source,tools):path.mkdir()
            (root/'scripts/host_agent.py').write_text('')
            for path in (tools/'docker',root/'scripts/postiz-transfer.sh'):path.write_text('#!/bin/sh\nexit 0\n');path.chmod(0o755)
            env=dict(os.environ,PATH=str(tools)+os.pathsep+os.environ['PATH'],PM_PASSPHRASE='long passphrase here',PYTHONDONTWRITEBYTECODE='1')
            settings=root/'.env'
            settings.write_text(self.OLD);settings.chmod(0o600)
            subprocess.run([sys.executable,str(root/'scripts/credentials.py'),'export',str(source/'credentials.env.enc')],env=env,check=True,capture_output=True)
            (source/'postiz-1.tar').write_bytes(b'')
            settings.unlink()
            if current:settings.write_text(current)
            if initialized:(root/'data/postgres').mkdir(parents=True);(root/'data/postgres/PG_VERSION').write_text('15')
            result=subprocess.run(['bash',str(root/'scripts/migrate.sh'),'import',str(source),'--skip-installer','--replace'],env=env,capture_output=True,text=True)
            return result,settings.read_text() if settings.exists() else None

    def test_a_used_computer_keeps_its_database_login(self):
        result,settings=self.restore(self.NEW,True)
        self.assertEqual(result.returncode,0,result.stderr)
        for line in self.NEW.splitlines()[:4]:self.assertIn(line,settings.splitlines())
        self.assertIn('JWT_SECRET='+'b'*48,settings)
        self.assertNotIn('a'*32,settings)

    def test_a_fresh_computer_takes_the_login_from_the_backup(self):
        result,settings=self.restore(None,False)
        self.assertEqual(result.returncode,0,result.stderr)
        for line in self.OLD.splitlines():self.assertIn(line,settings.splitlines())

    def test_a_database_without_its_login_is_refused_and_nothing_changes(self):
        result,settings=self.restore('JWT_SECRET=x\n',True)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('login is missing',result.stderr)
        self.assertEqual(settings,'JWT_SECRET=x\n')

if __name__=='__main__':unittest.main()
