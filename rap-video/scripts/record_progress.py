"""Record actual video work; this script never calls a generation service."""
from pathlib import Path
import argparse
import json
import shutil
from uuid import uuid4
from datetime import datetime, timezone
from dispatch import claim_token, request_fields, fingerprint
from video_bridge import adapter, preference
from handoff_core import exclusive_progress, MANIFEST, PROGRESS, ID, relative_file, load_json, save_json, digest, validate

TRANSITIONS = {
    'pending': {'running','blocked'},
    'running': {'needs_review','failed','blocked'},
    'needs_review': {'approved','failed','blocked'},
    'approved': set(),
    'failed': {'running','blocked'},
    'blocked': {'pending'},
}


def bind_receipt(progress, row, task_id):
    """One provider receipt belongs to a single attempt, including past attempts."""
    if not task_id or not task_id.strip() or '\n' in task_id or '\r' in task_id:
        raise ValueError('须提供真实、单行的远端任务ID')
    if row.get('task_id'):
        if task_id == row['task_id']:
            return False
        raise ValueError('本次已有不同任务ID，先核查远端，不能覆盖')
    for other in progress['shots'].values():
        if any(a.get('task_id') == task_id for a in [other, *other.get('previous_attempts', [])]):
            raise ValueError('任务ID已登记在其他镜头或尝试中，须核查重复提交')
    row['task_id'] = task_id
    return True


def record(root, sid, status, output=None, note='', *, expect=None, attempt_id=None, task_id=None):
    row = _record(root, sid, status, output, note, expect=expect, attempt_id=attempt_id, task_id=task_id)
    if status != 'needs_review':
        return row
    # Save the output first. Decode outside the package write lock: a slow or
    # unavailable analyzer must never lose a receipt or trigger another submission.
    try:
        from auto_review import analyze, attach
        report = analyze(root, sid)
        if report['attempt_id'] != row.get('attempt_id') or report['output_sha256'] != row['output_sha256']:
            raise ValueError('过期输出')
        return attach(root, report)
    except Exception as exc:
        return dict(row, review_warning='已登记输出，自动报告未写入，请复核本镜，不重新提交：' + type(exc).__name__)


