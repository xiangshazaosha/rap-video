"""Contract tests only; temporary fixtures are not production media."""
from pathlib import Path
import base64
import copy
import json
import tempfile
import unittest
import wave
from build_handoff import build
from handoff_core import validate, save_json, load_json, MANIFEST, PROGRESS
from record_progress import record
from select_shots import set_scope, list_shots


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='rap-contract-test-')
        self.root = Path(self.temp.name)
        image = self.root / 'fixture.png'
        image.write_bytes(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jM2kAAAAASUVORK5CYII='))
        audio = self.root / 'fixture.wav'
        with wave.open(str(audio),'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b'\0\0'*16000)
        self.plan = {
            'schema_version':'rap-handoff/1',
            'project':{'id':'fixture','title':'仅用于测试','theme':'测试','audience':'测试','aspect_ratio':'16:9'},
            'assets':[
                {'id':'frame','name':'临时测试首帧','kind':'image','status':'approved','source':str(image)},
                {'id':'audio','name':'临时静音测试片段','kind':'audio','status':'approved','source':str(audio)},
            ],
            'shots':[{
                'id':'shot01','name':'临时测试镜头','order':1,'selected':True,'duration':1,'generation_duration':1,
                'source_range':{'start':0,'end':1},'timing_verified':True,
                'lyrics':[],'lyrics_verified':True,'frame_reviewed':True,
                'frame_review_note':'仅用于验证文件合约，不表示生产画面已验收',
                'input_mode':'image_start','audio_requirement':'exact_song_lipsync',
                'director_reference':'临时测试设计',
                'camera_plan':{'start_view':'测试中景','movement':'测试轻推','performance':'测试动作','emotion':'测试情绪'},
                'bindings':[
                    {'slot':'起始画面','role':'start_frame','asset_id':'frame','required':True,'send_to_generator':True},
                    {'slot':'本段音频','role':'audio_clip','asset_id':'audio','required':True,'send_to_generator':True},
                ],
                'prompt':'测试起始画面为{{asset:frame}}，音频为{{asset:audio}}。保持中景，轻微推进。',
            }],
        }
        self.count = 0

    def tearDown(self):
        self.temp.cleanup()

    def package(self, plan=None):
        self.count += 1
        plan_path = self.root / f'plan{self.count}.json'
        save_json(plan_path, plan or self.plan)
        output = self.root / f'package{self.count}'
        result=build(plan_path, output)
        set_scope(output,all_shots=True,reason='临时测试范围，不是实际用户项目')
        return output,result

    def test_complete_and_relocated(self):
        output, result = self.package()
        self.assertTrue(result['ok'],result)
        self.assertFalse(result['generation_capabilities_verified'])
        moved = self.root / 'moved-package'
        output.rename(moved)
        self.assertTrue(validate(moved)['ok'])
        prompt = next(moved.glob('shots/*/视频生成提示词.txt')).read_text(encoding='utf-8')
        self.assertNotIn('{{',prompt)
        self.assertNotIn(str(self.root),prompt)

    def test_ascii_asset_paths_preserve_chinese_source(self):
        source = self.root / '中文人物 原图.png'
        source.write_bytes((self.root / 'fixture.png').read_bytes())
        plan = copy.deepcopy(self.plan)
        plan['assets'][0]['source'] = str(source)
        output, result = self.package(plan)
        manifest = load_json(output / MANIFEST)
        asset = next(a for a in manifest['assets'] if a['kind'] == 'image')
        self.assertTrue(asset['path'].isascii())
        self.assertEqual(asset['path'], 'assets/frame.png')
        self.assertEqual(source.read_bytes(), (output / asset['path']).read_bytes())
        self.assertTrue(source.exists())
        self.assertTrue(all(p.relative_to(output).as_posix().isascii() for p in output.rglob('*') if p.is_dir()))

    def test_missing_file_blocks(self):
        plan = copy.deepcopy(self.plan)
        plan['assets'][0]['source'] = str(self.root / 'absent.png')
        _, result = self.package(plan)
        self.assertFalse(result['ok'])
        self.assertEqual(result['blocked_shots'],1)

    def test_draft_is_not_confirmation(self):
        plan = copy.deepcopy(self.plan); plan['assets'][0]['status']='draft'
        _, result = self.package(plan)
        self.assertFalse(result['ok'])

    def test_unfilled_prompt_and_absolute_path(self):
        for prompt in ['让<人物>做<收束动作>。','使用【当前起始图】。', '使用C:/old-project/hero.png。']:
            plan = copy.deepcopy(self.plan); plan['shots'][0]['prompt']=prompt
            _, result = self.package(plan)
            self.assertFalse(result['ok'],prompt)

    def test_audio_duration_and_timing(self):
        plan = copy.deepcopy(self.plan)
        plan['shots'][0]['duration']=2; plan['shots'][0]['source_range']['end']=2
        _, result = self.package(plan)
        self.assertFalse(result['ok'])
        plan = copy.deepcopy(self.plan); plan['shots'][0]['timing_verified']=False
        _, result = self.package(plan)
        self.assertFalse(result['ok'])

    def test_frame_view_review_required(self):
        plan = copy.deepcopy(self.plan); plan['shots'][0]['frame_reviewed']=False
        _, result = self.package(plan)
        self.assertFalse(result['ok'])

    def test_tampering_and_path_escape(self):
        output,_ = self.package()
        m=load_json(output/MANIFEST)
        asset=output/m['assets'][0]['path'];asset.write_bytes(asset.read_bytes()+b'altered')
        self.assertFalse(validate(output)['ok'])
        m['assets'][0]['path']='../fixture.png';save_json(output/MANIFEST,m)
        self.assertFalse(validate(output)['ok'])

    def test_director_stages_and_original_reference(self):
        plan=copy.deepcopy(self.plan)
        plan['shots'][0]['original_prompt']='原文<人物>先下降再穿行，最后到特写；它只作参考。'
        plan['shots'][0]['camera_plan']['stages']=[{'start':0,'end':0.4,'movement':'下降'},{'start':0.4,'end':1,'movement':'穿行到近景'}]
        output,result=self.package(plan)
        self.assertTrue(result['ok'])
        original=next(output.glob('shots/*/原导演参考_不直接执行.txt')).read_text(encoding='utf-8')
        self.assertEqual(original,plan['shots'][0]['original_prompt'])
        plan['shots'][0]['camera_plan']['stages'][1]['end']=2
        _,result=self.package(plan)
        self.assertFalse(result['ok'])

    def test_alternatives_not_scheduled(self):
        plan=copy.deepcopy(self.plan)
        alternate=copy.deepcopy(plan['shots'][0]);alternate.update(id='alternate',order=2,selected=False)
        plan['shots'].append(alternate)
        output,result=self.package(plan)
        self.assertTrue(result['ok'])
        self.assertEqual(len(load_json(output/MANIFEST)['shots']),1)

    def test_progress_and_retry_limit(self):
        output,_=self.package()
        record(output,'shot01','running')
        record(output,'shot01','failed',note='测试首次失败')
        record(output,'shot01','running')
        record(output,'shot01','failed',note='测试第二次失败')
        with self.assertRaises(ValueError):record(output,'shot01','running')
        record(output,'shot01','blocked',note='已达到重试停止条件')
        self.assertEqual(load_json(output/PROGRESS)['shots']['shot01']['status'],'blocked')

    def test_cannot_record_image_as_video(self):
        output,_=self.package();record(output,'shot01','running')
        with self.assertRaises(ValueError):record(output,'shot01','needs_review',self.root/'fixture.png')
        with self.assertRaises(ValueError):record(output,'shot01','approved',note='不能跳过真实输出')

    def test_no_overwrite(self):
        output,_=self.package()
        with self.assertRaises(ValueError):build(self.root/'plan1.json',output)

    def test_archived_media_is_not_submitted(self):
        for index in [0,1]:
            plan=copy.deepcopy(self.plan)
            plan['shots'][0]['bindings'][index]['send_to_generator']=False
            _,result=self.package(plan)
            self.assertFalse(result['ok'])

    def test_receiver_copy_and_multi_reference(self):
        plan=copy.deepcopy(self.plan)
        shot=plan['shots'][0];shot['input_mode']='multi_reference'
        shot['bindings'][0]['role']='identity'
        shot['bindings'].append({'slot':'场景','asset_id':'frame','role':'scene','required':True,'send_to_generator':True})
        output,result=self.package(plan)
        self.assertTrue(result['ok'],result)
        import importlib.util
        receiver=Path(__file__).resolve().parents[2]/'rap-video/scripts/handoff_core.py'
        if receiver.exists():
            spec=importlib.util.spec_from_file_location('receiver_contract_test',receiver)
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            self.assertEqual(module.validate(output),validate(output))

    def test_malformed_manifest_fails_cleanly(self):
        output,_=self.package()
        save_json(output/MANIFEST,['not-a-project-object'])
        self.assertFalse(validate(output)['ok'])

    def test_battle_scene_only_and_identity_counts(self):
        plan=copy.deepcopy(self.plan)
        plan['project']['performance_mode']='battle'
        shot=plan['shots'][0]
        shot.update(input_mode='multi_reference', required_reference_roles=['scene'], reference_requirements=[{'role':'scene','min_count':1}])
        shot['bindings'][0]['role']='scene'
        _,result=self.package(plan)
        self.assertTrue(result['ok'],result)
        shot['required_reference_roles']=['identity','scene']
        shot['reference_requirements'].append({'role':'identity','min_count':2})
        # One sheet submitted twice is still one identity, not two opponents.
        for slot in ['主唱','对手']:
            shot['bindings'].append({'slot':slot,'role':'identity','asset_id':'frame','required':True,'send_to_generator':True})
        _,result=self.package(plan)
        self.assertFalse(result['ok'])

    def test_unheard_song_is_not_approved(self):
        plan=copy.deepcopy(self.plan)
        plan['shots'][0]['lyrics_audio_verified']=False
        _,result=self.package(plan)
        self.assertFalse(result['ok'])

    def test_only_selected_shots_run_and_can_resume(self):
        plan=copy.deepcopy(self.plan)
        for sid,order in [('shot02',2),('shot03',3)]:
            s=copy.deepcopy(plan['shots'][0]);s.update(id=sid,order=order,name=sid)
            plan['shots'].append(s)
        output,_=self.package(plan)
        set_scope(output,['shot01','shot03'],reason='测试只选第1、3镜')
        rows=list_shots(output)
        self.assertEqual([r['id'] for r in rows if r['selected_this_run']],['shot01','shot03'])
        with self.assertRaises(ValueError):record(output,'shot02','running')
        self.assertEqual(load_json(output/PROGRESS)['shots']['shot02']['status'],'pending')
        record(output,'shot01','running')
        record(output,'shot01','failed',note='测试失败，不会隐式完成其他镜头')
        set_scope(output,['shot02'],reason='用户后来只补做第2镜')
        record(output,'shot02','running')
        self.assertEqual(load_json(output/PROGRESS)['shots']['shot01']['status'],'failed')
        self.assertEqual(load_json(output/PROGRESS)['shots']['shot03']['status'],'pending')

    def test_invalid_scope_does_not_change_existing_selection(self):
        output,_=self.package()
        old=load_json(output/PROGRESS)
        with self.assertRaises(ValueError):set_scope(output,['absent'],reason='测试无效镜头')
        self.assertEqual(old,load_json(output/PROGRESS))

    def test_unconfirmed_scope_does_not_start_entire_film(self):
        output,_=self.package()
        progress=load_json(output/PROGRESS)
        progress['execution_scope']={'mode':'unconfirmed','shot_ids':[],'reason':'待用户选范围'}
        save_json(output/PROGRESS,progress)
        self.assertTrue(validate(output)['ok'])
        with self.assertRaises(ValueError):record(output,'shot01','running')



    def muse_plan(self):
        p=copy.deepcopy(self.plan)
        p['project'].update(execution_profile='muse_timeline',accept_approximate_timing=True,execution_profile_authorization='测试：用户选择文字指导表演与后配原歌')
        s=p['shots'][0]
        s.update(audio_requirement='timed_performance',allow_postdub=True,lipsync_target='approximate_unverified',timing_policy='candidate_visual',timing_verified=False,lyrics_audio_verified=False)
        s['bindings'][1]['send_to_generator']=False
        return p

    def test_muse_visual_candidate_not_falsely_verified(self):
        p=self.muse_plan();o,r=self.package(p)
        self.assertTrue(r['ok'],r);self.assertTrue(r['warnings'])
        s=load_json(o/MANIFEST)['shots'][0]
        self.assertFalse(s['timing_verified']);self.assertFalse(s['lyrics_audio_verified'])

    def test_muse_cannot_send_audio_or_claim_exact_sync(self):
        p=self.muse_plan();p['shots'][0]['bindings'][1]['send_to_generator']=True
        self.assertFalse(self.package(p)[1]['ok'])
        p=self.muse_plan();p['shots'][0]['audio_requirement']='exact_song_lipsync'
        self.assertFalse(self.package(p)[1]['ok'])

    def test_muse_requires_choice_and_preserves_asset_checks(self):
        for k in ['execution_profile_authorization','accept_approximate_timing']:
            p=self.muse_plan();p['project'].pop(k)
            self.assertFalse(self.package(p)[1]['ok'])
        p=self.muse_plan();p['assets'][1]['source']=str(self.root/'missing.wav')
        self.assertFalse(self.package(p)[1]['ok'])

    def test_audio_reference_cannot_inherit_muse_exception(self):
        p=self.muse_plan();p['project']['execution_profile']='audio_reference'
        self.assertFalse(self.package(p)[1]['ok'])
        s=p['shots'][0];s.update(timing_verified=True,lyrics_audio_verified=True)
        s['bindings'][1]['send_to_generator']=True
        self.assertTrue(self.package(p)[1]['ok'])
        s.pop('lyrics_audio_verified')
        self.assertFalse(self.package(p)[1]['ok'])

    def test_invalid_execution_profile(self):
        p=self.muse_plan();p['project']['execution_profile']='unknown'
        self.assertFalse(self.package(p)[1]['ok'])


if __name__=='__main__':
    unittest.main(verbosity=2)
