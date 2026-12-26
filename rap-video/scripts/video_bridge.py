"""Local onboarding and host adapter contract. No network, credential reads or generation."""
import argparse
import json
from pathlib import Path
import re
import shutil
from urllib.parse import quote, urlsplit

from dispatch import fingerprint
from handoff_core import MANIFEST, load_json, save_json

PREF = '.rap-video.local.json'
SKILL = Path(__file__).resolve().parents[1]
TOOL = re.compile(r'[a-zA-Z0-9_.:-]{1,200}')
ASK = ('想让 Agent 直接帮你提交视频、跟踪进度并检查回片吗？可选：'
       '① 用已有 Flova MCP　② 其他视频 MCP　③ 自有视频 API　④ 暂不接入，只做交接包（默认）。'
       '接入不等于授权生成，不需要在聊天里发密钥。')


def flova_candidates(tools):
    """Use one complete namespace; never mix tools from different connectors."""
    found = []
    suffix = 'creation_quick_generate'
    for name in sorted(set(tools)):
        if not name.endswith(suffix) or not TOOL.fullmatch(name):
            continue
        prefix = name[:-len(suffix)]
        if prefix and 'flova' not in prefix.lower():
            continue
        group = dict(submit=name, status=prefix+'creation_quick_status',
                     models=prefix+'creation_generation_models')
        if all(t in tools for t in group.values()):
            found.append(group)
    return found


def validate_choice(value):
    if not isinstance(value, dict):
        raise ValueError('接入偏好格式无效')
    kind = value.get('kind')
    keys = {'local': {'kind'}, 'flova': {'kind', 'submit', 'status', 'models'},
            'mcp': {'kind', 'submit', 'status'},
            'api': {'kind', 'submit', 'status', 'credential_env'}}
    if kind not in keys or set(value) != keys[kind] or not all(isinstance(v, str) for v in value.values()):
        raise ValueError('只接受公开接口信息，不存账号、令牌或任意请求体')
    if kind in ('flova', 'mcp'):
        if any(not TOOL.fullmatch(v) for v in value.values()) or value['submit'] == value['status']:
            raise ValueError('须提供可区分的真实 MCP 提交和查单工具名')
        if kind == 'flova' and {k:v for k,v in value.items() if k != 'kind'} not in flova_candidates(value.values()):
            raise ValueError('Flova 接口必须来自同一连接')
    if kind == 'api':
        if not re.fullmatch(r'[A-Z][A-Z0-9_]{1,79}', value['credential_env']):
            raise ValueError('只填宿主凭据变量名，例如 VIDEO_API_KEY，禁止填密钥')
        for key in ('submit', 'status'):
            url = value[key]
            parts = urlsplit(url)
            if (parts.scheme != 'https' or not parts.hostname or parts.username is not None
                    or any(c in url for c in ('?', '#', '\\')) or re.search(r'\s', url)
                    or not re.fullmatch(r'[/A-Za-z0-9._:-]*', parts.path.replace('{task_id}', ''))
                    or '{' in parts.netloc or '}' in parts.netloc
                    or parts.path.count('{task_id}') != int(key == 'status')):
                raise ValueError('API 只保存公开 HTTPS 端点，查单路径须含 {task_id}，不带密钥或查询串')
    return value


def preference(workspace):
    path = Path(workspace)/PREF
    if path.is_symlink():
        raise ValueError('不读取链接形式的接入偏好')
    return validate_choice(load_json(path)) if path.exists() else None


def configure(workspace, kind, tools=(), submit=None, status=None, credential_env=None, change=False):
    workspace = Path(workspace).resolve()
    if not workspace.is_dir() or workspace.is_relative_to(SKILL) or (workspace/MANIFEST).exists():
        raise ValueError('偏好放在项目工作区（交接包的上一级），不要放入技能或交接包')
    value = {'kind': kind}
    if kind == 'flova':
        candidates = [g for g in flova_candidates(tools) if not submit or g['submit'] == submit]
        if len(candidates) != 1:
            raise ValueError('未找到唯一的 Flova 工具组；检查已加载的工具，重名时明确 --submit')
        value.update(candidates[0])
    elif kind == 'mcp':
        if submit not in tools or status not in tools:
            raise ValueError('所选工具必须在当前宿主可见清单内')
        value.update(submit=submit, status=status)
    elif kind == 'api':
        value.update(submit=submit, status=status, credential_env=credential_env)
    validate_choice(value)
    previous = preference(workspace)
    if previous and previous != value and not change:
        raise ValueError('已有偏好；用户明确更换后才能使用 --change')
    if previous != value:
        save_json(workspace/PREF, value)
    return value


