"""用 contracts/vectors 下的人工向量检验 2.0 新增规则的参考实现。

这些向量同时是前端 TypeScript 与后端 Python 正式实现的验收输入；
本文件通过只说明规则自洽，不代表产品已实现。
"""
import json
from pathlib import Path

import pytest

from validation.reference_v2 import (COMMANDS, classify_url, command_keys, detect_mode, detect_secret,
                                     live_search_allowed, match_commands, normalize_code_blocks,
                                     parse_command, parse_link_file, parse_obsidian, parse_reminder)

R = Path(__file__).resolve().parents[1]


def vec(name):
    return json.loads((R / 'contracts/vectors' / name).read_text(encoding='utf-8'))


def ids(cases, key='input'):
    return [str(c.get('name') or c.get(key) or i)[:40].replace('\n', '⏎') for i, c in enumerate(cases)]


CM = vec('command_match.json')


@pytest.mark.parametrize('case', CM['match'], ids=ids(CM['match'], 'token'))
def test_command_match(case):
    assert match_commands(case['token']) == case['expect']


@pytest.mark.parametrize('case', CM['parse'], ids=ids(CM['parse']))
def test_command_parse(case):
    got = parse_command(case['input'])
    assert (got['command'], got['unknown'], got['rest']) == (case['command'], case['unknown'], case['rest'])


def test_command_keys_unique_and_lowercase():
    keys = [k for c in COMMANDS for k in command_keys(c)]
    assert len(keys) == len(set(keys))
    assert all(k == k.lower() and ' ' not in k for k in keys)
    assert len(COMMANDS) == 15


def test_user_specified_aliases_present():
    by = {c['id']: command_keys(c) for c in COMMANDS}
    assert {'ky', 'github', 'g'} <= set(by['open_source'])
    assert 's' in by['search'] and 'w' in by['ask']
    assert {'网址', '提醒', '待看'} <= {c['name_zh'] for c in COMMANDS}


MD = vec('mode_detect.json')['cases']


@pytest.mark.parametrize('case', MD, ids=ids(MD))
def test_mode_detect(case):
    got = detect_mode(case['input'], has_files=case.get('has_files', False),
                      auto_encrypt_weak=case.get('auto_encrypt_weak', 'encrypt'), short_text_enter=case.get('short_text_enter', 'search'))
    assert got['mode'] == case['mode']
    assert got['command'] == case.get('command')
    assert got['prompt_encrypt'] == case.get('prompt_encrypt', False)


SD = vec('secret_detect.json')


@pytest.mark.parametrize('case', SD['detect'], ids=ids(SD['detect']))
def test_secret_detect(case):
    got = detect_secret(case['input'])
    assert got['strength'] == case['strength']
    assert sorted(got['kinds']) == sorted(case['kinds'])
    assert got['label'] == case['label']
    assert got['fallback_kind'] == case['fallback_kind']


@pytest.mark.parametrize('case', SD['detect'], ids=ids(SD['detect']))
def test_secret_label_never_contains_sensitive_tokens(case):
    """标签会以明文存库并进入检索，任何被判为敏感的片段都不能出现在里面。"""
    got = detect_secret(case['input'])
    for bad in ('Abc@123', 'Xy#98765', 'abcd1234', '123456', 'S3cret', 'pw123456', '1.2.3.4', '192.168.1.10',
                '8.8.8.8', 'name@example.com', 'zhangsan', 'sk-abc', 'ghp_', 'AKIA', 'PRIVATE KEY'):
        assert bad not in got['label']


@pytest.mark.parametrize('case', SD['live_search'], ids=ids(SD['live_search']))
def test_live_search_guard(case):
    assert live_search_allowed(case['input'], case.get('command')) is case['allowed']


RP = vec('reminder_parse.json')


@pytest.mark.parametrize('case', RP['cases'], ids=ids(RP['cases']))
def test_reminder_parse(case):
    got = parse_reminder(case['input'], RP['now'])
    if case['remind_at'] is None:
        assert got is None
    else:
        assert got is not None
        assert (got['remind_at'], got['content'], got['in_past']) == (case['remind_at'], case['content'], case['in_past'])


