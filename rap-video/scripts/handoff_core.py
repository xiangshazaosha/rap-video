"""Portable preparation-to-execution handoff contract. Standard library only."""
from pathlib import Path, PurePosixPath
import hashlib
import json
import math
import re
import wave
from word_timing import CONTRACT, check as check_word_timing

SCHEMA = 'rap-handoff/1'
MANIFEST = '项目清单.json'
PROGRESS = '执行进度.json'
ASSET_STATES = {'approved', 'draft', 'missing'}
SHOT_STATES = {'pending', 'running', 'needs_review', 'approved', 'failed', 'blocked'}
ID = re.compile(r'^[A-Za-z0-9_-]{1,64}$')
SLOTS = re.compile(r'\{\{[^{}]+\}\}|<[^>\n]{1,80}>|【(?:占位|当前|本段|本项目|待填|待提供|实际)[^】]*】|\b(?:TODO|TBD|PLACEHOLDER)\b|_{3,}', re.I)


def load_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def save_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.writing')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    tmp.replace(path)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def relative_file(root, value):
    if not isinstance(value, str) or not value or '\\' in value:
        raise ValueError('包内路径须为非空的正斜杠相对路径')
    part = PurePosixPath(value)
    if part.is_absolute() or '..' in part.parts or ':' in value or value.startswith('//'):
        raise ValueError('包内路径不允许绝对路径、盘符或上级目录')
    root = Path(root).resolve()
    result = (root / value).resolve()
    if not result.is_relative_to(root):
        raise ValueError('包内引用越出了交接包')
    return result


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def clock(seconds):
    return f'{int(seconds // 60):02d}:{seconds % 60:06.3f}'


def media_check(path, kind):
    errors = []
    if not path.is_file() or path.stat().st_size == 0:
        return ['文件不存在或为空']
    with path.open('rb') as stream:
        head = stream.read(32)
    if kind == 'image':
        valid = head.startswith(b'\x89PNG\r\n\x1a\n') or head.startswith(b'\xff\xd8\xff') or (head.startswith(b'RIFF') and head[8:12] == b'WEBP')
        if not valid:
            errors.append('图片不是可识别的PNG/JPEG/WebP文件；不能用同名空文件代替')
    elif kind == 'audio':
        if path.suffix.lower() == '.wav':
            try:
                with wave.open(str(path), 'rb') as w:
                    if w.getnframes() <= 0 or w.getframerate() <= 0:
                        errors.append('WAV没有有效音频采样')
            except (wave.Error, EOFError):
                errors.append('WAV文件格式损坏或此校验器不支持；请转为PCM WAV')
        elif not (head.startswith(b'ID3') or (len(head) >= 2 and head[0] == 255 and head[1] & 224 == 224) or (len(head) >= 12 and head[4:8] == b'ftyp')):
            errors.append('音频文件头不可识别；建议使用PCM WAV或已验证的MP3/M4A')
    elif kind != 'document':
        errors.append('素材kind须为image/audio/document')
    return errors


