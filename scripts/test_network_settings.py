# SPDX-License-Identifier: GPL-3.0-or-later
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import network_settings as net
from v2.gateway_setup import config

class NetworkTests(unittest.TestCase):
    def test_health_confirms_a_failed_probe_without_hiding_an_outage(self):
        for results, expected in (([False,True],True),([False,False],False)):
            with tempfile.TemporaryDirectory() as folder:
                root=Path(folder);(root/'run').mkdir()
                settings={key:'' for key in ('PM_CUSTOM_DOMAIN','PM_NGROK_DOMAIN','NGROK_DOMAIN','CLOUDFLARE_TUNNEL_TOKEN')}
                settings.update(PM_TUNNEL_PROVIDER='ngrok',FRONTEND_URL='https://synthetic.example')
                with patch.object(net,'ROOT',root),patch.object(net,'values',return_value=settings),patch.object(net.tunnel,'gateway_ready',side_effect=results) as probe:
                    self.assertEqual(net.status(check=True,force=True)['reachable'],expected)
                    self.assertEqual(probe.call_count,2)

    def test_public_media_preflight_rejects_mismatch_or_outage_without_writes(self):
        import plan_post
        for status in ({'url':'https://configured.example','needs_sync':True,'reachable':True},
                       {'url':'https://configured.example','needs_sync':False,'reachable':False},
                       {'url':'https://other.example','needs_sync':False,'reachable':True}):
            with patch.object(net,'status',return_value=status) as probe:
                with self.assertRaisesRegex(plan_post.PMError,'No posts were created'):
                    plan_post.verify_public_media_origin({'FRONTEND_URL':'https://configured.example'})
                probe.assert_called_once_with(check=True,force=True)
        with patch.object(net,'status',return_value={'url':'https://configured.example','needs_sync':False,'reachable':True}):
            plan_post.verify_public_media_origin({'FRONTEND_URL':'https://configured.example'})

    def test_crawler_policy_allows_signed_media_not_private_pages(self):
        from urllib.robotparser import RobotFileParser
        body=(Path(__file__).resolve().parent.parent/'v2/gateway/Caddyfile').read_text().split('respond `',1)[1].split('` 200',1)[0]
        robots=RobotFileParser();robots.parse(body.splitlines())
        for agent in ('facebookexternalhit','meta-externalfetcher','Facebot','other-crawler'):
            self.assertTrue(robots.can_fetch(agent,'https://synthetic.example/postforge-media/123/signature/uploads/video.mp4'))
            self.assertFalse(robots.can_fetch(agent,'https://synthetic.example/uploads/video.mp4'))
            self.assertFalse(robots.can_fetch(agent,'https://synthetic.example/launches'))

    def test_callbacks_distinguish_instagram_login_connectors(self):
        callbacks={item['network']:item['url'] for item in net.callbacks('https://example.test')}
        self.assertEqual(callbacks['instagram'],'https://example.test/integrations/social/instagram')
        self.assertEqual(callbacks['instagram-standalone'],'https://example.test/integrations/social/instagram-standalone')

    def test_provider_specs_keep_gateway_and_private_token(self):
        for provider in net.PROVIDERS:
            spec=json.loads(net.provider_block(provider).split(': ',1)[1])
            self.assertIn('postforge-gateway',spec['depends_on'])
            self.assertNotIn('ports',spec)
            self.assertTrue(spec['read_only'])
            if provider!='ngrok':self.assertEqual(spec['environment']['NGROK_AUTHTOKEN'],'')
        self.assertIn('http://postforge-gateway:8080',net.provider_block('trycloudflare'))
        self.assertNotIn('secret-value',net.provider_block('cloudflare'))

    def test_render_preserves_other_services_and_is_idempotent(self):
        original='services:\n  postforge-auth:\n    image: auth\n  ngrok:\n    image: old\n  other:\n    image: kept\n'
        changed=net.render_override(original,'trycloudflare')
        self.assertIn('  other:\n    image: kept',changed)
        self.assertIn('    image: auth',changed)
        self.assertEqual(net.render_override(changed,'trycloudflare'),changed)

    def fixture(self,root):
        (root/'run').mkdir();(root/'data/gateway').mkdir(parents=True)
        env='NGROK_DOMAIN=old.example.org\nFRONTEND_URL=https://old.example.org\nNEXT_PUBLIC_BACKEND_URL=https://old.example.org/api\nMAIN_URL=https://old.example.org\nPM_CUSTOM_DOMAIN=https://saved.example.org\nCLOUDFLARE_TUNNEL_TOKEN=private-saved-token-value\n'
        (root/'.env').write_text(env)
        (root/'data/gateway/configuration.yml').write_text(json.dumps(config('old.example.org')))
        (root/'docker-compose.override.yml').write_text('services:\n  postforge-gateway:\n    image: gateway\n  ngrok:\n    command: [old]\n')
        return env

    def test_rotation_rebases_only_media_and_keeps_saved_domain_and_token(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);self.fixture(root)
            with patch.object(net,'ROOT',root),patch.object(net.pmlib,'load_env',return_value={}),patch.object(net,'guard_idle',return_value='org'),patch.object(net.tunnel,'probe',return_value=b'Postiz'),patch.object(net.tunnel,'compose') as compose,patch.object(net,'quick_url',return_value='https://new-test-url.trycloudflare.com'),patch.object(net.tunnel,'apply_services'),patch.object(net.tunnel,'wait_until_ready'),patch.object(net,'rebase_media') as media:
                result=net.apply({'provider':'trycloudflare','rotate':True,'confirm':True})
            self.assertEqual(result['url'],'https://new-test-url.trycloudflare.com')
            self.assertEqual(result['custom_domain'],'https://saved.example.org')
            self.assertNotIn('private-saved-token-value',json.dumps(result))
            self.assertIn('private-saved-token-value',(root/'.env').read_text())
            self.assertTrue(any('--force-recreate' in call.args for call in compose.call_args_list))
            media.assert_called_once_with({},'org','https://old.example.org',result['url'])
            self.assertEqual(json.loads((root/'data/gateway/configuration.yml').read_text())['access_control']['default_policy'],'deny')

    def test_verification_failure_restores_all_private_configuration(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);original=self.fixture(root);gateway=(root/'data/gateway/configuration.yml').read_text();override=(root/'docker-compose.override.yml').read_text()
            with patch.object(net,'ROOT',root),patch.object(net.pmlib,'load_env',return_value={}),patch.object(net,'guard_idle',return_value='org'),patch.object(net.tunnel,'probe',return_value=b'ok'),patch.object(net.tunnel,'compose'),patch.object(net,'quick_url',return_value='https://new-test.trycloudflare.com'),patch.object(net.tunnel,'apply_services'),patch.object(net.tunnel,'wait_until_ready',side_effect=RuntimeError('bad endpoint')),patch.object(net,'rebase_media') as media:
                with self.assertRaisesRegex(net.pmlib.PMError,'previous configuration was restored'):net.apply({'provider':'trycloudflare','confirm':True})
            self.assertEqual((root/'.env').read_text(),original)
            self.assertEqual((root/'data/gateway/configuration.yml').read_text(),gateway)
            self.assertEqual((root/'docker-compose.override.yml').read_text(),override);media.assert_not_called()

    def test_quick_sync_and_rollback_never_rotate_the_live_connector(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);self.fixture(root)
            path=root/'.env';path.write_text(net.merge(path.read_text(),{'PM_TUNNEL_PROVIDER':'trycloudflare'}))
            with patch.object(net,'ROOT',root),patch.object(net.pmlib,'load_env',return_value={}),patch.object(net,'guard_idle',return_value='org'),patch.object(net.tunnel,'probe',return_value=b'ok'),patch.object(net.tunnel,'compose') as compose,patch.object(net,'quick_url',return_value='https://live-test.trycloudflare.com'),patch.object(net.tunnel,'apply_services') as apply_services,patch.object(net.tunnel,'wait_until_ready',side_effect=RuntimeError('temporary outage')):
                with self.assertRaises(net.pmlib.PMError):net.apply({'provider':'trycloudflare','confirm':True})
            self.assertTrue(apply_services.call_args.kwargs['preserve_connector'])
            connectors=[call.args for call in compose.call_args_list if call.args[-1:] == ('ngrok',)]
            self.assertTrue(connectors)
            self.assertTrue(all('--no-recreate' in args and '--force-recreate' not in args for args in connectors))

    def test_new_named_domain_requires_a_token_and_confirmation(self):
        with self.assertRaises(ValueError):net.apply({'provider':'trycloudflare'})
        with self.assertRaises(ValueError):net.merge('',{'KEY':'bad\nSETTING=value'})

    def test_restore_regenerates_named_profile_without_exposing_saved_token(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);self.fixture(root)
            path=root/'.env';path.write_text(net.merge(path.read_text(),{'PM_TUNNEL_PROVIDER':'cloudflare'}))
            net.restore_provider(path)
            override=(root/'docker-compose.override.yml').read_text()
            self.assertIn('"run"',override)
            self.assertIn('${CLOUDFLARE_TUNNEL_TOKEN:-}',override)
            self.assertNotIn('private-saved-token-value',override)
            self.assertEqual(net.values(path)['PM_CUSTOM_DOMAIN'],'https://saved.example.org')

    def test_media_rebase_includes_covers_but_never_caption_or_schedule(self):
        with patch.object(net.pmlib,'psql') as sql:
            net.rebase_media({},'org', 'https://old.example.org','https://new.example.org')
        query=sql.call_args.args[0]
        for field in ('image=','settings=','path=','thumbnail=','picture='):self.assertIn(field,query)
        self.assertIn('UPDATE "Integration" SET picture=',query)
        for field in ('content=','state=','publishDate=','token=','refreshToken='):self.assertNotIn(field,query)

    def test_quick_hostname_parser_does_not_accept_lookalike_domains(self):
        self.assertIsNone(net.QUICK.search('https://safe.trycloudflare.com.attacker.example'))
        self.assertEqual(net.QUICK.search('URL https://some-test.trycloudflare.com |').group(),'https://some-test.trycloudflare.com')

    def test_scheduled_posts_block_a_switch_only_while_one_may_be_publishing(self):
        import whatsapp_pending
        from contextlib import nullcontext
        client=type('Client',(),{'org_id':'org'})()
        with tempfile.TemporaryDirectory() as folder:
            for count,blocked in (('0',False),('1',True)):
                with patch.object(net.operation_guard,'assert_idle'),patch.object(net.pmlib,'Postiz',return_value=client),patch.object(net.pmlib,'psql',return_value=[[count]]) as sql,patch.object(net.pmlib,'JOBS_DIR',folder),patch.object(whatsapp_pending,'_queue_lock',return_value=nullcontext()),patch.object(whatsapp_pending,'_read',return_value=[]):
                    if blocked:
                        with self.assertRaisesRegex(net.Busy,'publishing'):net.guard_idle({})
                    else:self.assertEqual(net.guard_idle({}),'org')
                query=sql.call_args.args[0]
                self.assertIn("state='QUEUE'",query)
                self.assertIn("interval '30 minutes'",query);self.assertIn("interval '5 minutes'",query)

    def test_automatic_renewal_keeps_the_agent_running_and_tells_busy_from_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);self.fixture(root)
            with patch.object(net,'ROOT',root),patch.object(net.pmlib,'load_env',return_value={}),patch.object(net,'guard_idle',return_value='org'),patch.object(net.tunnel,'probe',return_value=b'Postiz'),patch.object(net.tunnel,'compose'),patch.object(net,'quick_url',return_value='https://auto-test-url.trycloudflare.com'),patch.object(net.tunnel,'apply_services'),patch.object(net.tunnel,'wait_until_ready'),patch.object(net,'rebase_media') as media,patch.object(net,'reload_agent') as reload:
                result=net.apply({'provider':'trycloudflare','rotate':True,'confirm':True,'auto':True})
            reload.assert_not_called()
            media.assert_called_once_with({},'org','https://old.example.org','https://auto-test-url.trycloudflare.com')
            self.assertTrue(json.loads((root/'run/network-last-change.json').read_text())['auto'])
            self.assertFalse(result['auto_renew']['active'])
        for raised,busy in ((net.Busy('A scheduled post is publishing. / Una publicación se está publicando.'),True),(BlockingIOError(),True),(RuntimeError('Docker could not apply. / Docker no pudo aplicar.'),False)):
            with patch.object(net,'apply',side_effect=raised):outcome=net.auto_apply(True)
            self.assertEqual((outcome['ok'],outcome['busy']),(False,busy))
            self.assertTrue(outcome['error']);self.assertNotIn(' / ',outcome['error'])
        renewed={'url':'https://new-auto.trycloudflare.com','previous_url':'https://old-auto.trycloudflare.com'}
        with patch.object(net,'apply',return_value=dict(renewed,provider='trycloudflare')) as apply:
            self.assertEqual(net.auto_apply(False),dict(renewed,ok=True))
        apply.assert_called_once_with({'provider':'trycloudflare','rotate':False,'confirm':True,'auto':True})

    def test_public_media_preflight_says_when_the_link_is_renewing_itself(self):
        import plan_post
        with patch.object(net,'status',return_value={'url':'https://configured.example','needs_sync':False,'reachable':False,'auto_renew':{'active':True}}):
            with self.assertRaisesRegex(plan_post.PMError,'No posts were created. PostForge is renewing'):
                plan_post.verify_public_media_origin({'FRONTEND_URL':'https://configured.example'})

if __name__=='__main__':unittest.main()
