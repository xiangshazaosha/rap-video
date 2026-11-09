"""Record actual video work; this script never calls a generation service."""
from pathlib import Path
import argparse
import json
import shutil
from datetime import datetime, timezone
from handoff_core import PROGRESS, load_json, save_json, digest, validate

TRANSITIONS = {
    'pending': {'running','blocked'},
    'running': {'needs_review','failed','blocked'},
    'needs_review': {'approved','failed','blocked'},
    'approved': set(),
    'failed': {'running','blocked'},
    'blocked': {'pending'},
}


def record(root, sid, status, output=None, note=''):
    root = Path(root).resolve()
    progress = load_json(root / PROGRESS)
    if sid not in progress.get('shots', {}):
        raise ValueError('镜头ID不在执行队列中')
    row = progress['shots'][sid]
    old = row.get('status')
    if status not in TRANSITIONS.get(old, set()):
        raise ValueError(f'不允许状态转换 {old} -> {status}；已验收镜头不得静默覆盖')
    if status == 'running':
        scope=progress.get('execution_scope',{})
        if scope.get('mode') not in {'all','subset'} or sid not in scope.get('shot_ids',[]):
            raise ValueError('当前镜头未选入本次执行范围；请先按用户要求选择镜头，不能自动生成整片')
        report = validate(root)
        if report['errors'] or report['shots'].get(sid):
            raise ValueError('当前镜头资料未通过检查，不能标为执行中')
        if row.get('attempts', 0) >= 2:
            raise ValueError('同一镜头已尝试两次，请标记blocked并报告问题，不继续重复生成')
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
        target = root / 'outputs' / f'{sid}_v{row.get("attempts",1):02d}{ext}'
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
    row.update({'status':status,'last_note':note,'updated_at':datetime.now(timezone.utc).isoformat()})
    save_json(root / PROGRESS, progress)
    return row


if __name__ == '__main__':
    p = argparse.ArgumentParser(description='只记录真实执行结果，不生成视频')
    p.add_argument('package')
    p.add_argument('shot')
    p.add_argument('status', choices=['pending','running','needs_review','approved','failed','blocked'])
    p.add_argument('--output')
    p.add_argument('--note', default='')
    a = p.parse_args()
    try:
        print(json.dumps(record(a.package,a.shot,a.status,a.output,a.note),ensure_ascii=False,indent=2))
    except (ValueError,OSError,KeyError) as exc:
        p.exit(2, str(exc) + '\n')
