"""No generation, services or real footage. All packages are disposable fixtures."""
import copy
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_handoff
from build_handoff import build
from cut_integer_audio import cut
from export_delivery import export_delivery
from handoff_core import MANIFEST, PROGRESS, load_json, save_json, validate
from record_progress import record
from select_shots import preview, set_scope


class DispatchTests(unittest.TestCase):
    def setUp(self):
        self.f = test_handoff.HandoffTests()
        self.f.setUp()
        self.addCleanup(self.f.tearDown)
        self.root = self.f.root

    def plan(self, muse=False):
        plan = self.f.muse_plan() if muse else copy.deepcopy(self.f.plan)
        shot = plan['shots'][0]
        if not muse:
            plan['project']['execution_profile'] = 'audio_reference'
            shot['lyrics_audio_verified'] = True
        plan['project'].update(performance_mode='stage_performance', identity_locks={'甲': 'frame'})
        plan['assets'].append(dict(plan['assets'][0], id='stage'))
        shot.update(input_mode='multi_reference', prompt='跟随{{ref:frame}}，场景{{asset:stage}}。')
        shot['bindings'][0].update(role='identity', slot='甲')
        shot['bindings'].append(dict(slot='现场', asset_id='stage', role='scene', send_to_generator=True))
        second = copy.deepcopy(shot)
        second.update(id='shot02', order=2)
        second['bindings'].reverse()
        plan['shots'].append(second)
        return plan

    def test_cli_muse_delivery_without_archive_or_scope(self):
        plan = self.plan(muse=True)
        plan['shots'][0]['original_prompt'] = '仅供内部追溯'
        save_json(self.root/'plan.json', plan)
        scripts = Path(__file__).resolve().parent
        def run(script, *args):
            result = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(scripts/script), *args],
                                    cwd=self.root, capture_output=True, encoding='utf-8')
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)
        result = run('build_handoff.py', 'plan.json', 'work', '--delivery', 'send')
        out = self.root/'send'
        self.assertEqual(Path(result['delivery']), out/'00_Muse_execution.md')
        self.assertIn('时码待复核', (out/'00_Muse_execution.md').read_text(encoding='utf-8'))
        self.assertEqual({p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file()},
                         {'00_Muse_execution.md', 'assets/frame.png', 'assets/stage.png',
                          'prompts/001_shot01.txt', 'prompts/002_shot02.txt'})
        for i in (1, 2):
            info = run('select_shots.py', 'work', '--preview', f'shot0{i}')
            self.assertEqual(info['action'], 'not_selected')
            self.assertIsNone(info['claim_token'])
            self.assertEqual([a['label'] for a in info['attachments']], ['图片1','图片2'])
            prompt = out / f'prompts/00{i}_shot0{i}.txt'
            self.assertEqual(prompt.read_bytes(), (self.root/'work'/info['prompt_path']).read_bytes())
            body = prompt.read_text(encoding='utf-8')
            self.assertIn(f'跟随图片{i}', body)
            self.assertNotIn('.wav', body)
            self.assertIn(body.splitlines()[0], (out/'00_Muse_execution.md').read_text(encoding='utf-8'))
        self.assertTrue(run('check_handoff.py', 'work')['ok'])

    def test_audio_subset_and_no_overwrite(self):
        root, report = self.f.package(self.plan())
        self.assertTrue(report['ok'], report)
        original = (root/PROGRESS).read_bytes()
        p = preview(root, 'shot02')
        self.assertEqual([a['label'] for a in p['attachments']], ['图片1','音频1','图片2'])
        index = export_delivery(root, self.root/'send', ['shot02'])
        self.assertEqual(index.name, '00_Audio_execution.md')
        self.assertTrue((index.parent/'assets/audio.wav').is_file())
        self.assertNotIn('shot01', index.read_text(encoding='utf-8'))
        self.assertIn('音频1=assets/audio.wav', index.read_text(encoding='utf-8'))
        with self.assertRaises(ValueError):
            export_delivery(root, self.root/'send')
        self.assertEqual(original, (root/PROGRESS).read_bytes())

    def test_invalid_references_and_slot_drift(self):
        for prompt in ('图片3', '图1=assets/stage.png', '图2为甲。', '@Audio 2', 'Image2：assets/frame.png',
                       'assets/extra.png', '{{ref:absent}}', ''):
            plan = self.plan()
            plan['shots'][0]['prompt'] = prompt
            _, report = self.f.package(plan)
            self.assertTrue(report['shots']['shot01'], prompt)
            self.assertFalse(report['shots']['shot02'])
        plan = self.plan(muse=True)
        plan['shots'][0]['prompt'] = '按@Audio1表演'
        plan['shots'][1]['bindings'][-1]['asset_id'] = 'stage'
        _, report = self.f.package(plan)
        self.assertIn('本镜附件编号或文件不符：音频1', report['shots']['shot01'])
        self.assertIn('角色参考与项目锁定不符：甲', report['shots']['shot02'])

    def test_numbered_filename_is_not_a_reference_number(self):
        plan = self.plan()
        plan['assets'][-1]['id'] = 'image99'
        for shot in plan['shots']:
            next(b for b in shot['bindings'] if b['role'] == 'scene')['asset_id'] = 'image99'
            shot['prompt'] = '现场{{asset:image99}}，跟随{{ref:frame}}。'
        self.assertTrue(self.f.package(plan)[1]['ok'])

    def test_scene_only_and_multiuse(self):
        plan = self.plan()
        shot = plan['shots'][0]
        shot['bindings'][-1]['asset_id'] = 'frame'
        shot['prompt'] = '跟随{{ref:frame}}。'
        other = plan['shots'][1]
        other.update(required_reference_roles=['scene'], audio_requirement='no_audio',
                     bindings=other['bindings'][:1], prompt='只拍{{ref:stage}}。')
        root, report = self.f.package(plan)
        self.assertTrue(report['ok'], report)
        items = preview(root, 'shot01')['attachments']
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]['also'], [{'role':'scene', 'slot':'现场'}])
        index = export_delivery(root, self.root/'scene', ['shot02'])
        self.assertEqual([p.name for p in (index.parent/'assets').iterdir()], ['stage.png'])

    def test_integrity_failure_is_shot_local(self):
        for key in ('bindings_path', 'prompt_path', 'task_path', 'source_range'):
            root, _ = self.f.package(self.plan())
            manifest = load_json(root/MANIFEST)
            shot = manifest['shots'][0]
            if key == 'source_range':
                shot[key] = {'start': 1, 'end': 2}
                save_json(root/MANIFEST, manifest)
            else:
                path = root/shot[key]
                path.write_bytes(path.read_bytes() + b'!')
            with self.assertRaises(ValueError):
                record(root, 'shot01', 'running')
            with self.assertRaises(ValueError):
                export_delivery(root, self.root/'invalid')
            self.assertFalse((self.root/'invalid').exists())
            self.assertTrue(export_delivery(root, self.root/key, ['shot02']).is_file())

    def test_equal_length_wrong_cut(self):
        cut(self.root/'fixture.wav', self.root/'piece.wav', 0.125, 0.875, 1, 0.125)
        plan = self.plan()
        plan['assets'][1]['source'] = 'piece.wav'
        for shot in plan['shots']:
            shot.update(source_range={'start': .125, 'end': .875}, duration=.75, content_offset=.125, pad_tail=.125)
        plan['shots'][1]['source_range'] = {'start': 0, 'end': .75}
        root, report = self.f.package(plan)
        self.assertIn('等长音频', str(report['shots']['shot02']))
        self.assertEqual(preview(root, 'shot01')['keep_seconds'], [.125, .875])
        self.assertNotIn('source', load_json(root/MANIFEST)['assets'][1]['cut'])
        sidecar = self.root/'piece.mapping.json'
        sidecar.write_bytes(b'{')
        self.assertIn('原裁切记录', str(self.f.package(plan)[1]['shots']['shot01']))

    def test_one_claim_and_stale_receipts(self):
        root, _ = self.f.package(self.plan())
        token = preview(root, 'shot01')['claim_token']
        set_scope(root, ['shot01'], reason='测试范围缩小')
        with self.assertRaises(ValueError):
            record(root, 'shot01', 'running', expect=token)
        token = preview(root, 'shot01')['claim_token']

        def claim(_):
            try:
                return record(root, 'shot01', 'running', expect=token)['attempt_id']
            except ValueError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            winners = [r for r in pool.map(claim, range(2)) if r]
        self.assertEqual(len(winners), 1)
        first = winners[0]
        self.assertEqual(preview(root, 'shot01')['action'], 'reconcile')
        receipt = dict(task_id='fake:one', attempt_id=first)
        row = record(root, 'shot01', 'submitted', **receipt)
        self.assertEqual(record(root, 'shot01', 'submitted', **receipt), row)
        self.assertEqual(preview(root, 'shot01')['task_id'], 'fake:one')
        with self.assertRaises(ValueError):
            record(root, 'shot01', 'submitted', task_id='fake:two', attempt_id=first)
        with self.assertRaises(ValueError):
            record(root, 'shot01', 'failed', note='缺少尝试ID')
        record(root, 'shot01', 'failed', attempt_id=first, note='测试已确认失败')
        self.assertIsNone(claim(None))
        retry = preview(root, 'shot01')
        self.assertEqual(retry['action'], 'verify_retry')
        with self.assertRaises(ValueError):
            export_delivery(root, self.root/'bulk')
        self.assertTrue(export_delivery(root, self.root/'one', ['shot01']).is_file())
        row = record(root, 'shot01', 'running', expect=retry['claim_token'])
        self.assertEqual(row['previous_attempts'][0]['task_id'], 'fake:one')
        second = row['attempt_id']
        with self.assertRaises(ValueError):
            record(root, 'shot01', 'failed', attempt_id=first, note='过期通知')
        with self.assertRaises(ValueError):
            record(root, 'shot01', 'submitted', attempt_id=second, task_id='fake:one')
        record(root, 'shot01', 'failed', attempt_id=second, note='测试二次失败')
        self.assertEqual(preview(root, 'shot01')['action'], 'stop')
        self.assertEqual(preview(root, 'shot02')['action'], 'not_selected')
        self.assertEqual(preview(root, 'shot02')['attempts'], 0)
        self.assertFalse((root/'.progress.lock').exists())

    def test_legacy_check_no_forced_rebuild(self):
        root, _ = self.f.package()
        manifest = load_json(root/MANIFEST)
        manifest.pop('dispatch_version')
        shot = manifest['shots'][0]
        for key in ('prompt_sha256', 'task_sha256', 'request_sha256'):
            shot.pop(key)
        path = root/shot['prompt_path']
        path.write_text(path.read_text(encoding='utf-8').partition('\n')[2], encoding='utf-8')
        save_json(root/MANIFEST, manifest)
        self.assertTrue(validate(root)['ok'])
        self.assertIn('旧包无逐镜提交合约', str(validate(root)['warnings']))
        with self.assertRaises(ValueError):
            export_delivery(root, self.root/'unknown')

    def test_repair_from_confirmed_failure_only(self):
        plan = self.plan()
        plan['assets'].append(dict(plan['assets'][0], id='unused'))
        root, _ = self.f.package(plan)
        path, out = self.root/'adjusted.json', self.root/'repair'
        plan['shots'][0]['prompt'] = '仅重新安排{{ref:frame}}的收势。'
        save_json(path, plan)
        prior = record(root, 'shot01', 'running')
        record(root, 'shot01', 'submitted', task_id='test:failed', attempt_id=prior['attempt_id'])
        with self.assertRaises(ValueError):
            build(path, out, (root, 'shot01'))
        record(root, 'shot01', 'failed', note='已查证测试失败', attempt_id=prior['attempt_id'])
        before = (root/PROGRESS).read_bytes()
        fixture = self.root/'fixture.png'
        data = fixture.read_bytes()
        fixture.write_bytes(data + b'changed')
        with self.assertRaisesRegex(ValueError, '锁定角色卡内容'):
            build(path, self.root/'mismatch', (root, 'shot01'))
        fixture.write_bytes(data)
        self.assertTrue(build(path, out, (root, 'shot01'))['ok'])
        self.assertEqual((root/PROGRESS).read_bytes(), before)
        self.assertFalse((out/'assets/unused.png').exists())
        self.assertEqual(list(load_json(out/PROGRESS)['shots']), ['shot01'])
        self.assertEqual(preview(out, 'shot01')['action'], 'not_selected')
        set_scope(out, ['shot01'], reason='仅测试补镜')
        info = preview(out, 'shot01')
        self.assertEqual(info['action'], 'verify_retry')
        row = record(out, 'shot01', 'running', expect=info['claim_token'])
        self.assertEqual(row['attempts'], 2)
        self.assertEqual(len(row['previous_attempts']), 1)
        self.assertEqual(row['previous_attempts'][0]['task_id'], 'test:failed')
        self.assertNotEqual(row['request_sha256'], prior['request_sha256'])
        record(out, 'shot01', 'failed', note='二次失败', attempt_id=row['attempt_id'])
        with self.assertRaises(ValueError):
            build(path, self.root/'third', (out, 'shot01'))

    def test_review_is_not_resubmission(self):
        root, _ = self.f.package(self.plan(muse=True))
        # File signature stub only; no decodable video or real review.
        empty = self.root/'placeholder.bin'
        empty.write_bytes(b'\x00'*4 + b'ftyp' + b'\x00'*32)
        attempt = record(root, 'shot01', 'running', expect=preview(root, 'shot01')['claim_token'])
        key = attempt['attempt_id']
        record(root, 'shot01', 'needs_review', output=empty, attempt_id=key)
        self.assertEqual(preview(root, 'shot01')['action'], 'review')
        row = record(root, 'shot01', 'approved', note='测试状态机，非真实验收', attempt_id=key)
        self.assertEqual(preview(root, 'shot01')['action'], 'skip')
        with self.assertRaises(ValueError):
            record(root, 'shot01', 'running')
        with self.assertRaises(ValueError):
            export_delivery(root, self.root/'again', ['shot01'])
        (root/row['output']).write_bytes(b'')
        self.assertFalse(validate(root)['ok'])
        self.assertEqual(preview(root, 'shot02')['action'], 'verify_first')

    def test_windows_busy_file_only_retries_replace(self):
        root, _ = self.f.package(self.plan())
        busy = PermissionError('simulated Windows sharing violation')
        busy.winerror = 32
        original = Path.replace
        calls = []

        def replace(temp, dest):
            calls.append(temp)
            if len(calls) == 1:
                raise busy
            return original(temp, dest)

        with patch.object(Path, 'replace', replace), patch('handoff_core.time.sleep'):
            row = record(root, 'shot01', 'running')
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], calls[1])
        self.assertEqual(row['attempts'], 1)
        before = (root/PROGRESS).read_bytes()
        with patch.object(Path, 'replace', side_effect=busy), patch('handoff_core.time.sleep'):
            with self.assertRaises(PermissionError):
                record(root, 'shot01', 'failed', note='模拟持续占用')
        self.assertEqual((root/PROGRESS).read_bytes(), before)
        self.assertFalse(list(root.glob('*.writing')))
        self.assertFalse((root/'.progress.lock').exists())


if __name__ == '__main__':
    unittest.main()
