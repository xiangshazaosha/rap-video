"""Offline host-contract tests. All tools and endpoints are inert strings."""
from pathlib import Path
import subprocess
import sys
import unittest

import test_handoff
from export_delivery import export_delivery
from handoff_core import PROGRESS
from record_progress import record
from select_shots import preview
from video_bridge import PREF, configure, flova_candidates, preference, validate_choice


TOOLS = ['mcp__flova__creation_'+name for name in ('quick_generate', 'quick_status', 'generation_models')]
API = dict(submit='https://example.invalid/jobs', status='https://example.invalid/jobs/{task_id}',
           credential_env='VIDEO_API_KEY')


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.f = test_handoff.HandoffTests()
        self.f.setUp()
        self.addCleanup(self.f.tearDown)
        self.work = self.f.root

    def test_deployment_prompt_no_network_no_overwrite(self):
        script = Path(__file__).with_name('video_bridge.py').resolve()
        cmd = [sys.executable, '-B', '-X', 'utf8', str(script), '--install-to', 'skills', '--tools', *TOOLS]
        configure(self.work, 'local')
        fresh = self.work/'fresh'
        fresh.mkdir()
        result = subprocess.run(cmd, cwd=fresh, capture_output=True, encoding='utf-8')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Flova MCP', result.stdout)
        self.assertIn('自有视频 API', result.stdout)
        self.assertIn('暂不接入', result.stdout)
        self.assertIn('当前可见 Flova', result.stdout)
        target = fresh/'skills'/'rap-video'
        self.assertTrue((target/'scripts'/'auto_review.py').is_file())
        self.assertTrue((target/'agents'/'openai.yaml').is_file())
        self.assertFalse(list(fresh.rglob(PREF)))
        self.assertEqual(subprocess.run(cmd, cwd=fresh, capture_output=True).returncode, 2)

    def test_flova_requires_one_complete_tool_family(self):
        other = [t.replace('mcp__flova__', 'mcp__codex_apps__flova_') for t in TOOLS]
        self.assertEqual(flova_candidates(TOOLS[:1] + other[1:]), [])
        with self.assertRaises(ValueError):
            configure(self.work, 'flova', TOOLS + other)
        configure(self.work, 'flova', TOOLS + other, submit=TOOLS[0])
        self.assertEqual(preference(self.work)['status'], TOOLS[1])

    def test_flova_packet_only_after_claim_and_only_once(self):
        root, _ = self.f.package(self.f.muse_plan())
        before = preview(root,'shot01')
        configure(self.work, 'flova', TOOLS)
        with self.assertRaises(ValueError):
            record(root, 'shot01', 'running', expect=before['claim_token'])
        check = preview(root, 'shot01')
        self.assertEqual(check['bridge']['operation'], 'check_capabilities')
        self.assertEqual(check['bridge']['audio_count'], 0)
        self.assertNotIn('target', check['bridge'])
        row = record(root, 'shot01', 'running', expect=check['claim_token'])
        self.assertEqual(row['bridge']['target'], TOOLS[0])
        self.assertEqual([a['kind'] for a in row['bridge']['inputs']], ['image'])
        self.assertEqual(row['bridge']['client_request_id'], row['attempt_id'])
        self.assertEqual(preview(root,'shot01')['bridge']['operation'], 'lookup_only')
        record(root, 'shot01', 'submitted', task_id='fake:one', attempt_id=row['attempt_id'])
        self.assertEqual(preview(root, 'shot01')['bridge']['target'], TOOLS[1])
        configure(self.work, 'local', change=True)
        self.assertEqual(preview(root, 'shot01')['bridge']['operation'], 'hold')

    def test_other_mcp_and_api_keep_profile_and_secrets_outside_package(self):
        plan = self.f.plan
        plan['project']['execution_profile'] = 'audio_reference'
        plan['shots'][0]['lyrics_audio_verified'] = True
        for kind in ('mcp', 'api'):
            if kind == 'mcp':
                with self.assertRaises(ValueError):
                    configure(self.work, kind, [], 'submit', 'status')
                configure(self.work, kind, ['make_video','lookup_job'], 'make_video','lookup_job')
            else:
                with self.assertRaises(ValueError):
                    configure(self.work, kind, **API)
                configure(self.work, kind, change=True, **API)
            root, result = self.f.package(plan)
            self.assertTrue(result['ok'])
            export_delivery(root, self.work/kind)
            self.assertFalse(list((self.work/kind).rglob(PREF)))
            check = preview(root, 'shot01')
            self.assertEqual(check['bridge']['audio_count'], 1)
            row = record(root, 'shot01', 'running', expect=check['claim_token'])
            self.assertEqual(row['bridge']['kind'], kind)
            self.assertEqual(preview(root,'shot01')['bridge']['operation'], 'hold')
            self.assertNotIn('example.invalid', (root/PROGRESS).read_text(encoding='utf-8'))
            self.assertNotIn('VIDEO_API_KEY', (root/PROGRESS).read_text(encoding='utf-8'))
            record(root, 'shot01', 'submitted', task_id='fake/123', attempt_id=row['attempt_id'])
            lookup = preview(root,'shot01')['bridge']
            self.assertEqual(lookup['operation'], 'lookup_only')
            if kind == 'api':
                self.assertEqual(lookup['target'], 'https://example.invalid/jobs/fake%2F123')

    def test_do_not_guess_legacy_audio_route(self):
        root, _ = self.f.package()
        configure(self.work, 'flova', TOOLS)
        info = preview(root, 'shot01')
        self.assertEqual(info['bridge']['operation'], 'hold')
        self.assertIsNone(info['claim_token'])
        with self.assertRaises(ValueError):
            record(root, 'shot01', 'running')

    def test_reject_embedded_credentials_and_unsigned_extra_config(self):
        for update in ({'submit':'http://example.invalid/video'}, {'submit':'https://key@example.invalid/v'},
                       {'submit':'https://example.invalid/v?token=x'}, {'status':'https://example.invalid/jobs'},
                       {'credential_env':'not the name'}, {'token':'forbidden'}):
            with self.assertRaises(ValueError):
                validate_choice(dict({'kind':'api', **API}, **update))
        self.assertFalse((self.work/PREF).exists())


if __name__ == '__main__':
    unittest.main()