LF = vec('link_file.json')['cases']


@pytest.mark.parametrize('case', LF, ids=[f"{c['kind']}-{i}" for i, c in enumerate(LF)])
def test_link_file(case):
    assert parse_link_file(case['text'], case['kind']) == case['expect']


UK = vec('url_kind.json')['cases']


@pytest.mark.parametrize('case', UK, ids=ids(UK, 'url'))
def test_url_kind(case):
    assert classify_url(case['url']) == case['kind']


CB = vec('code_block.json')['cases']


@pytest.mark.parametrize('case', CB, ids=ids(CB))
def test_code_block_normalization(case):
    assert normalize_code_blocks(case['html']) == case['expect']


OB = vec('obsidian.json')['cases']


@pytest.mark.parametrize('case', OB, ids=[f'vault-{i}' for i in range(len(OB))])
def test_obsidian(case):
    assert parse_obsidian(case['md']) == case['expect']


# ---------------------------------------------------------------- 夹具：整页与整个目录
def fixture(name):
    return json.loads((R / 'fixtures' / name).read_text(encoding='utf-8'))


def test_code_block_fixture_page_matches_expected_character_for_character():
    html = (R / 'fixtures/code_blocks/tutorial_page.html').read_text(encoding='utf-8')
    assert normalize_code_blocks(html) == fixture('code_blocks/tutorial_page.expected.json')


def test_code_blocks_survive_a_second_pass_unchanged():
    """归一化是幂等的：把结果重新包成标准 pre/code 再跑一遍，逐字符不变。"""
    import html as _html
    for block in fixture('code_blocks/tutorial_page.expected.json'):
        again = normalize_code_blocks(f"<pre><code>{_html.escape(block['code'])}</code></pre>")
        assert again[0]['code'] == block['code']


def test_obsidian_vault_fixture():
    expected = fixture('obsidian_vault.expected.json')
    vault = R / 'fixtures/obsidian_vault'
    for rel, want in expected['documents'].items():
        assert parse_obsidian((vault / rel).read_text(encoding='utf-8')) == want, rel
    on_disk = {p.relative_to(vault).as_posix() for p in vault.rglob('*') if p.is_file()}
    assert on_disk == set(expected['documents']) | set(expected['attachments']) | set(expected['ignored'])


def test_obsidian_relative_images_resolve_inside_the_vault():
    import posixpath
    expected = fixture('obsidian_vault.expected.json')
    for rel, want in expected['documents'].items():
        for img in want['images']:
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(rel), img))
            assert not resolved.startswith('..') and resolved in expected['attachments'], (rel, img)


def test_github_link_list_fixture():
    text = (R / 'fixtures/github_links.txt').read_text(encoding='utf-8')
    assert parse_link_file(text, 'github') == fixture('github_links.expected.json')


def test_bookmarks_fixture():
    from validation.reference_v2 import parse_bookmarks_html
    html = (R / 'fixtures/bookmarks.html').read_text(encoding='utf-8')
    assert parse_bookmarks_html(html) == fixture('bookmarks.expected.json')


def test_enex_fixture():
    from validation.reference_v2 import parse_enex
    notes = parse_enex((R / 'fixtures/evernote_sample.enex').read_text(encoding='utf-8'))
    expected = fixture('evernote_sample.expected.json')
    assert len(notes) == len(expected)
    for got, want in zip(notes, expected):
        assert (got['title'], got['tags'], got['source_url'], got['created'], got['attachments']) == \
               (want['title'], want['tags'], want['source_url'], want['created'], want['attachments'])
        assert all(s in got['text'] for s in want['text_contains'])


def test_enex_with_entity_declaration_is_refused():
    from validation.reference_v2 import parse_enex
    bomb = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><en-export><note><title>&a;</title></note></en-export>'
    with pytest.raises(ValueError):
        parse_enex(bomb)