def adapter(choice, action, row, fields):
    """Only the return of a successful local claim may describe a submission."""
    kind = (choice or {}).get('kind', 'unconfigured')
    result = dict(kind=kind, operation='none', automatic_submission=False)
    if action not in ('claimed', 'verify_first', 'verify_retry', 'reconcile'):
        return result
    if row.get('bridge_sha256') and row['bridge_sha256'] != fingerprint(choice):
        return dict(result, operation='hold', reason='接入偏好与本次任务不一致，须回原入口核查')
    if kind in ('local', 'unconfigured'):
        return result
    if action == 'reconcile':
        if not row.get('bridge_sha256'):
            return dict(result, operation='hold', reason='旧任务没有绑定入口，先核实原服务')
        if not row.get('task_id') and kind != 'flova':
            return dict(result, operation='hold', reason='无任务号，先在原入口查历史，不要重新提交')
        result.update(operation='lookup_only', target=choice['status'],
                      task_id=row.get('task_id'), client_request_id=row.get('attempt_id'))
        if kind == 'api':
            encoded = quote(row['task_id'], safe='')
            if encoded in ('.', '..'):
                raise ValueError('任务号不能是路径段')
            result.update(target=choice['status'].replace('{task_id}', encoded),
                          method='GET', credential_env=choice['credential_env'])
        return result
    if fields['profile'] not in ('muse_timeline', 'audio_reference'):
        return dict(result, operation='hold', reason='旧包需先确认声音路线，不自动适配视频服务')
    result.update(operation='prepare_once' if action == 'claimed' else 'check_capabilities',
                  verify=['当前工具结构和模型', '输入模式与参考数量', '画幅和时长', '上传与费用授权'],
                  media_type='video', profile=fields['profile'], input_mode=fields['input_mode'],
                  image_count=sum(a['kind'] == 'image' for a in fields['attachments']),
                  audio_count=sum(a['kind'] == 'audio' for a in fields['attachments']))
    if kind == 'flova':
        result['discover'] = choice['models']
    if action == 'claimed':
        result.update(target=choice['submit'], lookup=choice['status'], client_request_id=row['attempt_id'],
                      prompt_path=fields['prompt_path'], inputs=fields['attachments'],
                      duration=fields['generate_seconds'], aspect_ratio=fields['aspect_ratio'])
        if kind == 'api':
            result.update(method='POST', lookup_method='GET', credential_env=choice['credential_env'])
    return result


def install(parent):
    """Optional copy-only deployment. No agent startup hook or implicit installation."""
    target = Path(parent).resolve()/'rap-video'
    if target.exists() or target.is_relative_to(SKILL):
        raise ValueError('目标已存在或位于技能内，不覆盖')
    target.mkdir(parents=True)
    for name in ('SKILL.md', 'LICENSE'):
        shutil.copyfile(SKILL/name, target/name)
    for folder, suffixes in {'agents': ('.yaml',), 'references': ('.md',),
                             'scripts': ('.py',), 'assets': ('.png', '.jpg', '.webp')}.items():
        for src in (SKILL/folder).rglob('*'):
            if src.is_file() and not src.is_symlink() and src.suffix in suffixes and src.resolve().is_relative_to(SKILL):
                dest = target/src.relative_to(SKILL)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dest)
    return target


if __name__ == '__main__':
    p = argparse.ArgumentParser(description='部署或接入引导。默认只提示，不登录、不调用服务')
    p.add_argument('--install-to', metavar='SKILLS_PARENT', help='可选，复制到指定技能父目录，不覆盖')
    p.add_argument('--workspace', default='.', help='存放完整工程目录的上一级')
    p.add_argument('--tools', nargs='*', default=[], help='Agent 当前可见的工具名称，不传参数或密钥')
    p.add_argument('--choose', choices=('local', 'flova', 'mcp', 'api'))
    p.add_argument('--submit')
    p.add_argument('--status')
    p.add_argument('--credential-env')
    p.add_argument('--change', action='store_true')
    a = p.parse_args()
    try:
        if a.install_to:
            print('已安装：', install(a.install_to))
        selection = (configure(a.workspace, a.choose, a.tools, a.submit, a.status,
                               a.credential_env, a.change) if a.choose else preference(a.workspace))
        if selection:
            print('项目偏好：' + selection['kind'] + '。未提交任务，未验证外部账号或模型。')
        else:
            print(ASK)
            if flova_candidates(a.tools):
                print('当前可见 Flova 模型、生成和查单工具，优先复用，无需重复安装。')
            print('可直接告诉 Agent：“用 $rap-video 检查已有视频 MCP 或 API，帮我接入可用入口，只做配置，不生成。”')
    except (ValueError, OSError, TypeError) as exc:
        p.exit(2, str(exc) + '\n')
