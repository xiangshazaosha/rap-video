"""Build a relocatable handoff from an AI-filled project plan; never generate media."""
from pathlib import Path
import argparse
import json
import shutil
import re
from handoff_core import SCHEMA, MANIFEST, PROGRESS, ID, load_json, save_json, digest, validate
from dispatch import attachments, header, render_prompt, request_fields, fingerprint
from word_timing import CONTRACT, render as render_word_timing


def repair_plan(plan, previous, sid):
    """Fork only one confirmed failure. Do not copy a live scope or reset the budget."""
    previous = Path(previous).resolve()
    if (previous / '.progress.lock').exists():
        raise ValueError('原包进度存在写锁，先核对原任务')
    manifest = load_json(previous / MANIFEST)
    row = load_json(previous / PROGRESS)['shots'].get(sid, {})
    project = plan['project']
    if manifest.get('schema_version') != SCHEMA or not any(s['id'] == sid for s in manifest['shots']):
        raise ValueError('原工程或补镜ID不符')
    if not project.get('execution_profile') or any(
            project.get(k) != manifest['project'].get(k) for k in ('id', 'execution_profile', 'aspect_ratio')):
        raise ValueError('补镜须沿用同一项目、路线和画幅')
    if row.get('status') != 'failed' or row.get('attempts') != 1 or not row.get('last_note'):
        raise ValueError('仅可修复已确认首次失败且记录原因的镜头，先查单或验收')
    shots = [s for s in plan['shots'] if s['id'] == sid and s.get('selected', True)]
    if len(shots) != 1:
        raise ValueError('新计划须恰好选中一个对应ID')
    used = {b['asset_id'] for b in shots[0]['bindings']}
    locks = manifest['project'].get('identity_locks', {})
    slots = {b['slot'] for b in shots[0]['bindings'] if b['role'] == 'identity' and b['send_to_generator']}
    if locks and any(k not in locks or project.get('identity_locks', {}).get(k) != locks[k] for k in slots):
        raise ValueError('补镜不得静默更换原角色槽位锁定')
    if 'identity_locks' in project:
        project['identity_locks'] = {k: v for k,v in project['identity_locks'].items() if k in slots}
    pinned = {a['id']: a.get('sha256') for a in manifest['assets'] if a['id'] in locks.values()}
    plan.update(shots=shots, assets=[a for a in plan['assets'] if a['id'] in used], optional_variants=[])
    # Retain the receipt and diagnostics, not a now-invalid path into the parent.
    prior = {key: row.get(key) for key in ('attempts', 'attempt_id', 'task_id', 'request_sha256',
                                          'last_note', 'updated_at', 'output_sha256', 'events')}
    return prior, pinned


def cut_metadata(sidecar):
    """Never transfer source paths. Unreadable metadata blocks only its own shots."""
    try:
        mapping = load_json(sidecar)
        if mapping.get('schema_version') != 'rap-audio-cut/1':
            return None
        keys = ('duration', 'content_offset', 'pad_tail', 'generation_duration', 'sample_rate', 'clip_sha256')
        cut = {k: mapping.get(k) for k in keys}
        cut['source_range'] = {k: mapping['source_range'].get(k) for k in ('start', 'end')}
        return cut
    except (ValueError, OSError, AttributeError, KeyError):
        return {}