def _validate_impl(root, inspect_progress=True):
    root = Path(root).resolve()
    errors, warnings = [], []
    shot_errors = {}
    try:
        m = load_json(root / MANIFEST)
    except (OSError, ValueError) as exc:
        return {'ok': False, 'errors': ['无法读取项目清单：' + str(exc)], 'warnings': [], 'shots': {}, 'generation_capabilities_verified': False}
    if m.get('schema_version') != SCHEMA:
        errors.append('不支持的schema_version')
    project = m.get('project', {})
    profile = project.get('execution_profile')
    if profile is None:
        warnings.append('旧包未记录execution_profile；保留原门槛，执行前确认声音路线')
    elif profile not in {'muse_timeline', 'audio_reference'}:
        errors.append('execution_profile须为muse_timeline/audio_reference')
    if profile == 'muse_timeline' and (project.get('accept_approximate_timing') is not True or not isinstance(project.get('execution_profile_authorization'), str) or not project['execution_profile_authorization'].strip()):
        errors.append('Muse版须有接受近似表演/后配原歌的真实用户选择依据')
    if project.get('prompt_timing_contract') != CONTRACT:
        warnings.append('旧包未启用完整字词时序合约；不能称为新版时序检查通过')
    performance_mode = project.get('performance_mode')
    if performance_mode is None:
        warnings.append('旧包未记录performance_mode；执行前须核对Battle或舞台演唱路线')
    elif performance_mode not in {'battle', 'stage_performance'}:
        errors.append('performance_mode须为battle/stage_performance')
    for field in ['id', 'title', 'theme', 'audience', 'aspect_ratio']:
        if not isinstance(project.get(field), str) or not project[field].strip():
            errors.append('project缺少：' + field)
    if SLOTS.search(json.dumps(project, ensure_ascii=False)):
        errors.append('项目信息仍含未填占位词')
    assets = {}
    for asset in m.get('assets', []):
        aid = asset.get('id', '')
        if not isinstance(aid, str) or not ID.fullmatch(aid) or aid in assets:
            errors.append('素材ID无效或重复：' + str(aid))
            continue
        assets[aid] = asset
        asset['__errors'] = []
        if asset.get('status') not in ASSET_STATES:
            asset['__errors'].append('素材确认状态无效')
        if asset.get('status') != 'approved':
            asset['__errors'].append('素材尚未获得实际确认')
        try:
            path = relative_file(root, asset.get('path'))
            asset['__errors'].extend(media_check(path, asset.get('kind')))
            if path.is_file():
                if not asset.get('sha256') or digest(path) != asset.get('sha256'):
                    asset['__errors'].append('文件哈希不一致或缺失')
                if path.stat().st_size != asset.get('bytes'):
                    asset['__errors'].append('文件字节数不一致')
        except (ValueError, OSError) as exc:
            asset['__errors'].append(str(exc))
        if asset['__errors']:
            warnings.append('素材' + aid + '：' + '；'.join(asset['__errors']))
    ids, orders = set(), set()
    selected = m.get('shots', [])
    if not selected:
        errors.append('没有选入执行队列的镜头')
    for shot in selected:
        sid = shot.get('id', '')
        issues = []
        if not isinstance(sid, str) or not ID.fullmatch(sid) or sid in ids:
            errors.append('镜头ID无效或重复：' + str(sid))
        ids.add(sid)
        order = shot.get('order')
        if not isinstance(order, int) or isinstance(order, bool) or order < 1 or order in orders:
            issues.append('执行顺序无效或重复')
        orders.add(order)
        duration = shot.get('duration')
        source = shot.get('source_range', {})
        generation_duration = shot.get('generation_duration', duration)
        if not number(duration) or duration <= 0:
            issues.append('目标时长必须为正数')
        if not all(number(source.get(k)) for k in ['start', 'end']) or source.get('start', -1) < 0 or source.get('end', 0) <= source.get('start', 0):
            issues.append('原歌曲起止时间无效')
        elif number(duration) and abs(source['end'] - source['start'] - duration) > 0.05:
            issues.append('片段歌曲时长与目标时长不一致；先明确裁切范围')
        candidate_visual = (profile == 'muse_timeline' and
                            project.get('accept_approximate_timing') is True and
                            bool(project.get('execution_profile_authorization')) and
                            shot.get('timing_policy') == 'candidate_visual' and
                            shot.get('audio_requirement') in {'timed_performance', 'no_audio'})
        if shot.get('timing_verified') is not True:
            if candidate_visual:
                warnings.append(sid + '：自动时间轴仅指导视觉；切点/歌词音频待最终剪辑复核，不代表精准口型通过')
            else:
                issues.append('音频切点/时间范围尚未实际核对')
        if shot.get('lyrics_verified') is not True or not isinstance(shot.get('lyrics'), list):
            issues.append('歌词尚未核对；无歌词段也应显式填空列表并确认')
        mode = shot.get('input_mode')
        bindings = shot.get('bindings', [])
        roles = set()
        submitted_roles = set()
        slots = set()
        for binding in bindings:
            aid = binding.get('asset_id')
            role = binding.get('role')
            roles.add(role)
            if binding.get('send_to_generator') is True:
                submitted_roles.add(role)
            slot = binding.get('slot')
            if not isinstance(slot, str) or not slot.strip() or slot in slots:
                issues.append('素材引用槽位为空或重复')
            slots.add(slot)
            if not isinstance(binding.get('send_to_generator'), bool):
                issues.append('每个素材须明确send_to_generator用途')
            if aid not in assets:
                issues.append('引用不存在的素材ID：' + str(aid))
            elif (binding.get('required', True) or binding.get('send_to_generator') is True) and assets[aid]['__errors']:
                issues.append('必需素材' + aid + '未就绪：' + '；'.join(assets[aid]['__errors']))
            if aid in assets:
                kind = assets[aid].get('kind')
                if profile == 'muse_timeline' and kind == 'audio' and binding.get('send_to_generator') is True:
                    issues.append('Muse无音频输入版不能将音频标为提交生成模型')
                if role in {'start_frame', 'identity', 'scene', 'prop', 'audience'} and kind != 'image':
                    issues.append('图像角色绑定了非图片：' + str(aid))
                if role == 'audio_clip':
                    if kind != 'audio':
                        issues.append('片段音频绑定了非音频')
                    elif assets[aid].get('path', '').lower().endswith('.wav'):
                        try:
                            with wave.open(str(relative_file(root, assets[aid]['path'])), 'rb') as w:
                                actual = w.getnframes() / w.getframerate()
                                sample_tolerance = 1 / w.getframerate() + 1e-9
                            tolerance = sample_tolerance if 'generation_duration' in shot else 0.05
                            if number(generation_duration) and abs(actual - generation_duration) > tolerance:
                                issues.append('片段WAV实际长度不匹配；不能拿整首音频当切片')
                        except (OSError, ValueError, wave.Error, EOFError):
                            pass
        if mode == 'image_start' and sum(b.get('role') == 'start_frame' and b.get('send_to_generator') is True for b in bindings) != 1:
            issues.append('单图路线须有且仅有一张实际提交的起始图')
        elif mode == 'multi_reference':
            required_roles = shot.get('required_reference_roles', ['identity', 'scene'])
            allowed_roles = {'identity', 'scene', 'prop', 'audience'}
            if not isinstance(required_roles, list) or not required_roles or any(r not in allowed_roles for r in required_roles):
                issues.append('多参考须声明有效的required_reference_roles')
            elif not set(required_roles).issubset(submitted_roles):
                issues.append('多参考路线缺少实际提交的必需用途：' + '、'.join(sorted(set(required_roles)-submitted_roles)))
            requirements = shot.get('reference_requirements', [])
            if not isinstance(requirements, list):
                issues.append('reference_requirements须为列表')
            else:
                for requirement in requirements:
                    role = requirement.get('role')
                    count = requirement.get('min_count')
                    if role not in allowed_roles or not isinstance(count, int) or isinstance(count, bool) or count < 1:
                        issues.append('参考用途数量要求无效')
                    elif len({b.get('asset_id') for b in bindings if b.get('role') == role and b.get('send_to_generator') is True}) < count:
                        issues.append('参考用途' + role + '缺少不同实际素材，至少需要' + str(count))
        elif mode != 'image_start':
            issues.append('input_mode须为image_start/multi_reference')
        sound = shot.get('audio_requirement')
        if sound not in {'exact_song_lipsync', 'timed_performance', 'no_audio'}:
            issues.append('声音要求不明确')
        elif sound != 'no_audio' and 'audio_clip' not in roles:
            issues.append('声音方案缺少已裁好的本段音频')
        if profile == 'muse_timeline':
            if sound == 'exact_song_lipsync':
                issues.append('Muse时间轴版不能承诺原歌精准口型')
            if sound == 'timed_performance' and (shot.get('allow_postdub') is not True or shot.get('lipsync_target') != 'approximate_unverified'):
                issues.append('Muse主唱须明确后配原歌及非精准口型目标')
        if profile == 'audio_reference' and sound != 'no_audio':
            if project.get('prompt_timing_contract') == CONTRACT and 'generation_duration' not in shot:
                issues.append('新版音频参考交付须声明整数generation_duration')
            if 'audio_clip' not in submitted_roles:
                issues.append('音频参考版须实际提交本段音频')
            if shot.get('lyrics_audio_verified') is not True:
                issues.append('音频参考版歌词/声部与真实音频尚未核验')
        if sound == 'exact_song_lipsync' and 'audio_clip' not in submitted_roles:
            issues.append('原歌曲口型路线须提交实际本段音频；归档文件不等于模型已接收')
        if sound == 'exact_song_lipsync' and shot.get('lyrics_audio_verified') is False:
            issues.append('歌词与真实歌声及声部尚未试听核验')
        if shot.get('frame_reviewed') is not True:
            issues.append('起始画面/参考空间与开场机位关系未实际验收')
        if not isinstance(shot.get('frame_review_note'), str) or not shot['frame_review_note'].strip():
            issues.append('缺少首帧机位与空间实际检查说明')
        camera = shot.get('camera_plan', {})
        for field in ['start_view', 'movement', 'performance', 'emotion']:
            if not isinstance(camera.get(field), str) or not camera[field].strip():
                issues.append('导演计划缺少：' + field)
        stages = camera.get('stages', [])
        previous_end = 0
        for stage in stages:
            if not all(number(stage.get(k)) for k in ['start', 'end']) or stage['start'] < 0 or stage['end'] <= stage['start'] or (number(generation_duration) and stage['end'] > generation_duration + 0.05):
                issues.append('多阶段导演计划时码越界')
            elif abs(stage['start'] - previous_end) > 0.05:
                issues.append('多阶段导演计划时码不连续或重叠')
            if number(stage.get('end')):
                previous_end = stage['end']
        if stages and number(generation_duration) and abs(previous_end - generation_duration) > 0.05:
            issues.append('多阶段导演计划未覆盖完整片段')
        if not isinstance(shot.get('director_reference'), str) or not shot['director_reference'].strip():
            issues.append('未记录导演范本或原创设计来源')
        for field in ['prompt_path', 'task_path', 'bindings_path']:
            try:
                if not relative_file(root, shot.get(field)).is_file():
                    issues.append('缺少镜头文件：' + field)
            except ValueError as exc:
                issues.append(str(exc))
        if project.get('prompt_timing_contract') == CONTRACT:
            issues.extend(check_word_timing(shot, profile=profile))
        try:
            prompt = relative_file(root, shot.get('prompt_path')).read_text(encoding='utf-8')
            if not prompt.strip() or SLOTS.search(prompt):
                issues.append('执行提示词为空或仍含占位词')
            if re.search(r'(?i)[a-z]:[\\/]|file://|(?:^|[\s(])/(?:Users|home|mnt|tmp|media|Volumes)/', prompt):
                issues.append('执行提示词含本机绝对路径，不能搬迁')
            if project.get('prompt_timing_contract') == CONTRACT:
                issues.extend(check_word_timing(shot, prompt=prompt, profile=profile))
            camera_text = json.dumps(camera, ensure_ascii=False)
            if SLOTS.search(camera_text):
                issues.append('导演计划仍含占位词')
        except (OSError, ValueError):
            pass
        try:
            sidecar = load_json(relative_file(root, shot.get('bindings_path')))
            expected = [{'slot':b.get('slot'), 'asset_id':b.get('asset_id'), 'role':b.get('role'), 'path':assets.get(b.get('asset_id'),{}).get('path'), 'send_to_generator':b.get('send_to_generator')} for b in bindings]
            if sidecar != expected:
                issues.append('素材引用文件与主清单不一致')
        except (OSError, ValueError):
            pass
        shot_errors[sid] = list(dict.fromkeys(issues))
    if inspect_progress:
        try:
            progress = load_json(root / PROGRESS)
            rows = progress.get('shots', {})
            if set(rows) != ids:
                errors.append('执行进度与镜头清单不一致')
            scope=progress.get('execution_scope',{'mode':'unconfirmed','shot_ids':[]})
            if scope.get('mode') not in {'unconfirmed','subset','all'} or not isinstance(scope.get('shot_ids'),list):
                errors.append('本次执行范围结构无效')
            elif not set(scope.get('shot_ids',[])).issubset(ids):
                errors.append('本次选择包含包内不存在的镜头')
            elif scope.get('mode')=='unconfirmed' and scope.get('shot_ids'):
                errors.append('范围未确认时不应预选镜头')
            elif scope.get('mode') in {'subset','all'} and (not scope.get('shot_ids') or not scope.get('reason')):
                errors.append('已选择执行范围但缺镜头或选择依据')
            for sid, row in rows.items():
                if row.get('status') not in SHOT_STATES:
                    errors.append('镜头执行状态无效：' + sid)
                if row.get('status') in {'needs_review', 'approved'}:
                    try:
                        output = relative_file(root, row.get('output'))
                        if not output.is_file() or not row.get('output_sha256') or digest(output) != row.get('output_sha256'):
                            errors.append('执行进度中的视频输出缺失或哈希不符：' + sid)
                    except (ValueError, OSError) as exc:
                        errors.append('输出路径无效：' + str(exc))
                if row.get('status') == 'approved' and not row.get('review_note'):
                    errors.append('已确认视频缺少实际验收说明：' + sid)
        except (OSError, ValueError):
            errors.append('执行进度文件缺失或无效')
    blocked = sum(bool(v) for v in shot_errors.values())
    ok = not errors and blocked == 0
    return {'ok':ok, 'prepared_for_import':ok, 'errors':errors, 'warnings':warnings, 'shots':shot_errors, 'total_shots':len(selected), 'blocked_shots':blocked, 'generation_capabilities_verified':False, 'note':'此检查证明包内资料与引用是否就绪，不证明Muse能力、构图、音频口型或视频质量；人工核验标记须来自真实检查。'}


def validate(root, inspect_progress=True):
    try:
        return _validate_impl(root, inspect_progress)
    except (ValueError, TypeError, KeyError, AttributeError, OSError) as exc:
        return {'ok':False, 'prepared_for_import':False, 'errors':['交接包结构无效：' + str(exc)], 'warnings':[], 'shots':{}, 'generation_capabilities_verified':False}
