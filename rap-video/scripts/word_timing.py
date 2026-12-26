"""Word timing contract; deterministic rendering, no transcription or inferred timings."""
import math
import re

CONTRACT = 'word-timeline/1'
START = '【完整字词时序｜秒｜本镜起点=0】'
END = '【完整字词时序结束】'

def finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)

def normalized(s):
    return ''.join(c for c in s if c.isalnum()).casefold()

def render(tokens):
    lines = [START]
    role = None
    if not isinstance(tokens, list):
        return '\n'.join([START, '字词列表待核', END])
    for t in tokens:
        if not isinstance(t, dict):
            lines.append('无效字词条目，待核')
            continue
        if role != t.get('performer'):
            role = t.get('performer')
            lines.append('演唱者：' + str(role or '待核'))
        a,b = t.get('start'),t.get('end')
        time = f'{a:.6f}–{b:.6f}' if finite(a) and finite(b) else '待核'
        origin = '原词' if t.get('origin') == 'transcript' else '新增填充'
        lines.append(f"{t.get('text', '')} [{time}]（{origin}）")
    return '\n'.join(lines + [END])

def check(shot, prompt=None, profile=None, *, check_trim=False):
    issues=[]
    tokens=shot.get('word_timeline')
    if not isinstance(tokens,list):
        return ['缺少完整word_timeline列表']
    if any(not isinstance(t,dict) for t in tokens):
        return ['word_timeline条目必须为对象']
    duration=shot.get('duration')
    length=shot.get('generation_duration',duration)
    offset=shot.get('content_offset',0)
    tail=shot.get('pad_tail',0)
    if 'generation_duration' in shot:
        if not finite(length) or length<=0 or int(length)!=length:
            issues.append('generation_duration须为正整数秒')
        if not all(finite(x) and x>=0 for x in [offset,tail]) or not finite(duration) or not finite(length):
            issues.append('内容时长或补零映射无效')
        elif abs(offset+duration+tail-length)>1e-6:
            issues.append('内容时长与首尾余量不等于生成时长')
    elif check_trim and (offset != 0 or tail != 0):
        issues.append('有首尾余量时须声明generation_duration')
    ids=set(); previous=-1; role_end={}; transcript=[]
    windows=shot.get('interludes',[])
    if not isinstance(windows,list):
        windows=[]; issues.append('interludes须为列表')
    for t in tokens:
        identifier=t.get('id'); role=t.get('performer'); a=t.get('start'); b=t.get('end')
        if not isinstance(identifier,str) or not identifier.strip() or identifier in ids:
            issues.append('字词ID缺失或重复')
        else: ids.add(identifier)
        if not isinstance(t.get('text'),str) or not t['text'].strip() or any(c in t['text'] for c in '\r\n'):
            issues.append('字词正文为空或跨行')
        if not isinstance(role,str) or not role.strip() or any(c in role for c in '\r\n'):
            issues.append('演唱角色缺失或无效')
            role=None
        if not isinstance(t.get('source_ref'),str) or not t['source_ref'].strip():
            issues.append('字词缺少转写或编排来源')
        valid=finite(a) and finite(b) and finite(length) and 0<=a<b<=length
        if not valid: issues.append('字词时码缺失、零时长或越界')
        else:
            if a<previous: issues.append('字词未按开始时间排序')
            previous=a
            if a<role_end.get(role,-1): issues.append('同一演唱角色字词时码重叠')
            role_end[role]=b
        if t.get('origin')=='transcript':
            transcript.append(t.get('text',''))
            if check_trim and valid and finite(offset) and finite(duration):
                if a < offset - 1e-6 or b > offset + duration + 1e-6:
                    issues.append('原词落入裁掉的首尾余量：' + str(identifier))
        elif t.get('origin')=='adlib':
            if shot.get('adlib_authorized') is not True or not shot.get('adlib_authorization_note'):
                issues.append('新增填充缺少真实授权依据')
            if profile=='audio_reference' and shot.get('adlib_audio_verified') is not True:
                issues.append('音频参考版新增填充尚未有真实音频并核验')
            contained=valid and any(isinstance(w,dict) and w.get('verified') is True and w.get('evidence') and finite(w.get('start')) and finite(w.get('end')) and w['start']<=a<b<=w['end'] for w in windows)
            if not contained: issues.append('新增填充不在已核验间奏窗口')
            if valid and finite(offset) and finite(duration) and not offset<=a<b<=offset+duration:
                issues.append('新增填充落在补零余量内')
            for other in tokens:
                if other.get('origin')=='transcript' and valid and finite(other.get('start')) and finite(other.get('end')) and max(a,other['start'])<min(b,other['end']):
                    issues.append('新增填充与正式唱词重叠')
        else: issues.append('字词来源类型无效')
    lyrics=shot.get('lyrics',[])
    if isinstance(lyrics,list) and all(isinstance(s,str) for s in lyrics):
        if normalized(''.join(transcript))!=normalized(''.join(lyrics)):
            issues.append('字词列表未完整覆盖正式歌词或顺序不符')
    if prompt is not None and (prompt.count(START)!=1 or prompt.count(END)!=1 or render(tokens) not in prompt):
        issues.append('最终提示词缺少或篡改完整字词时序正文')
    return list(dict.fromkeys(issues))
