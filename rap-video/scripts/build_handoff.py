"""Build a relocatable handoff from an AI-filled project plan; never generate media."""
from pathlib import Path
import argparse
import json
import shutil
import re
from handoff_core import SCHEMA, MANIFEST, PROGRESS, ID, load_json, save_json, digest, clock, validate


from word_timing import CONTRACT, render as render_word_timing


def build(plan_path, output):
    plan_path = Path(plan_path).resolve()
    plan = load_json(plan_path)
    project = plan.setdefault('project', {})
    if project.get('prompt_timing_contract', CONTRACT) != CONTRACT:
        raise ValueError('新交接包必须使用完整字词时序合约')
    project['prompt_timing_contract'] = CONTRACT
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
    if len(set(aid_list)) != len(aid_list) or not all(ID.fullmatch(a) for a in aid_list):
        raise ValueError('素材ID无效或重复')
    shots = [dict(s) for s in plan.get('shots', []) if s.get('selected', True)]
    sid_list = [s.get('id', '') for s in shots]
    if not shots or len(set(sid_list)) != len(sid_list) or not all(ID.fullmatch(s) for s in sid_list):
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
        else:
            item.update({'status':'missing', 'sha256':None, 'bytes':0})
        manifest_assets.append(item)
        byid[a['id']] = item
    manifest_shots = []
    for shot in shots:
        folder = f'shots/{shot["order"]:03d}_{shot["id"]}'
        (root / folder).mkdir()
        prompt = shot.pop('prompt', '')
        if plan.get('project', {}).get('prompt_timing_contract') == CONTRACT:
            prompt = prompt.rstrip() + '\n\n' + render_word_timing(shot.get('word_timeline', []))
        # Only these explicit asset tokens are resolved by the packager. Other
        # content placeholders must be filled by the preparing agent, not guessed.
        for aid, asset in byid.items():
            prompt = prompt.replace('{{asset:' + aid + '}}', asset['path'])
        shot['prompt_path'] = folder + '/视频生成提示词.txt'
        shot['bindings_path'] = folder + '/素材引用.json'
        shot['task_path'] = folder + '/任务.md'
        (root / shot['prompt_path']).write_text(prompt.strip() + '\n', encoding='utf-8')
        original = shot.pop('original_prompt', None)
        if original is not None:
            shot['original_prompt_path'] = folder + '/原导演参考_不直接执行.txt'
            (root / shot['original_prompt_path']).write_text(original, encoding='utf-8')
        bindings = []
        for b in shot.get('bindings', []):
            bindings.append({'slot':b.get('slot'), 'asset_id':b.get('asset_id'), 'role':b.get('role'), 'path':byid.get(b.get('asset_id'),{}).get('path'), 'send_to_generator':b.get('send_to_generator')})
        save_json(root / shot['bindings_path'], bindings)
        manifest_shots.append(shot)
    manifest = {'schema_version':SCHEMA, 'project':plan.get('project',{}), 'assets':manifest_assets, 'shots':manifest_shots, 'optional_variants':plan.get('optional_variants',[]), 'package_status':'checking', 'generation_capabilities':'unverified'}
    save_json(root / MANIFEST, manifest)
    progress = {'schema_version':SCHEMA, 'execution_scope':{'mode':'unconfirmed','shot_ids':[],'reason':'尚未指定本次生成范围；资料备齐不等于授权整片生成'}, 'shots':{s['id']:{'status':'pending','attempts':0,'output':None,'output_sha256':None,'review_note':''} for s in shots}}
    save_json(root / PROGRESS, progress)
    for shot in manifest_shots:
        sr = shot.get('source_range', {})
        camera = shot.get('camera_plan', {})
        lines = ['# ' + shot.get('name', shot['id']), '', '执行资料以 ../../项目清单.json 为准，本页由同一清单生成。', '', f'- 镜头ID：{shot["id"]}', f'- 顺序：{shot["order"]}', f'- 目标时长：{shot.get("duration")}秒', f'- 原歌范围：{sr.get("start")}—{sr.get("end")}秒', f'- 声音要求：{shot.get("audio_requirement")}', f'- 输入路线：{shot.get("input_mode")}', f'- 导演来源：{shot.get("director_reference")}', '', '## 本镜头实际素材', '']
        if 'generation_duration' in shot:
            offset = shot.get('content_offset', 0)
            lines += [f"- 生成时长：{shot['generation_duration']}秒；保留范围：{offset}—{offset + shot['duration']}秒"]
        for b in shot.get('bindings', []):
            a = byid.get(b.get('asset_id'), {})
            lines.append(f'- {b.get("slot")}：{a.get("name", b.get("asset_id"))}；路径 ../../{a.get("path", "缺失")}；用途 {b.get("role")}；是否提交生成工具 {b.get("send_to_generator")}。')
        lines += ['', '本地路径不是已上传引用。Muse读取实际文件后，按工具真实的附件引用替换；不要只把路径文字交给视频模型。', '', '## 导演设计', '']
        for k,v in camera.items():
            lines.append('- ' + k + '：' + (json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else str(v)))
        lines += ['', '## 本段已核对歌词', '', *shot.get('lyrics',[]), '', '## 实际执行提示词', '', '[读取视频生成提示词](视频生成提示词.txt)', '', '## 验收', '', *['- ' + a for a in shot.get('acceptance_checks', ['身份、衣服、道具、观众、空间、运镜一致；按本项目声音要求验收'])]]
        (root / shot['task_path']).write_text('\n'.join(lines) + '\n', encoding='utf-8')
    result = validate(root)
    manifest['package_status'] = 'prepared' if result['ok'] else 'partial'
    for s in manifest_shots:
        s['preparation_status'] = 'prepared' if not result['shots'].get(s['id']) else 'blocked'
        if result['shots'].get(s['id']):
            progress['shots'][s['id']]['status'] = 'blocked'
    save_json(root / MANIFEST, manifest)
    save_json(root / PROGRESS, progress)
    save_json(root / '打包检查.json', result)
    profile = manifest['project'].get('execution_profile', 'legacy_unconfirmed')
    lines = [f'# 执行版本：{profile}', 'Muse版只向生成模型提交图片；完整音频留宿主剪辑。音频参考版才向模型提交原歌切片。未听核标记不得因视觉准备通过而修改。', '', '# 从这里开始：' + manifest['project'].get('title','项目交接包'), '', '这是准备阶段生成、供后续按授权逐镜执行的实际资料包，不是技能安装包。', '', f'资料准备状态：{manifest["package_status"]}。未核验Muse生成能力，不保证平台支持ZIP/文件夹导入或精确原歌口型。', '', '## 接收方式', '', '1. 把整个包复制/解压到Muse能读取的位置；调用rap-video并让它读取本文件。不要只带本MD而遗漏素材库。', '2. 所有路径相对本包根目录。项目清单.json是事实来源，执行进度.json记录当前状态。整体搬迁后相对路径仍有效。', '3. 先检查打包检查.json和实际文件；再按execution_profile核验所需图片、多参考和片长；音频参考版额外核验音频与口型能力，先试一个镜头。资料prepared不等于视频工具能力已验证。', '4. 按清单order执行；不重复已验收镜头，不把备选版本全排入队列。生成后先标待验收，通过后再继续。', '5. 若Muse不能读取目录/ZIP，不能谎称已导入。只提供当前镜头需要的真实附件及提示词，保持同一清单，不让用户重新整理整套。', '', '## 镜头队列', '', '| 顺序 | 镜头 | 目标秒数 | 准备状态 | 任务 |', '|---|---|---:|---|---|']
    for s in manifest_shots:
        lines.append(f'| {s["order"]} | {s.get("name",s["id"])} | {s.get("duration")} | {s["preparation_status"]} | [打开任务]({s["task_path"]}) |')
    if result['errors'] or result['blocked_shots']:
        lines += ['', '## 当前缺项', '', *['- ' + e for e in result['errors']]]
        for sid, errors in result['shots'].items():
            lines += ['- ' + sid + '：' + '；'.join(errors)] if errors else []
    lines += ['', '## 本次可只生成部分镜头', '', '资料包可以备齐全片，但本次执行范围独立保存于执行进度.json的execution_scope。请让rap-video按你的话选择，例如“只做第1、3镜”“只做副歌”或“先做一个试片”；未指定范围不自动启动整片。未选镜头保持未执行，不删除、不标完成，选中镜头完成后即停止。以后可以换一批续做，不必重新打包。']
    (root / '00_从这里开始.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('plan')
    parser.add_argument('output')
    args = parser.parse_args()
    try:
        report = build(args.plan, args.output)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        raise SystemExit(0 if report['ok'] else 2)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.exit(1, '打包未完成：' + str(exc) + '\n')