@exclusive_progress
def _record(root, sid, status, output=None, note='', *, expect=None, attempt_id=None, task_id=None):
    root = Path(root).resolve()
    progress = load_json(root / PROGRESS)
    if not ID.fullmatch(sid) or sid not in progress.get('shots', {}):
        raise ValueError('镜头ID不在执行队列中')
    row = progress['shots'][sid]
    old = row.get('status')
    if attempt_id is not None and attempt_id != row.get('attempt_id'):
        raise ValueError('尝试ID不符，不能用旧回执更新新一次尝试')
    if expect is not None and status != 'running':
        raise ValueError('--expect 只用于领取 running')
    if task_id is not None and status != 'submitted':
        raise ValueError('--task-id 只用于登记 submitted 回执')
    if status == 'submitted':
        if old != 'running' or not attempt_id:
            raise ValueError('仅可为 running 的当前 --attempt-id 登记回执')
        if not bind_receipt(progress, row, task_id.strip() if task_id else None):
            return row
        row['guarded'] = True
    elif status not in TRANSITIONS.get(old, set()):
        raise ValueError(f'不允许状态转换 {old} -> {status}；已验收镜头不得静默覆盖')
    elif row.get('guarded') and status != 'running' and not attempt_id:
        raise ValueError('本次已启用防误提，请传入当前 --attempt-id')
    if status == 'running':
        scope=progress.get('execution_scope',{})
        if scope.get('mode') not in {'all','subset'} or sid not in scope.get('shot_ids',[]):
            raise ValueError('当前镜头未选入本次执行范围；请先按用户要求选择镜头，不能自动生成整片')
        report = validate(root)
        if report['errors'] or report['shots'].get(sid):
            raise ValueError('当前镜头资料未通过检查，不能标为执行中')
        if row.get('attempts', 0) >= 2:
            raise ValueError('同一镜头已尝试两次，请标记blocked并报告问题，不继续重复生成')
        manifest = load_json(root / MANIFEST)
        shot = next(s for s in manifest['shots'] if s['id'] == sid)
        fields = request_fields(manifest['project'], shot, {a['id']: a for a in manifest['assets']})
        choice = preference(root.parent)
        connected = choice and choice['kind'] != 'local'
        binding = adapter(choice, 'verify_retry' if row.get('attempts') else 'verify_first', row, fields)
        if binding['operation'] == 'hold':
            raise ValueError(binding['reason'])
        if (expect is not None or row.get('guarded') or connected) and expect != claim_token(fields, scope, row, choice):
            raise ValueError('预览已失效或缺少 --expect；重新核对本镜及范围，勿重复提交')
        if row.get('attempts', 0) > len(row.get('previous_attempts', [])):
            row.setdefault('previous_attempts', []).append({
                k: row.get(k) for k in ('attempts','last_note','updated_at','output','output_sha256',
                                       'events','attempt_id','task_id','request_sha256','auto_review')
            })
            row.update(output=None, output_sha256=None, events=[])
        row.pop('auto_review', None)
        row.update(attempt_id=uuid4().hex, task_id=None, guarded=expect is not None,
                   request_sha256=fingerprint(fields), bridge_sha256=fingerprint(choice))
        row['attempts'] = row.get('attempts', 0) + 1
    if status in {'failed','blocked'} and not note.strip():
        raise ValueError('失败/阻塞状态须记录具体原因')
    if status == 'needs_review':
        if not output:
            raise ValueError('只有真实视频文件才能标为待验收')
        source = Path(output).resolve()
        if not source.is_file() or source.stat().st_size < 32:
            raise ValueError('视频输出不存在或太小')
        with source.open('rb') as f:
            head = f.read(32)
        if not (head[4:8] == b'ftyp' or head.startswith(b'\x1aE\xdf\xa3')):
            raise ValueError('输出不是可识别的MP4/MOV/WebM；不能把静态图当作视频')
        ext = '.webm' if head.startswith(b'\x1aE\xdf\xa3') else '.mp4'
        target = relative_file(root, f'outputs/{sid}_v{row.get("attempts",1):02d}{ext}')
        if target.exists() and target.resolve() != source:
            raise ValueError('该版本输出已存在，拒绝覆盖')
        target.parent.mkdir(parents=True, exist_ok=True)
        if source != target.resolve():
            shutil.copy2(source, target)
        row['output'] = target.relative_to(root).as_posix()
        row['output_sha256'] = digest(target)
    if status == 'approved':
        if not note.strip():
            raise ValueError('必须记录实际视频验收说明，不能仅凭生成成功确认')
        report = validate(root)
        if report['errors'] or report['shots'].get(sid):
            raise ValueError('输出或当前镜头资料检查失败，不能验收')
        row['review_note'] = note
    row.update(status=old if status == 'submitted' else status,
               last_note=note, updated_at=datetime.now(timezone.utc).isoformat())
    row.setdefault('events', []).append(dict(status=status, note=note, at=row['updated_at']))
    save_json(root / PROGRESS, progress)
    if status == 'running':
        # The local endpoint is deliberately not stored inside the portable handoff.
        return dict(row, bridge=adapter(choice, 'claimed', row, fields))
    return row


if __name__ == '__main__':
    p = argparse.ArgumentParser(description='只记录真实执行结果，不生成视频')
    p.add_argument('package')
    p.add_argument('shot')
    p.add_argument('status', choices=[*TRANSITIONS, 'submitted'])
    p.add_argument('--expect', help='running 前最新 --preview 的 claim_token')
    p.add_argument('--attempt-id', help='running 返回的本次尝试ID')
    p.add_argument('--task-id', help='仅 submitted：远端任务ID，不填密钥或签名URL')
    p.add_argument('--output')
    p.add_argument('--note', default='')
    a = p.parse_args()
    try:
        result = record(a.package, a.shot, a.status, a.output, a.note,
                        expect=a.expect, attempt_id=a.attempt_id, task_id=a.task_id)
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except (ValueError,OSError,KeyError) as exc:
        p.exit(2, str(exc) + '\n')
