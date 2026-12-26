"""Export a checked, minimal, relocatable receiver folder; never submit anything."""
import argparse
from pathlib import Path
import re
import shutil

from dispatch import header, request_fields
from handoff_core import MANIFEST, PROGRESS, digest, load_json, relative_file, validate


def export_delivery(package, destination, only=None):
    root, out = Path(package).resolve(), Path(destination).resolve()
    if out.exists() or out.is_relative_to(root) or not out.name.isascii():
        raise ValueError('请在完整工程以外指定新的英文目录，不覆盖旧包')
    report = validate(root)
    if report['errors']:
        raise ValueError('；'.join(report['errors']))
    manifest = load_json(root / MANIFEST)
    project = manifest['project']
    profile = project.get('execution_profile')
    if manifest.get('dispatch_version') != 1 or profile not in ('muse_timeline', 'audio_reference'):
        raise ValueError('自动精简导出需已明确路线的新版包；旧包按原执行单人工核对')
    rows = load_json(root / PROGRESS)['shots']
    selected = set(rows if only is None else only)
    if not selected or selected - set(rows):
        raise ValueError('导出范围为空或包含未知镜头')
    muse = profile == 'muse_timeline'
    index = '00_Muse_execution.md' if muse else '00_Audio_execution.md'
    guide = [
        '# ' + ('Muse 时间轴指导版' if muse else '音频参考版'),
        '',
        '这是准备资料，不是执行授权。先向准备端核对本次镜头范围、执行进度与费用；已有任务先查单，不明不重投。',
        f"画幅：{project['aspect_ratio']}。核实入口能力后按镜头 ID 查行，只按本行顺序附真实文件，"
        '将提示词引用映射到实际附件。图片和音频分别从 1 编号，路径本身不是上传凭据。',
        ('只传图片，不传音频；文字时序只指导表演，生成音轨静音，原歌由准备端后配。' if muse else
         '有音频的镜头只传本行指定切片；核对声部与节奏，音频参考不能保证精准口型。'),
        '按镜头 ID 交回真实任务号、输出与实际时长，待验收再继续。保留区间以生成片起点为零。',
        '',
        '| 镜头 ID | 内容 | 输入 | 声音目标 | 生成 / 目标（秒） | 保留区间（秒） | 本次附件（按序） | 最终提示词 |',
        '|---|---|---|---|---|---|---|---|',
    ]
    assets = {a['id']: a for a in manifest['assets']}
    copies = {}
    for shot in sorted(manifest['shots'], key=lambda s: s['order']):
        sid = shot['id']
        if sid not in selected:
            continue
        if report['shots'][sid]:
            raise ValueError(sid + '：' + '；'.join(report['shots'][sid]))
        row = rows[sid]
        if row['status'] not in ('pending', 'failed') or row.get('attempts', 0) >= 2:
            raise ValueError(sid + '：不是可交接镜头，请先核对进度')
        if row.get('attempts', 0) and only is None:
            raise ValueError(sid + '：恢复镜头请用 --only 明确指定，不随整包重交')
        fields = request_fields(project, shot, assets)
        for item in fields['attachments']:
            path = item['path']
            if not re.fullmatch(r'assets/[A-Za-z0-9_-]+\.[a-z0-9]+', path):
                raise ValueError(sid + '：附件路径不是标准英文素材路径')
            copies[path] = (path, item['sha256'])
        prompt = f"prompts/{shot['order']:03d}_{sid}.txt"
        copies[prompt] = (shot['prompt_path'], shot['prompt_sha256'])
        a, b = fields['keep_seconds']
        sound = {'no_audio': '无声', 'exact_song_lipsync': '原歌口型待实测',
                 'timed_performance': '时间轴指导' if muse else '参考音频表演'}[fields['audio_requirement']]
        if not shot.get('timing_verified'):
            sound += '（时码待复核）'
        cells = [sid, shot.get('name', sid), shot['input_mode'], sound,
                 f"{fields['generate_seconds']} / {shot['duration']}",
                 f'{a:.6f}–{b:.6f}', header(fields['attachments']), f'[{prompt}]({prompt})']
        guide.append('| ' + ' | '.join(' '.join(str(v).splitlines()).replace('|', r'\|') for v in cells) + ' |')
    # Publish the guide last. An interrupted copy cannot look like a finished delivery.
    out.mkdir(parents=True)
    for name, (src, sha) in copies.items():
        target = relative_file(out, name)
        target.parent.mkdir(parents=True, exist_ok=True)
        with relative_file(root, src).open('rb') as source, target.open('xb') as dest:
            shutil.copyfileobj(source, dest)
        if digest(target) != sha:
            raise ValueError('导出后文件指纹不符，勿交付：' + name)
    with (out / index).open('x', encoding='utf-8') as stream:
        stream.write('\n'.join(guide) + '\n')
    return out / index


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='只导出选定镜头的精简资料，不改变执行范围、进度或授权')
    parser.add_argument('package')
    parser.add_argument('destination')
    parser.add_argument('--only', nargs='+', metavar='SHOT_ID')
    args = parser.parse_args()
    try:
        print(export_delivery(args.package, args.destination, args.only))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.exit(2, '未完成精简导出：' + str(exc) + '\n')
