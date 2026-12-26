"""Sample-accurate PCM WAV work copy; no resampling or invented vocals."""
import argparse,json,math,wave
from pathlib import Path
from handoff_core import digest

def cut(source, output, start, end, seconds, head=0):
    output=Path(output); mapping=output.with_suffix('.mapping.json')
    if output.exists() or mapping.exists(): raise ValueError('输出已存在，不覆盖')
    if not all(math.isfinite(x) for x in [start,end,seconds,head]) or not 0<=start<end or head<0 or seconds<=0 or int(seconds)!=seconds:
        raise ValueError('无效裁切范围或非整数生成时长')
    with wave.open(str(source),'rb') as src:
        rate=src.getframerate(); params=src.getparams(); unit=src.getnchannels()*src.getsampwidth()
        a=round(start*rate); b=round(end*rate); front=round(head*rate); total=int(seconds)*rate
        if b>src.getnframes() or a>=b or total<front+b-a: raise ValueError('源范围越界或目标不足，禁止截断唱词')
        src.setpos(a); data=src.readframes(b-a)
        if len(data) != (b-a)*unit:
            raise ValueError('WAV采样短缺，不得把损坏输入当作完整切片')
    silence=(b'\x80' if params.sampwidth==1 else b'\0'*params.sampwidth)*params.nchannels
    tail=total-front-(b-a)
    output.parent.mkdir(parents=True,exist_ok=True)
    with wave.open(str(output),'wb') as dst:
        dst.setparams(params); dst.writeframes(silence*front+data+silence*tail)
    result={'source_range':{'start':a/rate,'end':b/rate},'duration':(b-a)/rate,'generation_duration':int(seconds),'content_offset':front/rate,'pad_tail':tail/rate,'keep_range':[front/rate,(front+b-a)/rate],'source_sample_range':[a,b],'sample_rate':rate,'source':str(Path(source).resolve())}
    result.update(schema_version='rap-audio-cut/1', clip_sha256=digest(output))
    mapping.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('source'); p.add_argument('output'); p.add_argument('--start',type=float,required=True); p.add_argument('--end',type=float,required=True); p.add_argument('--seconds',type=int,required=True); p.add_argument('--head',type=float,default=0)
    a=p.parse_args(); print(json.dumps(cut(a.source,a.output,a.start,a.end,a.seconds,a.head),ensure_ascii=False))
