"""Read-only media analysis; optional guarded attachment to a needs_review record."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess

from handoff_core import (MANIFEST, PROGRESS, load_json, save_json, digest, relative_file,
                          exclusive_progress, validate)


def ffmpeg_exe():
    exe = shutil.which('ffmpeg')
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError, OSError):
        return None


def read_stream(path, seconds, video):
    """Align decoded streams to the container clock. Only local input, no output files."""
    import numpy as np
    from review_signals import FPS, RATE
    exe = ffmpeg_exe()
    if not exe:
        raise FileNotFoundError('FFmpeg')
    args = [exe, '-nostdin', '-v', 'error', '-protocol_whitelist', 'file,pipe',
            '-format_whitelist', 'mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,wav,mp3,aac',
            '-threads', '2', '-filter_threads', '1', '-i', str(path), '-t', str(seconds)]
    if video:
        args += ['-map', '0:v:0', '-vf',
                 f'fps={FPS}:start_time=0,scale=384:384:force_original_aspect_ratio=decrease',
                 '-pix_fmt', 'gray', '-c:v', 'pgm', '-f', 'image2pipe']
    else:
        args += ['-map', '0:a:0', '-af', f'aresample={RATE}:first_pts=0', '-ac', '1', '-f', 's16le']
    proc = subprocess.run([*args, 'pipe:1'], capture_output=True, timeout=40, check=False)
    if proc.returncode or not proc.stdout:
        return None
    if not video:
        return np.frombuffer(proc.stdout, dtype='<i2').astype('float32') / 32768
    return parse_frames(proc.stdout)


def parse_frames(data):
    import numpy as np
    header = re.compile(rb'P5\s+(\d+)\s+(\d+)\s+255\s')
    frames, pos = [], 0
    while pos < len(data):
        match = header.match(data, pos)
        if not match:
            raise ValueError('invalid frame header')
        w, h = map(int, match.groups())
        if not 0 < w <= 384 or not 0 < h <= 384:
            raise ValueError('invalid frame size')
        frames.append(np.frombuffer(data, dtype='uint8', count=w*h, offset=match.end()).reshape(h, w))
        pos = match.end() + w*h
    return frames


def identities(shot, assets):
    # An image_start may keep a non-submitted identity card for local review.
    return {b['slot']: assets[b['asset_id']] for b in shot['bindings']
            if b['role'] == 'identity' and b['asset_id'] in assets}


def prior_for(slot, sha, shot, manifest, rows, assets, checks):
    for s in sorted(manifest['shots'], key=lambda x: x['order'], reverse=True):
        sid = s['id']
        if s['order'] >= shot['order'] or rows[sid]['status'] != 'approved' or checks['shots'][sid]:
            continue
        if identities(s, assets).get(slot, {}).get('sha256') == sha:
            return s
    return None


def seconds(shot):
    return min(30., float(shot.get('generation_duration', shot['duration'])))


def inspect_roles(root, shot, frames, manifest, rows, assets, checks):
    from review_signals import samples, continuity, unknown
    cards = identities(shot, assets)
    if not cards:
        return {'status': 'not_applicable' if not any(b['role'] == 'start_frame' for b in shot['bindings'])
                else 'limited', 'reason': '没有独立角色参考卡；不将场景或整张首帧当身份'}
    try:
        import cv2
        import numpy as np
        current = samples(shot, frames)
    except (ImportError, AttributeError, OSError):
        return unknown('缺 OpenCV/SIFT，改用宿主逐帧看图')
    roles, cache = {}, {}
    for slot, asset in cards.items():
        path = relative_file(root, asset['path'])
        if asset.get('status') != 'approved' or not path.is_file() or digest(path) != asset.get('sha256'):
            roles[slot] = unknown('角色卡未确认或文件改变')
            continue
        card = cv2.imdecode(np.fromfile(path, dtype='uint8'), cv2.IMREAD_GRAYSCALE)
        if card is None:
            roles[slot] = unknown('角色卡无法解码')
            continue
        prior = prior_for(slot, asset['sha256'], shot, manifest, rows, assets, checks)
        key = prior['id'] if prior else None
        if key and key not in cache:
            video = relative_file(root, rows[key]['output'])
            baseline = read_stream(video, seconds(prior), True)
            cache[key] = samples(prior, baseline) if baseline is not None else []
        roles[slot] = continuity(card, current, cache.get(key), key)
        if key:
            roles[slot]['prior_sha256'] = rows[key]['output_sha256']
        roles[slot]['card_sha256'] = asset['sha256']
    states = {r['status'] for r in roles.values()}
    status = 'attention' if 'attention' in states else 'supported' if states == {'supported'} else 'limited'
    return {'status': status, 'roles': roles, 'method': 'SIFT + RANSAC，局部外观证据，非身份识别'}


def highlights(report):
    """Short, actionable notes for the receiving Agent, not auto-approval."""
    notes = []
    if report.get('coverage_warning'):
        notes.append(report['coverage_warning'])
    look = report['continuity']
    if look.get('reason'):
        notes.append(look['reason'])
    for slot, role in look.get('roles', {}).items():
        if role.get('reason'):
            notes.append(slot + '：' + role['reason'])
            continue
        if not role['prior_anchored']:
            notes.append(slot + '：无有效已验收前镜锚点，仅对照角色卡')
        if role['inspect_at_s']:
            times = '、'.join(str(t) for t in role['inspect_at_s'])
            notes.append(f'{slot}：{times} 秒处外观证据弱，复核遮挡、服装和串位')
    sync = report['sync']
    if sync.get('reason'):
        notes.append(sync['reason'])
    measurements = []
    if 'audio_track' in sync:
        measurements.append(('输出音轨相对切片', sync['audio_track']))
    for name, item in sync.get('mouth_or_motion', {}).items():
        subject = '全帧动作（非口型）' if item['proxy'] == 'whole_frame' else name+'口部动作'
        clock = '参考切片' if sync['motion_clock'] == 'reference_clip' else '输出声音'
        measurements.append((subject + '相对' + clock, item))
    for name, item in sync.get('word_windows', {}).items():
        measurements.append((('全帧' if name == 'whole_frame' else name+'口部')+'动作相对演唱窗', item))
    for label, item in measurements:
        if item['status'] == 'unknown':
            notes.append(label + '：' + item['reason'])
        elif 'offset_ms' in item:
            delta = item['offset_ms']
            direction = '晚' if delta > 0 else '早' if delta < 0 else ''
            notes.append(f'{label}：约{direction}{abs(delta)} ms，采样步长 {item["step_ms"]} ms')
    return notes


def analyze(root, sid, mouths=None):
    root = Path(root).resolve()
    checks = validate(root)
    if checks['errors'] or sid not in checks['shots'] or checks['shots'][sid]:
        raise ValueError('本镜资料或输出校验未通过')
    manifest = load_json(root/MANIFEST)
    rows = load_json(root/PROGRESS)['shots']
    row = rows[sid]
    if row['status'] not in ('needs_review', 'approved'):
        raise ValueError('仅检查已登记的待验收或已验收输出')
    shot = next(s for s in manifest['shots'] if s['id'] == sid)
    profile = manifest['project'].get('execution_profile')
    assets = {a['id']: a for a in manifest['assets']}
    path = relative_file(root, row['output'])
    if digest(path) != row['output_sha256']:
        raise ValueError('输出在检查前发生变化')
    report = dict(schema='rap-review/1', status='limited', shot=sid, attempt_id=row.get('attempt_id'),
                  output_sha256=row['output_sha256'], note='仅为自动筛查，必须实看实听，不自动通过或重投')
    try:
        from review_signals import FPS, synchrony, unknown
        frames = read_stream(path, seconds(shot), True)
    except (ImportError, OSError, subprocess.TimeoutExpired, ValueError):
        frames = None
    if frames is None or len(frames) == 0:
        return dict(report, status='unavailable', reason='缺 NumPy/FFmpeg、超时或没有可解码视频帧；请用宿主复核')
    report['sampled_seconds'] = len(frames)/FPS
    if len(frames)/FPS + 1/FPS < shot.get('content_offset', 0) + shot['duration']:
        report['coverage_warning'] = '采样未覆盖保留区间（输出过短或超过 30 秒筛查上限）'
    try:
        report['continuity'] = inspect_roles(root, shot, frames, manifest, rows, assets, checks)
    except Exception as exc:
        # Optional native decoders use their own exception types. Isolate the two checks.
        report['continuity'] = unknown('外观筛查不可用：' + type(exc).__name__)
    try:
        source, actual = None, None
        if shot['audio_requirement'] != 'no_audio' and profile in ('muse_timeline', 'audio_reference'):
            clips = [assets[b['asset_id']] for b in shot['bindings'] if b['role'] == 'audio_clip'
                     and (profile == 'muse_timeline' or b['send_to_generator'])]
            if len(clips) == 1:
                clip = relative_file(root, clips[0]['path'])
                if clips[0]['status'] == 'approved' and digest(clip) == clips[0]['sha256']:
                    source = read_stream(clip, seconds(shot), False)
            if profile == 'audio_reference':
                actual = read_stream(path, seconds(shot), False)
        report['sync'] = synchrony(shot, profile, frames, source, actual, mouths)
    except Exception as exc:
        report['sync'] = unknown('同步筛查不可用：' + type(exc).__name__)
    states = {report['sync']['status'], report['continuity']['status']}
    if 'attention' in states:
        report['status'] = 'attention'
    elif not report.get('coverage_warning') and states <= {'supported', 'measured', 'not_applicable'}:
        report['status'] = 'no_alert' if states != {'not_applicable'} else 'not_applicable'
    report['highlights'] = highlights(report)
    return report


@exclusive_progress
def attach(root, report):
    """Commit only to the same still-pending output. Never overwrite an approval."""
    path = Path(root)/PROGRESS
    progress = load_json(path)
    row = progress['shots'][report['shot']]
    if (row['status'] != 'needs_review' or row.get('attempt_id') != report['attempt_id']
            or row['output_sha256'] != report['output_sha256']
            or digest(relative_file(root, row['output'])) != row['output_sha256']):
        raise ValueError('当前输出或状态已经变化，放弃过期报告')
    row['auto_review'] = report
    save_json(path, progress)
    return row


if __name__ == '__main__':
    p = argparse.ArgumentParser(description='本地复核现有输出；默认只读，不提交或自动验收')
    p.add_argument('package')
    p.add_argument('shot')
    p.add_argument('--mouths', help='可选：Agent 已核实的演唱者口部区域轨迹 JSON')
    p.add_argument('--attach', action='store_true', help='只更新对应待验收镜头的筛查报告')
    args = p.parse_args()
    try:
        result = analyze(args.package, args.shot, load_json(args.mouths) if args.mouths else None)
        if args.attach:
            attach(args.package, result)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (KeyError, ValueError, OSError, TypeError) as exc:
        p.exit(2, str(exc) + '\n')
