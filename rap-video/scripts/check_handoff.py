from pathlib import Path
import argparse
import json
from handoff_core import validate, save_json

if __name__ == '__main__':
    p = argparse.ArgumentParser(description='只读校验交接包，不证明Muse功能或视频质量')
    p.add_argument('package')
    p.add_argument('--report', help='可选：保存检查报告，不改项目清单与进度')
    a = p.parse_args()
    result = validate(Path(a.package))
    if a.report:
        save_json(a.report, result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result['ok'] else 2)