def build(plan_path, output, repair_from=None):
    plan_path = Path(plan_path).resolve()
    plan = load_json(plan_path)
    project = plan.setdefault('project', {})
    if project.get('prompt_timing_contract', CONTRACT) != CONTRACT:
        raise ValueError('新交接包必须使用完整字词时序合约')
    project['prompt_timing_contract'] = CONTRACT
    if repair_from:
        if Path(output).resolve().is_relative_to(Path(repair_from[0]).resolve()):
            raise ValueError('修复包须放在原工程外的新目录')
        prior, pinned = repair_plan(plan, *repair_from)
    for item in plan.get('shots', []):
        if item.get('lyrics') == [] and 'word_timeline' not in item:
            item['word_timeline'] = []
    root = Path(output).resolve()
    if root.exists():
        raise ValueError('输出目录已存在：请新建版本，不覆盖已执行的交接包')
    if plan.get('schema_version') != SCHEMA:
        raise ValueError('项目计划schema_version必须为' + SCHEMA)
    assets = plan.get('assets', [])
    aid_list = [a.get('id', '') for a in assets]
    if not all(isinstance(a, str) and ID.fullmatch(a) for a in aid_list) or len({a.lower() for a in aid_list}) != len(aid_list):
        raise ValueError('素材ID无效或重复')
    shots = [dict(s) for s in plan.get('shots', []) if s.get('selected', True)]
    sid_list = [s.get('id', '') for s in shots]
    if not shots or not all(isinstance(s, str) and ID.fullmatch(s) for s in sid_list) or len({s.lower() for s in sid_list}) != len(sid_list):
        raise ValueError('须有选定镜头，且镜头ID有效不重复')
    orders = [s.get('order') for s in shots]
    if not all(isinstance(i, int) and not isinstance(i, bool) and i > 0 for i in orders) or len(set(orders)) != len(orders):
        raise ValueError('镜头order须为互不重复的正整数')
    shots.sort(key=lambda s:s['order'])
    root.mkdir(parents=True)
    (root / 'assets').mkdir()
    (root / 'shots').mkdir()
    (root / 'outputs').mkdir()
    manifest_assets = []
    byid = {}
    for a in assets:
        item = {k:a[k] for k in ['id','name','kind','status'] if k in a}
        source_value = a.get('source', '')
        source = Path(source_value) if source_value else None
        if source and not source.is_absolute():
            source = (plan_path.parent / source).resolve()
        ext = source.suffix.lower() if source else '.missing'
        if not re.fullmatch(r'\.[a-z0-9]{1,10}', ext):
            ext = '.bin'
        relative = 'assets/' + a['id'] + ext
        item['path'] = relative
        if source and source.is_file() and source.stat().st_size:
            shutil.copy2(source, root / relative)
            item.update({'sha256':digest(root / relative), 'bytes':(root / relative).stat().st_size})
            if repair_from and item['id'] in pinned and pinned[item['id']] != item['sha256']:
                raise ValueError('补镜的锁定角色卡内容已改变：' + item['id'])
            if item.get('kind') == 'audio' and ext == '.wav':
                sidecar = source.with_suffix('.mapping.json')
                if sidecar.is_file():
                    cut = cut_metadata(sidecar)
                    if cut is not None:
                        item['cut'] = cut
        else:
            item.update({'status':'missing', 'sha256':None, 'bytes':0})
        manifest_assets.append(item)
        byid[a['id']] = item
    manifest_shots = []
    for shot in shots:
        folder = f'shots/{shot["order"]:03d}_{shot["id"]}'
        (root / folder).mkdir()
        prompt = render_prompt(shot.pop('prompt', ''), shot, byid, project.get('execution_profile'))
        prompt += '\n\n' + render_word_timing(shot.get('word_timeline', []))
        shot['prompt_path'] = folder + '/视频生成提示词.txt'
        shot['bindings_path'] = folder + '/素材引用.json'
        shot['task_path'] = folder + '/任务.md'
        (root / shot['prompt_path']).write_text(prompt.strip() + '\n', encoding='utf-8')
        shot['prompt_sha256'] = digest(root / shot['prompt_path'])
        shot['request_sha256'] = fingerprint(request_fields(project, shot, byid))
        original = shot.pop('original_prompt', None)
        if original is not None:
            shot['original_prompt_path'] = folder + '/原导演参考_不直接执行.txt'
            (root / shot['original_prompt_path']).write_text(original, encoding='utf-8')
        bindings = []
        for b in shot.get('bindings', []):
            bindings.append({'slot':b.get('slot'), 'asset_id':b.get('asset_id'), 'role':b.get('role'), 'path':byid.get(b.get('asset_id'),{}).get('path'), 'send_to_generator':b.get('send_to_generator')})
        save_json(root / shot['bindings_path'], bindings)
        manifest_shots.append(shot)
    manifest = {'dispatch_version':1, 'schema_version':SCHEMA, 'project':plan.get('project',{}), 'assets':manifest_assets, 'shots':manifest_shots, 'optional_variants':plan.get('optional_variants',[]), 'package_status':'checking', 'generation_capabilities':'unverified'}
    progress = {'schema_version':SCHEMA, 'execution_scope':{'mode':'unconfirmed','shot_ids':[],'reason':'尚未指定本次生成范围；资料备齐不等于授权整片生成'}, 'shots':{s['id']:{'status':'pending','attempts':0,'output':None,'output_sha256':None,'review_note':''} for s in shots}}
    if repair_from:
        progress['shots'][repair_from[1]].update(
            attempts=1, status='failed', last_note=prior['last_note'], previous_attempts=[prior])
    save_json(root / PROGRESS, progress)
    for shot in manifest_shots:
        sr = shot.get('source_range', {})
        camera = shot.get('camera_plan', {})
        lines = ['# ' + shot.get('name', shot['id']), '', '执行资料以 ../../项目清单.json 为准，本页由同一清单生成。', '', f'- 镜头ID：{shot["id"]}', f'- 顺序：{shot["order"]}', f'- 目标时长：{shot.get("duration")}秒', f'- 原歌范围：{sr.get("start")}—{sr.get("end")}秒', f'- 声音要求：{shot.get("audio_requirement")}', f'- 输入路线：{shot.get("input_mode")}', f'- 导演来源：{shot.get("director_reference")}', '', '## 本镜头实际素材', '']
        if 'generation_duration' in shot:
            offset = shot.get('content_offset', 0)
            lines += [f"- 生成时长：{shot['generation_duration']}秒；保留范围：{offset}—{offset + shot['duration']}秒"]
        lines += ['', '## 仅提交以下附件（按序）', '', header(attachments(shot, byid)), '', '## 全部绑定（含归档，不是上传列表）', '']
        for b in shot.get('bindings', []):
            a = byid.get(b.get('asset_id'), {})
            lines.append(f'- {b.get("slot")}：{a.get("name", b.get("asset_id"))}；路径 ../../{a.get("path", "缺失")}；用途 {b.get("role")}；是否提交生成工具 {b.get("send_to_generator")}。')
        lines += ['', '本地路径不是已上传引用。Muse读取实际文件后，按工具真实的附件引用替换；不要只把路径文字交给视频模型。', '', '## 导演设计', '']
        for k,v in camera.items():
            lines.append('- ' + k + '：' + (json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else str(v)))
        lines += ['', '## 本段已核对歌词', '', *shot.get('lyrics',[]), '', '## 实际执行提示词', '', '[读取视频生成提示词](视频生成提示词.txt)', '', '## 验收', '', *['- ' + a for a in shot.get('acceptance_checks', ['身份、衣服、道具、观众、空间、运镜一致；按本项目声音要求验收'])]]
        (root / shot['task_path']).write_text('\n'.join(lines) + '\n', encoding='utf-8')
        shot['task_sha256'] = digest(root / shot['task_path'])
    save_json(root / MANIFEST, manifest)
    result = validate(root)
    manifest['package_status'] = 'prepared' if result['ok'] else 'partial'
    for s in manifest_shots:
        blocked = bool(result['errors'] or result['shots'].get(s['id']))
        s['preparation_status'] = 'blocked' if blocked else 'prepared'
        if blocked:
            progress['shots'][s['id']]['status'] = 'blocked'
    save_json(root / MANIFEST, manifest)
    save_json(root / PROGRESS, progress)
    save_json(root / '打包检查.json', result)
    profile = manifest['project'].get('execution_profile', 'legacy_unconfirmed')
    lines = [
        f'# 执行版本：{profile}', '',
        '# 从这里开始：' + manifest['project'].get('title', '项目交接包'), '',
        '这是准备端完整工程，不是授权或上传包。只交精简执行单、最终提示词与逐镜实际提交的附件。',
        'Muse 只提交图片；完整音频留宿主剪辑。音频参考版才提交本段原歌切片。', '',
        f'资料准备状态：{manifest["package_status"]}。不代表工具能力或原歌口型已经验证。', '',
        '## 接收方式', '',
        '1. 调用 rap-video 读取本文件。迁移内部工程时保留完整目录和相对路径，仅一份进度用于执行。',
        '2. 项目清单.json 是资料来源，执行进度.json 记录当前状态；打包检查.json 是打包时的快照。',
        '3. 重新检查工程，按所选路线核验附件、片长及声音能力。授权后先试一镜并验收。',
        '4. 仅按已授权范围及 order 执行，不重复已验收镜头，不把备选版本全排入队列。',
        '5. 无法读取目录时只提供当前镜头需要的真实附件及提示词，不把本地路径当成上传凭据。',
        '', '## 镜头队列', '', '| 顺序 | 镜头 | 目标秒数 | 准备状态 | 任务 |', '|---|---|---:|---|---|'
    ]
    for s in manifest_shots:
        lines.append(f'| {s["order"]} | {s.get("name",s["id"])} | {s.get("duration")} | {s["preparation_status"]} | [打开任务]({s["task_path"]}) |')
    if result['errors'] or result['blocked_shots']:
        lines += ['', '## 当前缺项', '', *['- ' + e for e in result['errors']]]
        for sid, errors in result['shots'].items():
            lines += ['- ' + sid + '：' + '；'.join(errors)] if errors else []
    lines += ['', '## 本次可只生成部分镜头', '', '资料包可以备齐全片，但本次执行范围独立保存于执行进度.json的execution_scope。请让rap-video按你的话选择，例如“只做第1、3镜”“只做副歌”或“先做一个试片”；未指定范围不自动启动整片。未选镜头保持未执行，不删除、不标完成，选中镜头完成后即停止。以后可以换一批续做，不必重新打包。']
    lines += ['', '## 恢复与防重提', '', '这里只是准备包。执行前用 select_shots.py 包目录 --preview 镜头ID 核对本镜与进度。仅在范围、能力和费用已确认且成功登记 running 后提交一次；running 或返回不明先按原任务查单，禁止超时直接再投。needs_review 只验收，approved 跳过。失败只针对本镜，累计最多两次。']
    (root / '00_从这里开始.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('plan')
    parser.add_argument('output')
    parser.add_argument('--repair-from', nargs=2, metavar=('OLD_PACKAGE', 'SHOT_ID'),
                        help='仅重打已确认首次失败的一镜，保留失败记录，不继承生成授权')
    parser.add_argument('--delivery', help='完整工程检查通过后，同时导出独立英文目录的精简执行包')
    args = parser.parse_args()
    try:
        if args.repair_from and args.delivery and Path(args.delivery).resolve().is_relative_to(Path(args.repair_from[0]).resolve()):
            raise ValueError('精简包须放在原工程外的新目录')
        report = build(args.plan, args.output, args.repair_from)
        if args.delivery and report['ok']:
            from export_delivery import export_delivery
            only = [args.repair_from[1]] if args.repair_from else None
            report['delivery'] = str(export_delivery(args.output, args.delivery, only))
        print(json.dumps(report, ensure_ascii=False, indent=2))
        raise SystemExit(0 if report['ok'] else 2)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.exit(1, '打包未完成：' + str(exc) + '\n')
