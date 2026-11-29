#!/usr/bin/env python3
"""把三个原型里出现的中英文句子收集成一份对照表：contracts/i18n/prototype-strings.json。

原型用 T('中文', 'English') 写界面文字。实现界面时，文案键仍以 contracts/i18n/zh-CN.json 与 en.json 为准；
这份对照表是补充：目录里还没有的句子从这里取，目录与原型措辞不同的以原型为准（见 docs/37_I18N.md）。
改了原型之后运行本脚本；validation/test_design.py 检查它与原型一致。 ${…} 是原型里的插值，实现时换成目录的占位符写法。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

R = Path(__file__).resolve().parents[1]
PAIR = re.compile(r"\bT\((['`])((?:\\.|(?!\1).)*?)\1,\s*(['`])((?:\\.|(?!\3).)*?)\3\)", re.S)
FILES = ['design/core.js', 'design/web/app.js', 'design/web/app2.js', 'design/extension/app.js', 'design/admin/app.js']


def unescape(s: str) -> str:
    return s.replace("\\'", "'").replace('\\`', '`').replace('\\n', '\n')


def build() -> dict:
    found: dict[tuple[str, str], set[str]] = {}
    for rel in FILES:
        for _, zh, _, en in PAIR.findall((R / rel).read_text(encoding='utf-8')):
            found.setdefault((unescape(zh), unescape(en)), set()).add(rel.split('/', 1)[1])
    rows = [{'zh': zh, 'en': en, 'in': sorted(where)} for (zh, en), where in sorted(found.items())]
    return {'note': '由 scripts/extract_prototype_strings.py 从原型源码生成，不要手改。', 'count': len(rows), 'strings': rows}


if __name__ == '__main__':
    out = R / 'contracts/i18n/prototype-strings.json'
    out.write_text(json.dumps(build(), ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(f'{out.relative_to(R)}：{build()["count"]} 条')
