"""Synthetic timing and PCM fixtures only; no media generation or ASR."""
import copy, unittest, wave
from pathlib import Path
import test_handoff
from handoff_core import load_json,save_json,validate,MANIFEST
from cut_integer_audio import cut

class WordTimingTests(unittest.TestCase):
    def setUp(self):
        self.f=test_handoff.HandoffTests(); self.f.setUp()
        self.plan=copy.deepcopy(self.f.plan)
        self.plan['project']['prompt_timing_contract']='word-timeline/1'
        self.shot=self.plan['shots'][0]; self.shot['lyrics']=['你好']
        self.shot['word_timeline']=[{'id':'t1','text':'你','start':0.1,'end':0.3,'performer':'英短','origin':'transcript','source_ref':'synthetic-fixture/1'},{'id':'t2','text':'好','start':0.3,'end':0.5,'performer':'英短','origin':'transcript','source_ref':'synthetic-fixture/2'}]
    def tearDown(self): self.f.tearDown()
    def test_export_and_tamper(self):
        out,r=self.f.package(self.plan); self.assertTrue(r['ok'],r)
        m=load_json(out/MANIFEST); p=out/m['shots'][0]['prompt_path']
        text=p.read_text(encoding='utf-8'); self.assertIn('你 [0.100000–0.300000]',text)
        p.write_text(text.replace('你 [0.100000–0.300000]','你 [0.200000–0.300000]'),encoding='utf-8')
        self.assertFalse(validate(out)['ok'])
    def test_missing_and_invalid_tokens(self):
        for mutation in ['missing','null','zero','overlap','role','source']:
            plan=copy.deepcopy(self.plan); t=plan['shots'][0]['word_timeline']
            if mutation=='missing': t.pop()
            elif mutation=='null': t[0]['start']=None
            elif mutation=='zero': t[0]['end']=t[0]['start']
            elif mutation=='overlap': t[1]['start']=0.2
            elif mutation=='role': t[0]['performer']=''
            else: t[0]['source_ref']=''
            self.assertFalse(self.f.package(plan)[1]['ok'],mutation)
    def adlib(self):
        self.shot['word_timeline'].append({'id':'a1','text':'耶','start':0.7,'end':0.9,'performer':'二哈','origin':'adlib','source_ref':'synthetic-arrangement/1'})
        self.shot.update(adlib_authorized=True,adlib_authorization_note='临时测试许可',interludes=[{'start':0.6,'end':1,'verified':True,'evidence':'synthetic-fixture-only'}])
    def test_adlib_audio_and_window(self):
        self.adlib(); self.plan['project']['execution_profile']='audio_reference'
        self.assertFalse(self.f.package(self.plan)[1]['ok'])
        self.shot['adlib_audio_verified']=True; self.shot['lyrics_audio_verified']=True
        self.assertTrue(self.f.package(self.plan)[1]['ok'])
        self.shot['word_timeline'][-1]['start']=0.4
        self.assertFalse(self.f.package(self.plan)[1]['ok'])
    def test_cut_is_exact_and_preserves_samples(self):
        src=self.f.root/'fixture.wav'; dst=self.f.root/'cut.wav'
        with wave.open(str(src),'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b'\x01\x02'*16000)
        m=cut(src,dst,0.125,0.875,1,0.125)
        with wave.open(str(dst),'rb') as w:
            self.assertEqual(w.getnframes(),16000); data=w.readframes(16000)
        self.assertEqual(data[4000:28000],b'\x01\x02'*12000)
        self.assertEqual(m['pad_tail'],0.125)
        with self.assertRaises(ValueError): cut(src,self.f.root/'bad.wav',0,1,0)
    def test_integer_audio_mapping(self):
        self.shot.update(duration=0.75,source_range={'start':0,'end':0.75},generation_duration=1,content_offset=0.125,pad_tail=0.125)
        # Unshifted 0.100s first syllable starts 25ms before the cut.
        errors = self.f.package(self.plan)[1]['shots']['shot01']
        self.assertIn('原词落入裁掉的首尾余量：t1', errors)
        for token in self.shot['word_timeline']:
            token['start'] += self.shot['content_offset']
            token['end'] += self.shot['content_offset']
        self.assertTrue(self.f.package(self.plan)[1]['ok'])
        self.shot['word_timeline'][-1]['end'] = 0.876
        self.assertIn('原词落入裁掉的首尾余量：t2', self.f.package(self.plan)[1]['shots']['shot01'])
        self.shot['word_timeline'][-1]['end'] = 0.875
        self.assertTrue(self.f.package(self.plan)[1]['ok'])
        self.shot['generation_duration']=1.1
        self.assertFalse(self.f.package(self.plan)[1]['ok'])
    def test_wrong_actual_audio_length(self):
        self.shot.update(generation_duration=2,pad_tail=1)
        self.assertFalse(self.f.package(self.plan)[1]['ok'])
    def test_adlib_not_in_padding(self):
        self.adlib(); self.shot.update(duration=0.6,source_range={'start':0,'end':0.6},generation_duration=1,pad_tail=0.4,adlib_audio_verified=True)
        self.assertFalse(self.f.package(self.plan)[1]['ok'])
    def test_new_build_enforces_contract_by_default(self):
        del self.plan['project']['prompt_timing_contract']
        del self.shot['word_timeline']
        self.assertFalse(self.f.package(self.plan)[1]['ok'])
    def test_contract_required(self):
        del self.shot['word_timeline']; self.assertFalse(self.f.package(self.plan)[1]['ok'])

if __name__=='__main__': unittest.main()
