"""Set this run's shot selection without deleting or completing other shots."""
from pathlib import Path
import argparse
import json
from datetime import datetime, timezone
from dispatch import claim_token, request_fields
from video_bridge import adapter, preference
from handoff_core import exclusive_progress, validate, MANIFEST, PROGRESS, load_json, save_json


@exclusive_progress
def set_scope(root, shot_ids=None, all_shots=False, reason=''):
    root=Path(root).resolve()
    manifest=load_json(root/MANIFEST)
    progress=load_json(root/PROGRESS)
    ordered=[s['id'] for s in sorted(manifest['shots'],key=lambda s:s['order'])]
    if not reason.strip():
        raise ValueError('须记录用户本次选择依据，不能把资料备齐当作授权全片生成')
    requested=set(ordered if all_shots else (shot_ids or []))
    if not requested:
        raise ValueError('本次至少选择一个镜头；不选择不会触发生成')
    unknown=requested-set(ordered)
    if unknown:
        raise ValueError('这些镜头不在包内：'+','.join(sorted(unknown)))
    chosen=[sid for sid in ordered if sid in requested]
    progress['execution_scope']={
        'mode':'all' if all_shots else 'subset',
        'shot_ids':chosen,
        'reason':reason,
        'updated_at':datetime.now(timezone.utc).isoformat(),
    }
    save_json(root/PROGRESS,progress)
    return progress['execution_scope']


def preview(root, sid):
    """Read only. A candidate is not a reservation or generation consent."""
    root = Path(root).resolve()
    report = validate(root)
    if report['errors'] or sid not in report['shots'] or report['shots'][sid]:
        raise ValueError('；'.join(report['errors'] or report['shots'].get(sid, ['镜头不存在'])))
    manifest = load_json(root / MANIFEST)
    progress = load_json(root / PROGRESS)
    shot = next(s for s in manifest['shots'] if s['id'] == sid)
    assets = {a['id']:a for a in manifest['assets']}
    row = progress['shots'][sid]
    status = row['status']
    scope = progress.get('execution_scope', {})
    selected = sid in scope.get('shot_ids', [])
    action = {'running':'reconcile', 'needs_review':'review', 'approved':'skip',
              'blocked':'resolve'}.get(status)
    if not action:
        if row.get('attempts', 0) >= 2:
            action = 'stop'
        elif not selected:
            action = 'not_selected'
        else:
            action = 'verify_retry' if row.get('attempts') else 'verify_first'
    fields = request_fields(manifest['project'], shot, assets)
    choice = preference(root.parent)
    bridge = adapter(choice, action, row, fields)
    token = (claim_token(fields, scope, row, choice)
             if action in ('verify_first', 'verify_retry') and bridge['operation'] != 'hold' else None)
    return dict(**fields, status=status, selected=selected, action=action, bridge=bridge,
                attempts=row.get('attempts', 0), note=row.get('last_note'),
                attempt_id=row.get('attempt_id'), task_id=row.get('task_id'),
                claim_token=token, auto_review=row.get('auto_review'), warnings=report['warnings'])


def list_shots(root):
    root=Path(root).resolve()
    manifest=load_json(root/MANIFEST);progress=load_json(root/PROGRESS)
    selected=set(progress.get('execution_scope',{}).get('shot_ids',[]))
    return [{'id':s['id'],'order':s['order'],'name':s.get('name',s['id']),
        'selected_this_run':s['id'] in selected,
        'status':progress.get('shots',{}).get(s['id'],{}).get('status','unknown'),
        'auto_review':progress.get('shots',{}).get(s['id'],{}).get('auto_review',{}).get('status'),
        'preparation_status':s.get('preparation_status','unknown')}
        for s in sorted(manifest['shots'],key=lambda s:s['order'])]


if __name__=='__main__':
    p=argparse.ArgumentParser(description='只设置本次镜头范围，不调用生成服务')
    p.add_argument('package')
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument('--only',nargs='+',metavar='SHOT_ID')
    group.add_argument('--all',action='store_true')
    group.add_argument('--preview', metavar='SHOT_ID')
    group.add_argument('--list',action='store_true')
    p.add_argument('--note',default='')
    a=p.parse_args()
    try:
        if a.preview:
            value = preview(a.package, a.preview)
        elif a.list:
            value = list_shots(a.package)
        else:
            value = set_scope(a.package, a.only, a.all, a.note)
        print(json.dumps(value,ensure_ascii=False,indent=2))
    except (ValueError,OSError,KeyError) as exc:
        p.exit(2,str(exc)+'\n')
