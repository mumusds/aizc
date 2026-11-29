#!/usr/bin/env python3
"""从机器合同生成文档里的表格与三个整篇文档。

改了 contracts/、database/001_initial.sql、tasks/BACKLOG.json、design/pages.json 之后运行：
    python scripts/gen_docs.py            # 写回文件
    python scripts/gen_docs.py --check    # 只检查文件是否与合同一致，不一致以非零码退出

文档里的 <!-- BEGIN:名字 --> 与 <!-- END:名字 --> 之间的内容归本脚本所有，不要手改。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[1]
HEAD = '> 知藏 · TechVault｜开发规格 2.1｜2026-11-24｜本文件由合同数据生成，以 JSON 为准。'


def load(path):
    return json.loads((R / path).read_text(encoding='utf-8'))


def table(head, rows):
    out = ['| ' + ' | '.join(head) + ' |', '|' + '---|' * len(head)]
    out += ['| ' + ' | '.join(str(c).replace('|', '\\|').replace('\n', ' ') for c in r) + ' |' for r in rows]
    return '\n'.join(out)


# ---------------------------------------------------------------- 各个块
def block_types():
    e = load('contracts/enums.json')
    policy = {'remote_allowed': '允许云端', 'local_only': '仅内网或本机模型', 'disabled': '不用任何模型'}
    rows = []
    for ui, internal in e['ui_type_map'].items():
        t, _, sub = internal.partition(':')
        rows.append([ui, f'`{t}`', f'`{sub}`' if sub else '—', policy[e['default_ai_policy_by_type'][t]]])
    return table(['界面用词', '内部类型', '子类型', '默认的模型隐私策略'], rows)


def block_commands():
    c = load('contracts/commands.json')
    rows = [[f"`/{x['name_zh']}`", ' '.join(f'`{a}`' for a in x['aliases']), c['directions'][x['direction']], x['description_zh']] for x in c['commands']]
    return table(['命令', '别名', '方向', '说明'], rows)


def block_limits():
    names = {
        'short_text_max_chars': '短文本的上限：不超过它且只有一行的输入默认是搜索',
        'secret_short_max_lines': '自动加密只看不超过这么多行的输入', 'secret_short_max_chars': '自动加密只看不超过这么多字符的输入',
        'batch_preview_threshold': '一次存入超过这么多项时先预览', 'batch_max_items': '单批最多项数',
        'request_text_max_bytes': '输入文字的字节上限', 'file_max_bytes': '单个文件的字节上限', 'files_per_batch': '一次拖入的文件数上限',
        'batch_files_max_bytes': '一次拖入的文件总字节上限', 'live_search_debounce_ms': '边输边搜的停顿毫秒数', 'embedding_dimension': '向量维度',
    }
    limits = load('contracts/enums.json')['limits']
    assert set(limits) == set(names), set(limits) ^ set(names)
    return table(['名称', '值', '含义'], [[f'`{k}`', f'{v:,}', names[k]] for k, v in limits.items()])


def block_mcp():
    m = load('contracts/mcp-tools.json')
    rows = [[f"`{t['name']}`", f"`{t['operation_id']}`", ' '.join(f'`{s}`' for s in t['scopes']), '只读' if t['read_only'] else '写入'] for t in m['tools']]
    return table(['工具', '转调的接口操作', '需要的权限', '性质'], rows) + f"\n\n不提供工具的接口分组：{'、'.join(m['never_exposed_tags'])}。"


IDENTITY = ['schema_metadata', 'workspaces', 'users', 'memberships', 'invites', 'instance_settings', 'sessions', 'api_tokens']


def block_tables():
    sql = (R / 'database/001_initial.sql').read_text(encoding='utf-8')
    names = re.findall(r'CREATE TABLE\s+(\w+)', sql)
    admin = set(re.findall(r'CREATE POLICY instance_admin_read ON (\w+)', sql))
    rows = []
    for n in names:
        if n in IDENTITY:
            kind = '实例级'
        elif n in ('user_keys', 'vault_items'):
            kind = '工作区加所有者'
        else:
            kind = '工作区'
        rows.append([f'`{n}`', kind, '是' if n in admin else '—'])
    return table(['表', '隔离方式', '管理员经 admin_ 视图可读（仅元数据列）'], rows) + f'\n\n共 {len(names)} 张表。'


def operations():
    o = load('contracts/openapi.json')
    for path, item in o['paths'].items():
        for method, op in item.items():
            if method in ('get', 'post', 'put', 'patch', 'delete'):
                yield path, method, op


def block_operations():
    by_tag: dict[str, list] = {}
    for path, method, op in operations():
        sec = op.get('security')
        if sec == []:
            auth = '公开'
        elif sec == [{'SessionCookie': []}]:
            auth = '仅会话'
        elif sec == [{'ConnectorToken': []}]:
            auth = '连接器令牌'
        else:
            auth = '令牌或会话'
        scopes = ' '.join(f'`{s}`' for s in op['x-required-scopes']) or '—'
        by_tag.setdefault(op['tags'][0], []).append([f"`{op['operationId']}`", f'{method.upper()} `{path}`', scopes, auth, op['summary']])
    out, total = [], 0
    for tag, rows in by_tag.items():
        total += len(rows)
        out.append(f'**{tag}**（{len(rows)}）\n\n' + table(['操作', '方法与路径', '权限', '认证', '说明'], rows))
    return '\n\n'.join(out) + f'\n\n共 {total} 个操作。'


def block_decisions():
    d = load('contracts/decisions.json')['decisions']
    return table(['编号', '主题', '决定', '依据文档'], [[x['id'], x['title'], x['statement'], '、'.join(f'`{p}`' for p in x['documents'])] for x in d])


def block_pages():
    p = load('design/pages.json')['pages']
    surface = {'web': '网页端', 'extension': '浏览器扩展', 'admin': '管理后台'}
    url = lambda x: f"{x['file']}{'?lang=en' if x.get('lang') == 'en' else ''}#{x['route']}"
    rows = [[f"`{x['id']}`", surface[x['surface']], x['title'], f"`{url(x)}`", '、'.join(x['requirements']) or '—', x['description']] for x in p]
    n = sum(1 for x in p if 'variant_of' not in x)
    return table(['编号', '位置', '界面', '打开（相对 design/）', '需求', '说明'], rows) + f'\n\n共 {n} 个界面，另有 {len(p) - n} 个变体。'


BLOCKS = {
    'docs/02_FUNCTIONAL_SPEC.md': {'types': block_types},
    'docs/31_COMMAND_BAR.md': {'commands': block_commands, 'limits': block_limits},
    'docs/08_MCP_INTEGRATION.md': {'mcp': block_mcp},
    'docs/06_DATABASE.md': {'tables': block_tables},
    'docs/07_API.md': {'operations': block_operations},
    'docs/26_ADR.md': {'decisions': block_decisions},
    'docs/39_DESIGN_SYSTEM.md': {'pages': block_pages},
}


# ---------------------------------------------------------------- 整篇生成的文档
def milestones():
    return load('.ai/checkpoints.json')['milestones']


def doc_tasks():
    tasks = load('tasks/BACKLOG.json')
    lines = ['# 任务表', '', '> 本文件由 `tasks/BACKLOG.json` 生成，供人阅读；以 JSON 为准。任务与需求一一对应（T0NN ↔ R0NN），另有 T000 起步与 T099 收尾。', '',
             '执行规则：只做依赖已全部完成的任务；一个里程碑的任务全部完成并通过检查点（`.ai/checkpoints.json`）后再进入下一个里程碑；发现的新想法写入 [IDEAS.md](IDEAS.md)，不在本表之外开工。', '']
    for m in milestones():
        lines += [f"## {m['id']} {m['title']}", '', m['scope'] + '。', '']
        rows = []
        for t in tasks:
            if t['milestone'] == m['id']:
                deps = '、'.join(t['depends_on']) if len(t['depends_on']) <= 6 else f"全部 {len(t['depends_on'])} 个任务"
                rows.append([t['id'], t['priority'], t['title'], deps or '无', t['acceptance']])
        lines += [table(['任务', '优先级', '标题', '依赖', '完成标准'], rows), '']
    return '\n'.join(lines)


def doc_roadmap():
    tasks = load('tasks/BACKLOG.json')
    rows = [[m['id'], m['title'], m['scope'], sum(1 for t in tasks if t['milestone'] == m['id']), '硬' if m['checkpoint'] == 'hard' else '软'] for m in milestones()]
    hard = '、'.join(m['id'] for m in milestones() if m['checkpoint'] == 'hard')
    return '\n'.join([
        '# 路线图与任务', '', HEAD, '',
        f'里程碑按顺序推进；每个里程碑结束有检查点，{hard} 是硬检查点（代理停下等人确认）。完整任务表见 [tasks/TASKS.md](../tasks/TASKS.md)，机器可读版本见 `tasks/BACKLOG.json`。', '',
        table(['里程碑', '名称', '范围', '任务数', '检查点'], rows), '',
        f'共 {len(tasks)} 个任务。', '',
        '## 每个任务的结构', '',
        '`tasks/BACKLOG.json` 里每个任务包含：依赖、对应需求、完成标准、要读的文档（reads）、涉及的合同、必须通过的测试向量（vectors）、对应的设计页面（design）、用户旅程（journeys）、建议步骤（steps）。步骤是建议，完成标准是硬性的。', '',
        '## 不在 V1 范围内', '', '见 [tasks/IDEAS.md](../tasks/IDEAS.md)。', ''])


def doc_trace():
    reqs = load('contracts/requirements.json')
    ops = {op['operationId'] for _, _, op in operations()}
    rows = []
    for q in reqs:
        doc = q['document'].split('/')[-1]
        rows.append([q['id'], q['priority'], q['milestone'], q['title'], f'[{doc[:2]}]({doc})', len(q['operation_ids']), q['gate'], q['task_id'], '、'.join(q['journeys']) or '—'])
    used = {o for q in reqs for o in q['operation_ids']}
    p0 = sum(1 for q in reqs if q['priority'] == 'P0')
    return '\n'.join([
        '# 需求追踪矩阵', '', HEAD, '',
        '每条需求对应一个任务、一份主文档、一个门禁，以及若干接口操作。`validation/test_contracts.py` 检查这些引用全部存在，且每个接口操作至少被一条需求引用。', '',
        table(['需求', '优先级', '里程碑', '标题', '主文档', '接口操作数', '门禁', '任务', '旅程'], rows), '',
        f'合计 {len(reqs)} 条需求，其中 P0 {p0} 条、P1 {len(reqs) - p0} 条；{len(ops)} 个接口操作中有 {len(used & ops)} 个被引用。', ''])


WHOLE = {'tasks/TASKS.md': doc_tasks, 'docs/23_ROADMAP_TASKS.md': doc_roadmap, 'docs/24_REQUIREMENTS_TRACEABILITY.md': doc_trace}


def render() -> dict[str, str]:
    """返回 {相对路径: 应有的完整内容}。"""
    out = {path: fn() for path, fn in WHOLE.items()}
    for path, blocks in BLOCKS.items():
        text = (R / path).read_text(encoding='utf-8')
        for name, fn in blocks.items():
            pattern = re.compile(rf'(<!-- BEGIN:{name} -->)(.*?)(<!-- END:{name} -->)', re.S)
            if not pattern.search(text):
                raise SystemExit(f'{path} 缺少 {name} 的生成标记')
            text = pattern.sub(lambda m: f'{m.group(1)}\n{fn()}\n{m.group(3)}', text)
        out[path] = text
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    stale = []
    for path, want in render().items():
        target = R / path
        have = target.read_text(encoding='utf-8') if target.exists() else None
        if have != want:
            stale.append(path)
            if not args.check:
                target.write_text(want, encoding='utf-8')
    if args.check and stale:
        print('与合同不一致，请运行 python scripts/gen_docs.py：', *stale, sep='\n  ')
        return 1
    print('已更新：' + '、'.join(stale) if stale else '文档与合同一致')
    return 0


if __name__ == '__main__':
    sys.exit(main())
