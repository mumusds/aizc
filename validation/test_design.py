"""设计基准的检查：界面清单与截图齐全、令牌两处一致、对比度达标、原型不依赖外部资源、命令数据与合同一致。
在浏览器里实际操作原型的测试在 test_prototype.py。"""
import importlib.util
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

R = Path(__file__).resolve().parents[1]
D = R / 'design'
PAGES = json.loads((D / 'pages.json').read_text(encoding='utf-8'))['pages']
TOKENS = json.loads((R / 'contracts/design-tokens.json').read_text(encoding='utf-8'))
REQ_IDS = {r['id'] for r in json.loads((R / 'contracts/requirements.json').read_text(encoding='utf-8'))}


def lum(hexv):
    r, g, b = (int(hexv[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


ENTRY = {'web': 'web/index.html', 'extension': 'extension/index.html', 'admin': 'admin/index.html'}
SCRIPTS = sorted(q.relative_to(D).as_posix() for q in D.rglob('*.js'))


def test_page_inventory():
    """2.1 起每个界面是原型里的一个路由：清单登记入口文件、路由、视口与需求。"""
    main = [p for p in PAGES if 'variant_of' not in p]
    assert len(main) == 31
    assert {s: sum(1 for p in main if p['surface'] == s) for s in ENTRY} == {'web': 20, 'extension': 4, 'admin': 7}
    ids = [p['id'] for p in PAGES]
    assert len(ids) == len(set(ids))
    assert len({(p['file'], p['route'], p.get('lang', 'zh'), tuple(p['viewport'])) for p in PAGES}) == len(PAGES), '两个编号指向了同一个界面'
    for p in PAGES:
        assert p['file'] == ENTRY[p['surface']] and (D / p['file']).is_file(), p['id']
        assert p['route'].startswith('/') and len(p['viewport']) == 2, p['id']
        assert p['title'] and p['description'] and p['requirements'] and set(p['requirements']) <= REQ_IDS, p['id']
        if 'variant_of' in p:
            assert p['variant_of'] in ids
    on_disk = {q.relative_to(D).as_posix() for folder in ENTRY for q in (D / folder).glob('*.html')}
    assert on_disk == set(ENTRY.values()), '2.0 的静态页面应当已经删除'
    assert not (D / 'app.js').exists()


def test_every_ui_requirement_and_task_points_at_real_pages():
    ids = {p['id'] for p in PAGES if 'variant_of' not in p}
    for r in json.loads((R / 'contracts/requirements.json').read_text(encoding='utf-8')):
        assert set(r['design']) <= ids, r['id']
    used = {d for t in json.loads((R / 'tasks/BACKLOG.json').read_text(encoding='utf-8')) for d in t['design']}
    assert used <= ids
    assert ids - used == set(), sorted(ids - used)


def test_later_and_reminders_each_have_their_own_page():
    """决定 D08：待看与提醒各占一页，发现与回顾各占一页。"""
    by = {p['id']: p for p in PAGES}
    assert by['w11-later']['route'] == '/later' and by['w11-later']['requirements'] == ['R040']
    assert by['w12-reminders']['route'] == '/reminders' and 'R040' not in by['w12-reminders']['requirements']
    assert by['w15-discover']['route'] == '/discover' and by['w16-review']['route'] == '/review'
    assert not [p['id'] for p in PAGES if '与待看' in p['title'] or '待看与' in p['title']]


@pytest.mark.parametrize('entry', [*ENTRY.values(), 'index.html'])
def test_entry_page_is_self_contained(entry):
    html = (D / entry).read_text(encoding='utf-8')
    assert '<html lang="zh-CN">' in html and '<title>' in html and 'name="viewport"' in html
    assert 'tokens.css' in html and 'app.css' in html
    for attr in re.findall(r'(?:src|href)="([^"]+)"', html):
        assert not re.match(r'(?:https?:)?//', attr), f'{entry} 引用了外部资源 {attr}'
        if not attr.startswith(('data:', '#')) and '#' not in attr.split('?')[0]:
            assert (D / entry).parent.joinpath(attr.split('?')[0].split('#')[0]).exists(), f'{entry} 引用了不存在的 {attr}'
    assert '@import' not in html and '<link rel="preconnect"' not in html
    if entry != 'index.html':  # 总览页的色板要把色值本身画出来
        assert not re.search(r'style="[^"]*#[0-9a-fA-F]{3,8}\b', html), '页面里不写死颜色'


def test_product_name_and_tagline():
    web = (D / 'web/app.js').read_text(encoding='utf-8') + (D / 'web/app2.js').read_text(encoding='utf-8')
    assert '知藏 — AI 智能知识收藏系统' in web and '随手存，随时找。' in web
    for f in ('web/index.html', 'index.html'):
        assert '知藏 — AI 智能知识收藏系统' in (D / f).read_text(encoding='utf-8'), f
    everything = ''.join((D / f).read_text(encoding='utf-8') for f in SCRIPTS + [*ENTRY.values(), 'index.html'])
    for old in ('存进去，' + '找得到', '找得好', '提醒与待看', '提醒我'):  # 旧口号拆开写，免得这个文件自己被旧说法检查拦住
        assert old not in everything, old
    i18n = json.loads((R / 'contracts/i18n/zh-CN.json').read_text(encoding='utf-8'))
    assert i18n['app.full_name'] == '知藏 — AI 智能知识收藏系统' and i18n['app.tagline'] == '随手存，随时找。'


@pytest.mark.parametrize('page', PAGES, ids=lambda p: p['id'])
def test_screenshots_exist_in_both_themes(page):
    pil = pytest.importorskip('PIL.Image')
    for theme in ('dark', 'light'):
        path = D / 'screenshots' / theme / f"{page['id']}.png"
        assert path.is_file(), path
        with pil.open(path) as im:
            assert im.format == 'PNG' and im.size == tuple(page['viewport']), (path.name, im.size)
            colors = im.convert('RGB').resize((64, 64)).getcolors(4096)
            assert len(colors) > 8, f'{path} 看起来是空白图'


def test_dark_and_light_screenshots_actually_differ():
    pil = pytest.importorskip('PIL.Image')
    for pid in ('w01-home', 'w08-reader', 'a01-overview'):
        px = []
        for theme in ('dark', 'light'):
            with pil.open(D / 'screenshots' / theme / f'{pid}.png') as im:
                px.append(im.convert('L').resize((1, 1)).getpixel((0, 0)))
        assert px[1] - px[0] > 120, (pid, px)


def css_vars(block):
    return dict(re.findall(r'--([a-z0-9-]+):\s*([^;]+);', block))


def test_tokens_css_matches_tokens_json():
    css = (D / 'tokens.css').read_text(encoding='utf-8')
    root = css.split(':root {', 1)[1].split('\n}', 1)[0]
    dark = css.split(':root[data-theme="dark"] {', 1)[1].split('\n}', 1)[0]
    auto = css.split('@media (prefers-color-scheme: dark)', 1)[1].split(':root[data-theme="dark"]', 1)[0]
    light_vars, dark_vars, auto_vars = css_vars(root), css_vars(dark), css_vars(auto)
    for k, v in TOKENS['constants'].items():
        assert light_vars[k] == v, k
    for k, v in TOKENS['themes']['light'].items():
        assert light_vars[k] == v, k
    for k, v in TOKENS['themes']['dark'].items():
        assert dark_vars[k] == v and auto_vars[k] == v, k
    for alias, hue in TOKENS['aliases'].items():
        assert light_vars[alias] == f'var(--hue-{hue})' and light_vars[alias + '-soft'] == f'var(--hue-{hue}-soft)', alias


def test_contrast_requirements_hold():
    checks = TOKENS['contrast_checks']
    assert len(checks) == 78
    for c in checks:
        theme = TOKENS['themes'][c['theme']]
        ratio = contrast(theme[c['fg']], theme[c['bg']])
        assert abs(ratio - c['ratio']) < 0.01 and ratio >= c['min'], c
    for theme in TOKENS['themes'].values():
        for bg in ('bg', 'bg-raised'):
            assert contrast(theme['text'], theme[bg]) >= 7 and contrast(theme['text-3'], theme[bg]) >= 4.5
    assert contrast(TOKENS['constants']['brand-on'], TOKENS['constants']['brand']) >= 4.5


def test_component_css_uses_tokens_only():
    css = (D / 'app.css').read_text(encoding='utf-8')
    assert not re.findall(r'#[0-9a-fA-F]{6}\b', css), 'app.css 里不写死颜色'
    names = set(TOKENS['constants']) | set(TOKENS['themes']['light']) | set(TOKENS['aliases']) | {a + '-soft' for a in TOKENS['aliases']}
    local = set(re.findall(r'(?<![a-z-])--([a-z0-9-]+)\s*:', css))          # 组件内部定义的局部变量
    for var in set(re.findall(r'var\(--([a-z0-9-]+)', css)):
        assert var in names or var in local, f'app.css 用了未定义的变量 --{var}'
    assert 'prefers-reduced-motion' in css and ':focus-visible' in css
    assert 'text-transform: uppercase' not in css
    site = (D / 'extension/site.css').read_text(encoding='utf-8')  # 扩展原型里“别人的网页”，故意不用令牌
    assert '.site' in site and '.cmd' not in site and '.btn' not in site


def test_embedded_command_data_matches_contract():
    js = (D / 'commands.js').read_text(encoding='utf-8')
    registry = json.loads(re.search(r'window\.ZC_REGISTRY = (.*);\n', js).group(1))
    limits = json.loads(re.search(r'window\.ZC_LIMITS = (.*);\n', js).group(1))
    assert registry == json.loads((R / 'contracts/commands.json').read_text(encoding='utf-8'))
    assert limits == json.loads((R / 'contracts/enums.json').read_text(encoding='utf-8'))['limits']


def test_prototypes_make_no_network_calls_and_hardcode_no_colors():
    assert {'core.js', 'seed.js', 'command-core.js', 'commands.js', 'web/app.js', 'web/app2.js', 'admin/app.js', 'extension/app.js'} <= set(SCRIPTS)
    for name in SCRIPTS:
        src = (D / name).read_text(encoding='utf-8')
        for banned in ('fetch(', 'XMLHttpRequest', 'WebSocket', 'sendBeacon', 'eval(', 'new Function(', 'document.write(', 'importScripts('):
            assert banned not in src, (name, banned)
        assert not re.findall(r'#[0-9a-fA-F]{6}\b', src), f'{name} 里不写死颜色'
        assert not re.findall(r'https?://(?![\w.-]*example\.(?:com|org|net|dev|io)\b|github\.com/|www\.w3\.org/|127\.0\.0\.1|localhost|你的域名)[\w.-]+', src), f'{name} 里出现了真实的外部地址'


def test_vault_plaintext_never_reaches_storage_in_prototype_code():
    """原型的保险箱：存进本机存储的只有密文。源码里对保险箱条目的写入都经过 seal()。"""
    for name in ('web/app2.js', 'extension/app.js'):
        src = (D / name).read_text(encoding='utf-8')
        assert 'await seal(' in src and "name: 'ECDH'" in src and 'AES-GCM' in src, name
        writes = [m.start() for m in re.finditer(r'vault\.items\.unshift\(', src)]
        assert writes, name
        for at in writes:  # 每一处写入之前不远，都有一次加密
            assert 'seal(' in src[max(0, at - 600):at], (name, src[at - 80:at + 40])


def test_prototype_string_table_is_current_and_core_wording_matches_the_catalog():
    """原型里的中英文句子都收进了对照表；名字、口号、导航、待看、提醒这些关键用词，文案目录与原型一致。"""
    spec = importlib.util.spec_from_file_location('extract_prototype_strings', R / 'scripts/extract_prototype_strings.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    table = json.loads((R / 'contracts/i18n/prototype-strings.json').read_text(encoding='utf-8'))
    assert table == mod.build(), '运行 python scripts/extract_prototype_strings.py'
    assert table['count'] > 800 and all(x['zh'] and x['en'] for x in table['strings'])
    zh = json.loads((R / 'contracts/i18n/zh-CN.json').read_text(encoding='utf-8'))
    en = json.loads((R / 'contracts/i18n/en.json').read_text(encoding='utf-8'))
    src = ''.join((D / f).read_text(encoding='utf-8') for f in SCRIPTS)
    core = [k for k in zh if k.startswith(('nav.', 'later.', 'admin.nav.')) or k in (
        'app.name', 'app.tagline', 'app.lead', 'reminder.title', 'reminder.explainer', 'reminder.tab.upcoming', 'reminder.tab.done', 'reminder.new', 'reminder.pick_time',
        'reminder.placeholder', 'reminder.done', 'reminder.snooze', 'reminder.change', 'reminder.overdue', 'reminder.in_past', 'ext.save_article', 'ext.save_link', 'ext.save_image',
        'ext.save_selection', 'ext.later_switch', 'ext.receipt.sending', 'ext.receipt.saved', 'ext.receipt.queued', 'admin.privacy_banner')]
    assert len(core) > 40
    missing = [(k, lang) for k in core for lang, cat in (('zh', zh), ('en', en)) if cat[k] not in src and cat[k].replace("'", "\\'") not in src]
    assert not missing, missing


def test_javascript_command_core_passes_the_vectors():
    node = shutil.which('node')
    if not node:
        pytest.skip('没有 Node：安装后运行 node design/command-core.test.mjs')
    result = subprocess.run([node, 'design/command-core.test.mjs'], cwd=R, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    assert re.search(r'^\d+ passed$', result.stdout.strip()), result.stdout
