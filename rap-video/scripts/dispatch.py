"""Pure, per-shot attachment and edit decisions. No provider calls."""
import hashlib
import json
import re
from collections import Counter
from word_timing import START


ASSET_PATH = r'assets/[A-Za-z0-9_-]+\.[A-Za-z0-9]+'
REFERENCE = re.compile(
    r'(图片?|音频|(?<![A-Za-z0-9_/-])@?(?:Image|Audio))[ \t]*(\d+)(?!\d|[.]\d|[秒张帧])'
    r'(?:[ \t]*[=＝:：][ \t]*(' + ASSET_PATH + r'))?', re.I)


def attachments(shot, assets):
    """First submitted binding wins the number; one file can have multiple uses."""
    counts = Counter()
    result = []
    seen = {}
    for b in shot.get('bindings', []):
        if b.get('send_to_generator') is not True:
            continue
        aid = b.get('asset_id')
        if aid in seen:
            seen[aid]['also'].append(dict(slot=b.get('slot'), role=b.get('role')))
            continue
        asset = assets.get(aid, {})
        kind = asset.get('kind')
        counts[kind] += 1
        label = {'image':'图片', 'audio':'音频'}.get(kind, '无效') + str(counts[kind])
        result.append(dict(label=label, kind=kind, asset_id=aid, path=asset.get('path'),
                           sha256=asset.get('sha256'), role=b.get('role'), slot=b.get('slot'), also=[]))
        seen[aid] = result[-1]
    return result


def header(items):
    return '本镜附件：' + '；'.join(
        f"{a['label']}={a['path']}（{a['slot']} / {a['role']}）" +
        ''.join(f"（{b['slot']} / {b['role']}）" for b in a['also']) for a in items)


def render_prompt(body, shot, assets, profile):
    """Resolve explicit tokens only, never edit the separately rendered lyric block."""
    items = attachments(shot, assets)
    labels = {a['asset_id']: a['label'] for a in items}
    offline = {b.get('asset_id') for b in shot.get('bindings', [])
               if b.get('role') == 'audio_clip' and b.get('send_to_generator') is False}

    def resolve(match):
        token, aid = match.groups()
        if token == 'ref':
            return labels.get(aid, match.group())
        if profile == 'muse_timeline' and aid in offline and aid not in labels:
            # Legacy plans may mention the post-dub track by placeholder.
            return '原歌'
        return assets.get(aid, {}).get('path', match.group())

    text = re.sub(r'\{\{(ref|asset):([A-Za-z0-9_-]+)\}\}', resolve, body)
    return header(items) + '\n' + text.strip()


def request_fields(project, shot, assets):
    """What a receiver needs, without archived files or local absolute paths."""
    offset = shot.get('content_offset', 0)
    duration = shot.get('duration')
    end = offset + duration if isinstance(offset, (int, float)) and isinstance(duration, (int, float)) else None
    return dict(id=shot['id'], profile=project.get('execution_profile'),
                aspect_ratio=project.get('aspect_ratio'), input_mode=shot.get('input_mode'),
                audio_requirement=shot.get('audio_requirement'),
                prompt_path=shot.get('prompt_path'), prompt_sha256=shot.get('prompt_sha256'),
                attachments=attachments(shot, assets), source_range=shot.get('source_range'),
                generate_seconds=shot.get('generation_duration', duration), keep_seconds=[offset, end])


def fingerprint(fields):
    encoded = json.dumps(fields, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()


def claim_token(fields, scope, row, connection=None):
    """Optimistic precondition for one local claim, NOT a provider idempotency key."""
    return fingerprint([fields, scope, row, connection])


def check_dispatch(shot, assets, profile, prompt, locks):
    items = attachments(shot, assets)
    errors = []
    if not prompt.startswith(header(items) + '\n'):
        errors.append('提示词首行与本镜提交顺序或用途不一致')
    mapping = {a['label']:a['path'] for a in items}
    if len(set(mapping.values())) != len(items):
        errors.append('重复提交同一素材')
    for item in items:
        roles = {'identity', 'scene', 'prop', 'audience', 'start_frame'} if item['kind'] == 'image' else {'audio_clip'}
        if item['kind'] not in ('image', 'audio') or any(b['role'] not in roles for b in [item, *item['also']]):
            errors.append('不可提交该文件类型或用途：' + str(item['asset_id']))
        if any(re.search(r'[\r\n]', str(b['slot'])) for b in [item, *item['also']]):
            errors.append('绑定槽位不能跨行')
    if shot.get('input_mode') == 'image_start' and '图片2' in mapping:
        errors.append('单图路线不可附加其他图片')
    audio = [a for a in items if a['label'].startswith('音频')]
    if profile in ('muse_timeline', 'audio_reference'):
        expected = int(profile == 'audio_reference' and shot.get('audio_requirement') != 'no_audio')
        if len(audio) != expected or any(a['role'] != 'audio_clip' for a in audio):
            errors.append('音频提交数量或用途不符合路线')
    body = prompt.partition('\n')[2].partition(START)[0]
    if not body.strip():
        errors.append('缺少实际导演提示词')
    ids = {a['label']: a['asset_id'] for a in items}
    for match in REFERENCE.finditer(body):
        kind, index, path = match.groups()
        label = ('音频' if kind.lower().strip('@') in ('audio', '音频') else '图片') + index
        if label not in mapping or (path and mapping[label] != path):
            errors.append('本镜附件编号或文件不符：' + label)
        elif locks and not path and label.startswith('图片'):
            # Only check a literal declaration, not arbitrary prose about the character.
            name = re.match(r'\s*[=＝:：为是]\s*([^\s，,；;。]+)', body[match.end():])
            if name and name[1] in locks and locks[name[1]] != ids[label]:
                errors.append('提示词角色编号与锁定不符：' + label + ' / ' + name[1])
    for path in re.findall(ASSET_PATH, body):
        if path not in mapping.values():
            errors.append('正文引用未提交附件：' + path)
    for a in shot.get('bindings', []):
        if not a.get('send_to_generator') or a.get('role') != 'identity' or not locks:
            continue
        if a.get('slot') not in locks or locks[a['slot']] != a.get('asset_id'):
            errors.append('角色参考与项目锁定不符：' + str(a.get('slot')))
    return errors
