"""Numeric arrays, silent WAV and a signature stub. No video encoder or service."""
import copy
import unittest
from unittest.mock import patch

import auto_review
import test_handoff
from record_progress import record
from select_shots import preview

try:
    import numpy as np
    import review_signals as signals
except ImportError:
    np = None
try:
    import cv2
except ImportError:
    cv2 = None


def shift(x, n):
    shifted = np.roll(x, n)
    if n < 0:
        shifted[n:] = 0
    else:
        shifted[:n] = 0
    return shifted


@unittest.skipUnless(np is not None, 'NumPy not installed')
class SignalTests(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(101)
        self.activity = self.rng.integers(0, 2, 150)
        self.source = self.activity.repeat(signals.RATE//signals.FPS).astype(float)
        self.shot = dict(duration=6, content_offset=0, audio_requirement='timed_performance',
                         timing_verified=True, word_timeline=[
                             {'performer':'A', 'start': i/25, 'end': (i+1)/25}
                             for i, value in enumerate(self.activity) if value])

    def tiles(self, offset):
        # Absolute differences in the left tile have a known delay.
        x = np.bitwise_xor.accumulate(shift(self.activity, offset))*200
        tiles = np.zeros((len(x), 16, 32), dtype='uint8')
        tiles[:, :, :16] = x[:, None, None]
        return tiles

    def test_lag_signs_and_ambiguity(self):
        x = self.rng.normal(size=500)
        for k in (-31, 0, 15):
            result = signals.lag(x, shift(x, k), 100)
            self.assertEqual(result['offset_ms'], 10*k)
            self.assertEqual(result['status'], 'attention' if k else 'measured')
        for v in (np.zeros(200), np.tile([0.,1.], 100), x[:70]):
            self.assertEqual(signals.lag(v, v, 100)['status'], 'unknown')
        self.assertEqual(signals.lag(x, self.rng.normal(size=500), 100)['status'], 'unknown')

    def test_audio_track_is_not_visual_delay(self):
        # Audio late by 80ms vs original. Visual late by 160ms vs emitted audio.
        actual = shift(self.source, 1280)
        r = signals.synchrony(self.shot, 'audio_reference', self.tiles(6), self.source, actual)
        self.assertEqual(r['audio_track']['offset_ms'], 80)
        self.assertEqual(r['mouth_or_motion']['whole_frame']['offset_ms'], 160)
        self.assertEqual(r['word_windows']['whole_frame']['offset_ms'], 240)
        self.assertEqual(r['status'], 'attention')
        notes = auto_review.highlights({'sync':r, 'continuity':{}})
        self.assertIn('晚80 ms', notes[0])
        self.assertIn('非口型', notes[1])
        self.assertIn('晚160 ms', notes[1])

    @unittest.skipUnless(cv2, 'OpenCV not installed')
    def test_muse_ignores_generated_audio_and_checks_mouth_region(self):
        tiles = self.tiles(-4)
        tiles[:, :, 16:] = self.rng.integers(0, 255, (150,16,16))
        r = signals.synchrony(self.shot, 'muse_timeline', tiles, self.source, np.zeros_like(self.source),
                              {'A': [[0,0,0,.5,1], [6,0,0,.5,1]]})
        self.assertEqual(r['audio_track']['status'], 'not_applicable')
        self.assertEqual(r['mouth_or_motion']['A']['offset_ms'], -160)
        self.assertEqual(r['word_windows']['A']['offset_ms'], -160)

    def test_pad_and_missing_output(self):
        self.shot.update(content_offset=1, duration=4)
        actual = self.source.copy()
        actual[:16000] = 0
        actual[-16000:] = 0
        r = signals.synchrony(self.shot, 'audio_reference', self.tiles(0), self.source, actual)
        self.assertEqual(r['audio_track']['offset_ms'], 0)
        r = signals.synchrony(self.shot, 'audio_reference', self.tiles(0), self.source, None)
        self.assertEqual(r['audio_track']['status'], 'unknown')
        self.assertNotIn('offset_ms', r['mouth_or_motion']['whole_frame'])
        self.shot['audio_requirement'] = 'no_audio'
        self.assertEqual(signals.synchrony(self.shot, 'audio_reference', [], None, None)['status'], 'not_applicable')

    def test_decode_frame_pipe_without_video(self):
        image = b'P5\n3 2\n255\n' + bytes(range(6))
        frames = auto_review.parse_frames(image+image)
        self.assertEqual(len(frames), 2)
        self.assertEqual(frames[1].shape, (2,3))
        with self.assertRaises(ValueError):
            auto_review.parse_frames(image[:-1])

    @unittest.skipUnless(cv2 and hasattr(cv2, 'SIFT_create'), 'SIFT not installed')
    def test_two_shot_visual_anchor_and_drift(self):
        shape = (160, 160)
        card = self.rng.integers(0, 255, shape, dtype='uint8')
        old = signals.features(card)
        same = signals.features(np.roll(card, 4, axis=0))
        other = signals.features(self.rng.integers(0, 255, shape, dtype='uint8'))
        prior = [(1.,old)]
        ok = signals.continuity(card, [(t, same) for t in range(4)], prior, 's1')
        self.assertEqual(ok['status'], 'supported')
        drift = signals.continuity(card, [(t, other) for t in range(4)], prior, 's1')
        self.assertEqual(drift['status'], 'attention')
        self.assertEqual(drift['inspect_at_s'], [0,1,2,3])
        self.assertEqual(signals.continuity(card, [(1.,same)]*3)['status'], 'limited')


class ReviewFlowTests(unittest.TestCase):
    def setUp(self):
        self.f = test_handoff.HandoffTests()
        self.f.setUp()
        self.addCleanup(self.f.tearDown)
        self.empty = self.f.root/'stub.bin'
        self.empty.write_bytes(b'\0'*4 + b'ftyp' + b'\0'*32)

    @unittest.skipUnless(np is not None, 'NumPy not installed')
    def test_real_local_ffmpeg_reads_only_silence(self):
        if not auto_review.ffmpeg_exe():
            self.skipTest('No local FFmpeg')
        signal = auto_review.read_stream(self.f.root/'fixture.wav', 1, False)
        self.assertEqual(len(signal), 16000)
        self.assertEqual(float(np.max(np.abs(signal))), 0.)

    def test_unavailable_is_not_approval_and_stale_report_cannot_attach(self):
        root, _ = self.f.package()
        record(root, 'shot01', 'running')
        with patch('auto_review.read_stream', return_value=None):
            row = record(root, 'shot01', 'needs_review', self.empty)
        report = row['auto_review']
        self.assertEqual(report['status'], 'unavailable')
        self.assertEqual(preview(root, 'shot01')['action'], 'review')
        record(root, 'shot01', 'failed', note='模拟已核实失败')
        new = record(root, 'shot01', 'running')
        self.assertNotIn('auto_review', new)
        self.assertEqual(new['previous_attempts'][0]['auto_review'], report)
        with self.assertRaises(ValueError):
            auto_review.attach(root, report)

    @unittest.skipUnless(np is not None and cv2 and hasattr(cv2, 'SIFT_create'), 'NumPy/SIFT not installed')
    def test_approved_baseline_only_and_auto_attach(self):
        plan = self.f.muse_plan()
        first = plan['shots'][0]
        first.update(input_mode='multi_reference', required_reference_roles=['identity'])
        first['bindings'][0].update(role='identity', slot='A')
        plan['shots'].append(dict(copy.deepcopy(first), id='shot02', order=2))
        root, report = self.f.package(plan)
        self.assertTrue(report['ok'])
        tile = np.random.default_rng(1).integers(0, 255, (160,160), dtype='uint8')
        def fake(path, seconds, video):
            if not video:
                self.assertEqual(path.suffix, '.wav')
                return np.zeros(16000)
            return [tile]*25
        with patch('auto_review.read_stream', side_effect=fake), patch.object(cv2, 'imdecode', return_value=tile):
            for sid in ('shot01', 'shot02'):
                record(root, sid, 'running')
                record(root, sid, 'needs_review', self.empty)
            r = preview(root, 'shot02')['auto_review']['continuity']
            self.assertIsNone(r['roles']['A']['prior_shot'])
            record(root, 'shot01', 'approved', note='测试状态机，不代表实片验收')
            auto_review.attach(root, auto_review.analyze(root, 'shot02'))
            r = preview(root, 'shot02')['auto_review']['continuity']
            self.assertEqual(r['roles']['A']['prior_shot'], 'shot01')
            self.assertEqual(r['status'], 'supported')


if __name__ == '__main__':
    unittest.main()
