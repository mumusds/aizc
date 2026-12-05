"""可用原型的功能测试：在真的浏览器里操作 design/ 下的三个原型（网页端、管理后台、浏览器扩展）。

需要 Playwright 与一个 Chromium 系浏览器；缺任何一个时全部跳过（verify.py 会报 PARTIAL 或 NOT_RUN，不算通过）。
浏览器路径可用环境变量 ZC_CHROME 指定。原型没有后端：这里验证的是界面行为与分工，不是服务端实现。
"""
import functools
import http.server
import json
import os
import re
import shutil
import threading
from pathlib import Path

import pytest

sync_api = pytest.importorskip('playwright.sync_api', reason='没有安装 playwright')

R = Path(__file__).resolve().parents[1]
D = R / 'design'
PAGES = json.loads((D / 'pages.json').read_text(encoding='utf-8'))['pages']
FULL_NAME = '知藏 — AI 智能知识收藏系统'
ARGS = ['--no-sandbox', '--no-proxy-server', '--disable-background-networking', '--disable-component-update', '--disable-sync', '--no-first-run']


def _chrome():
    for c in (os.environ.get('ZC_CHROME'), shutil.which('google-chrome'), shutil.which('chromium'), shutil.which('chromium-browser')):
        if c and Path(c).exists():
            return c
    return None


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@pytest.fixture(scope='module')
def base():
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(_Quiet, directory=str(D)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{srv.server_address[1]}'
    srv.shutdown()


@pytest.fixture(scope='module')
def browser():
    with sync_api.sync_playwright() as p:
        exe = _chrome()
        try:
            b = p.chromium.launch(executable_path=exe, args=ARGS) if exe else p.chromium.launch(args=ARGS)
        except Exception as e:  # 没有可用的浏览器
            pytest.skip(f'启动不了浏览器：{e}')
        yield b
        b.close()


class App:
    """一个全新的浏览器上下文：本机存储是空的，原型会用演示数据重新开始。"""

    def __init__(self, browser, base, lang='zh', size=(1440, 900)):
        self.base, self.lang = base, lang
        self.ctx = browser.new_context(viewport={'width': size[0], 'height': size[1]}, accept_downloads=True)
        self.ctx.grant_permissions(['clipboard-read', 'clipboard-write'])
        self.errors = []
        self.page = self.new_page()

    def new_page(self):
        pg = self.ctx.new_page()
        pg.on('console', lambda m: self.errors.append(m.text) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: self.errors.append(str(e)))
        return pg

    def open(self, surface, route, page=None):
        pg = page or self.page
        pg.goto(f'{self.base}/{surface}/index.html?lang={self.lang}&theme=dark#{route}')
        pg.wait_for_function('window.ZC_READY === true')
        pg.wait_for_timeout(120)
        return pg

    def go(self, route, page=None):
        pg = page or self.page
        pg.evaluate('(r) => { location.hash = r; }', route)
        pg.wait_for_timeout(150)

    def cmd(self, text, page=None, enter=True):
        pg = page or self.page
        box = pg.locator('.cmd__input').first
        box.click()
        box.fill(text)
        if enter:
            box.press('Enter')
            pg.wait_for_timeout(200)
        return box

    def web(self, page=None):
        # 先等排在设置锁上的保存做完（ADR-042：原型的模型设置在一把 Web Lock 里保存）
        return json.loads((page or self.page).evaluate("() => navigator.locks.request('zc-ai-settings', () => localStorage.getItem('zc-web-v21'))"))

    def admin(self):
        return json.loads(self.page.evaluate("localStorage.getItem('zc-admin-v21')"))

    def close(self):
        self.ctx.close()


@pytest.fixture
def app(browser, base):
    a = App(browser, base)
    yield a
    errors = list(a.errors)
    a.close()
    assert not errors, errors


WEB_ROUTES = ['/home', '/search?q=向量', '/ask?q=pgvector 的索引怎么选', '/library', '/library?state=archived', '/library?state=deleted', '/item/r001', '/item/r002', '/projects', '/links', '/memos', '/memos?tab=snippet',
              '/later', '/later?tab=done', '/reminders', '/reminders?tab=done', '/vault', '/discover', '/review', '/import', '/settings/prefs', '/settings/models', '/settings/privacy', '/settings/notify',
              '/settings/rules', '/settings/tokens', '/settings/vault', '/settings/usage', '/settings/data', '/login', '/no-such-page']
ADMIN_ROUTES = ['/overview', '/users', '/users?tab=invites', '/workspaces', '/workspaces?id=w012', '/jobs', '/jobs?state=failed', '/models', '/audit', '/settings']
EXT_ROUTES = ['/popup', '/overlay', '/capture', '/options']
SURFACES = {'web': WEB_ROUTES, 'admin': ADMIN_ROUTES, 'extension': EXT_ROUTES}
WIRED = "button:not([data-act]):not([data-dialog]):not([data-file]):not(.cmd__go):not([disabled])"


# ---------------------------------------------------------------- 三个原型共通
@pytest.mark.parametrize('lang', ['zh', 'en'])
@pytest.mark.parametrize('surface', list(SURFACES))
def test_every_route_renders_cleanly(browser, base, surface, lang):
    a = App(browser, base, lang=lang)
    try:
        a.open(surface, SURFACES[surface][0])
        for route in SURFACES[surface]:
            a.go(route)
            text = a.page.inner_text('body')
            assert len(text.strip()) > 40, route
            for junk in ('undefined', 'NaN', '[object', 'null'):
                assert junk not in text, (route, junk, [ln for ln in text.split('\n') if junk in ln][:3])
            if lang == 'en' and surface != 'extension':  # 扩展原型里的“别人的网页”保留原文
                chrome_text = a.page.evaluate("() => Array.from(document.querySelectorAll('.nav a span, .btn, .seg > *, .tabs a, th, .statusbar')).map((e) => e.textContent).join('|')")
                assert not re.search(r'[一-鿿]', chrome_text.replace('中文', '')), (route, re.findall(r'[^|]*[一-鿿][^|]*', chrome_text.replace('中文', ''))[:5])
        assert not a.errors, a.errors
    finally:
        a.close()


@pytest.mark.parametrize('surface', list(SURFACES))
def test_no_dead_controls(browser, base, surface):
    """每个按钮都接了动作：带 data-act 的必须有登记的处理函数；不带的必须是表单提交、对话框按钮或命令栏自己的按钮。"""
    a = App(browser, base)
    try:
        a.open(surface, SURFACES[surface][0])
        for route in SURFACES[surface]:
            a.go(route)
            res = a.page.evaluate("""(sel) => { const known = new Set(window.ZCUI.acts());
              const dead = Array.from(document.querySelectorAll('[data-act]')).filter((e) => !known.has(e.dataset.act)).map((e) => e.dataset.act);
              const loose = Array.from(document.querySelectorAll(sel)).filter((b) => !(b.closest('form[data-submit]') && b.type !== 'button')).map((b) => b.outerHTML.slice(0, 120));
              const links = Array.from(document.querySelectorAll('a')).filter((x) => !x.getAttribute('href') && !x.dataset.act).map((x) => x.outerHTML.slice(0, 120));
              return { dead, loose, links }; }""", WIRED)
            assert res == {'dead': [], 'loose': [], 'links': []}, (route, res)
    finally:
        a.close()


@pytest.mark.parametrize('surface', list(SURFACES))
def test_clicking_every_control_raises_no_errors(browser, base, surface):
    """把每个路由上每个看得见的控件都真的点一遍（确认类对话框点主操作），不能有脚本错误，也不能冒出 undefined、NaN。"""
    skip = {'logout', 'reset', 'ext.reset', 'lang', 'theme'}  # 这几个会清掉现场，另有用例覆盖
    a = App(browser, base)
    pg, clicks, tick = a.page, 0, 0
    try:
        for route in SURFACES[surface]:
            a.open(surface, route)
            for i in range(pg.locator('[data-act]').count()):
                tick += 1  # 换一个查询串，保证真的重新加载，而不是只改 # 后面
                pg.goto(f'{base}/{surface}/index.html?lang=zh&theme=dark&n={tick}#{route}')
                pg.wait_for_function('window.ZC_READY === true')
                pg.wait_for_timeout(100)
                el = pg.locator('[data-act]').nth(i)
                if i >= pg.locator('[data-act]').count() or not el.is_visible():
                    continue
                act = el.get_attribute('data-act')
                if act in skip or el.get_attribute('aria-disabled') == 'true':
                    continue
                a.errors.clear()
                try:
                    el.click(timeout=2000, no_wait_after=True)
                except sync_api.TimeoutError:
                    continue  # 被浮层盖住的控件：人也点不到，先关浮层
                clicks += 1
                pg.wait_for_timeout(90)
                for _ in range(3):
                    if pg.locator('.scrim-dialog').count():
                        try:
                            pg.locator('.scrim-dialog [data-dialog]').last.click(timeout=1000)
                        except sync_api.TimeoutError:
                            pg.keyboard.press('Escape')
                        pg.wait_for_timeout(110)
                if pg.locator('.scrim-dialog').count():
                    pg.locator('.scrim-dialog [data-dialog=""]').first.click()
                if pg.url.startswith(base):
                    text = pg.inner_text('body')
                    assert not [j for j in ('undefined', 'NaN', '[object') if j in text], (route, act)
                assert not a.errors, (route, act, a.errors)
        assert clicks > {'web': 350, 'admin': 60, 'extension': 35}[surface], clicks
    finally:
        a.close()


def test_registered_pages_open(browser, base):
    """pages.json 登记的每个页面都能按登记的地址打开，标题对得上。"""
    for p in PAGES:
        a = App(browser, base, lang=p.get('lang', 'zh'), size=tuple(p['viewport']))
        try:
            a.page.goto(f"{base}/{p['file']}?lang={p.get('lang', 'zh')}&theme=dark#{p['route']}")
            a.page.wait_for_function('window.ZC_READY === true')
            assert a.page.locator('body').inner_text().strip(), p['id']
            assert not a.errors, (p['id'], a.errors)
        finally:
            a.close()


# ---------------------------------------------------------------- 网页端
def test_name_and_tagline(app):
    pg = app.open('web', '/home')
    assert pg.title().endswith(FULL_NAME)
    assert re.sub(r'\s+', ' ', pg.inner_text('.wordmark')).strip() == FULL_NAME
    lead = pg.inner_text('.lead')
    assert lead.startswith('随手存，随时找。') and '存进去' not in pg.inner_text('body')
    nav = [x.strip() for x in pg.locator('.rail .nav a span').all_inner_texts()]
    assert nav[:10] == ['首页', '资料库', '开源', '网址', '备忘', '待看', '提醒', '保险箱', '发现', '回顾']
    pg.click('.statusbar [data-act=about]')  # 状态栏说明这是原型，并能去另外两个原型
    about = pg.locator('.dialog')
    assert '没有后端' in about.inner_text() and [x.get_attribute('href') for x in about.locator('a.btn').all()] == ['../extension/index.html', '../admin/index.html', '../index.html']
    pg.click('.dialog [data-dialog="ok"]')


def test_command_bar_saves_a_link_with_note_and_merges_duplicates(app):
    pg = app.open('web', '/home')
    box = app.cmd('ai 编程 https://github.com/acme/demo-repo', enter=False)
    assert pg.locator('.cmd').first.get_attribute('data-mode') == 'save'
    box.press('Enter')
    pg.wait_for_timeout(200)
    it = next(x for x in app.web()['items'] if x.get('url') == 'https://github.com/acme/demo-repo')
    assert it['type'] == 'project' and it['title'] == 'acme/demo-repo' and it['note'] == 'ai 编程'
    assert 'acme/demo-repo' in pg.inner_text('body')
    app.cmd('好用 #工具 https://github.com/acme/demo-repo')
    same = [x for x in app.web()['items'] if x.get('url') == 'https://github.com/acme/demo-repo']
    assert len(same) == 1 and '好用' in same[0]['note'] and any(t['t'] == '工具' for t in same[0]['tags'])
    pg.wait_for_timeout(4200)  # 后台整理的几个阶段走完
    assert next(x for x in app.web()['items'] if x['id'] == it['id'])['proc'] == 'ready'


def test_slash_menu_lists_all_commands_and_filters(app):
    pg = app.open('web', '/home')
    box = app.cmd('/', enter=False)
    assert pg.locator('.menu__item[role=option]').count() == 15
    box.fill('/ka')  # 拼音前缀
    assert pg.locator('.menu__item[role=option]').first.locator('.menu__name').inner_text() == '开源'
    box.press('Enter')
    assert box.input_value() == '/开源 '  # 没打全：回车只是补全
    box.fill('/g')
    box.press('Tab')
    assert box.input_value() == '/开源 '
    box.fill('/zzz')
    assert '没有匹配的命令' in pg.inner_text('.menu')
    box.press('Escape')
    assert pg.locator('.menu').first.is_hidden()
    box.fill('/ky')  # 打全了一个别名：回车直接执行
    box.press('Enter')
    pg.wait_for_timeout(200)
    assert '/projects' in pg.url


def test_search_ask_and_shortcuts(app):
    pg = app.open('web', '/library')
    pg.keyboard.press('/')
    assert pg.evaluate("document.activeElement.classList.contains('cmd__input')")
    app.cmd('向量')
    assert '/search' in pg.url and pg.locator('.row').count() >= 2 and pg.locator('mark').count() >= 1
    app.cmd('/问 pgvector 怎么建索引')
    assert '/ask' in pg.url
    answer = pg.inner_text('#view')
    assert '用 pgvector 做语义检索' in answer and '正式环境' in answer  # 列出了引用的收藏，并且说明原型不会真的调用模型
    app.cmd('/排行')
    assert '/projects' in pg.url
    app.cmd('/网址 docs')
    assert '/links' in pg.url and pg.locator('.row').count() == 2


def test_memo_add_edit_delete(app):
    pg = app.open('web', '/memos')
    pg.fill('form[data-submit="memo.new"] textarea', '测试备忘：周五前把清单发出去')
    pg.click('form[data-submit="memo.new"] button')
    first = pg.locator('.memo').first
    assert '测试备忘' in first.inner_text() and '提醒' not in first.inner_text()
    first.get_by_text('修改').click()
    pg.fill('.dialog textarea', '改过的备忘')
    pg.click('.dialog [data-dialog="ok"]')
    assert '改过的备忘' in pg.locator('.memo').first.inner_text()
    pg.locator('.memo').first.get_by_text('删除').click()
    assert '改过的备忘' not in pg.inner_text('.page')
    pg.locator('.toast button').click()  # 撤销
    assert '改过的备忘' in pg.inner_text('.page')
    app.cmd('/备忘 命令栏记的一条')
    assert any(x['title'] == '命令栏记的一条' and x.get('subtype') == 'memo' for x in app.web()['items'])


def test_short_text_enter_memo_is_shown_before_enter(app):
    """设置为短文本回车存为备忘时：回车前模式标签就是“备忘”，Tab 在备忘与搜索之间切换，回车存为备忘；设置只改第 5 条（D06、R037、ADR-013）。"""
    pg = app.open('web', '/settings/prefs')
    pg.locator('[data-act="pref.enter"][data-v="memo"]').click()
    assert app.web()['prefs']['shortEnter'] == 'memo'
    app.go('/home')
    bar = pg.locator('.cmd').first
    box = app.cmd('周会想到的点子', enter=False)
    assert bar.get_attribute('data-mode') == 'memo' and '备忘' in pg.locator('.cmd__mode').first.inner_text()
    box.press('Tab')
    assert bar.get_attribute('data-mode') == 'search'
    box.press('Tab')
    assert bar.get_attribute('data-mode') == 'memo'
    box.press('Enter')
    pg.wait_for_timeout(200)
    assert any(x['title'] == '周会想到的点子' and x.get('subtype') == 'memo' for x in app.web()['items'])
    app.cmd('pgvector 怎么建索引？', enter=False)
    assert bar.get_attribute('data-mode') == 'ask'


def test_first_secret_without_vault_saves_nothing_when_setup_is_cancelled(app):
    """保险箱还没设置时命中自动加密：先设置主密码；取消设置就什么都不存，文字留在命令栏（ADR-013）。"""
    pg = app.open('web', '/settings/vault')
    pg.locator('[data-act="vault.reset"]').first.click()
    pg.locator('.dialog .btn--danger').click()
    pg.wait_for_timeout(200)
    assert not app.web()['vault'].get('keys')
    app.go('/home')
    text = 'root Sup3r#Secret9 测试机'
    box = app.cmd(text, enter=False)
    box.press('Enter')
    pg.wait_for_timeout(300)
    assert pg.locator('.dialog').count() == 1  # 设置主密码的对话框
    pg.locator('.dialog .dialog__foot [data-dialog=""]').click()
    pg.wait_for_timeout(300)
    assert pg.locator('.dialog').count() == 0
    assert app.web()['vault']['items'] == [] and 'Sup3r#Secret9' not in pg.evaluate("localStorage.getItem('zc-web-v21')")
    assert pg.locator('.cmd__input').first.input_value() == text
    assert pg.locator('.cmd').first.get_attribute('data-mode') == 'secret'


def test_later_is_only_unread_and_read(app):
    """待看只有“未看”“已看”两个状态，不带提醒。"""
    pg = app.open('web', '/home')
    app.cmd('/待看 https://example.org/essays/slow-reading')
    it = next(x for x in app.web()['items'] if x.get('url') == 'https://example.org/essays/slow-reading')
    assert it['later'] and it['later']['done'] is None and set(it['later']) == {'at', 'done'}
    app.go('/later')
    assert [x.strip() for x in pg.locator('.seg button').all_inner_texts()] == ['未看 5', '已看 1']
    rows = pg.locator('.page .row')
    assert rows.count() == 5
    for text in rows.all_inner_texts():
        assert '提醒' not in text and 'Remind' not in text
    assert pg.locator('.page [data-act^="rem."]').count() == 0 and pg.locator('.page input[type=datetime-local]').count() == 0
    rows.first.get_by_text('标为已看').click()
    assert [x.strip() for x in pg.locator('.seg button').all_inner_texts()] == ['未看 4', '已看 2']
    app.go('/later?tab=done')
    pg.locator('.page .row').first.get_by_text('移回未看').click()
    assert [x.strip() for x in pg.locator('.seg button').all_inner_texts()] == ['未看 5', '已看 1']
    pg.locator('.page .row').first.get_by_text('移出').click()
    assert [x.strip() for x in pg.locator('.seg button').all_inner_texts()] == ['未看 5', '已看 0']
    # 阅读页与项目页上只有“待看”开关，没有提醒入口
    for rid in ('r001', 'r002'):
        app.go(f'/item/{rid}')
        assert pg.locator('[data-act="later.add"], [data-act="later.done"], [data-act="later.undone"], [data-act="later.remove"]').count() >= 1
        assert pg.locator('#view [data-act^="rem."]').count() == 0 and '提醒' not in pg.inner_text('#view .reader article')


def test_reminder_is_standalone(app):
    """提醒是独立的一条：一个时间加一段文字，不挂在收藏、备忘、待看上。"""
    pg = app.open('web', '/home')
    app.cmd('/提醒 明天下午三点 给服务器续费')
    m = next(x for x in app.web()['reminders'] if x['content'] == '给服务器续费')
    assert set(m) == {'id', 'content', 'at', 'state', 'source'} and m['state'] == 'scheduled'
    hour = pg.evaluate('(t) => { const d = new Date(t), n = new Date(); return [d.getHours(), d.getMinutes(), Math.round((new Date(d).setHours(0,0,0,0) - new Date(n).setHours(0,0,0,0)) / 864e5)]; }', m['at'])
    assert hour == [15, 0, 1]
    app.go('/reminders')
    assert '给服务器续费' in pg.inner_text('.page')
    form = pg.locator('form[data-submit="rem.new"]').first
    form.locator('input[name=text]').fill('这句话里没有时间')
    form.locator('button').first.click()
    assert '给服务器续费' in pg.inner_text('.page') and not any(x['content'] == '这句话里没有时间' for x in app.web()['reminders'])
    assert '没看懂时间' in pg.inner_text('.dialog .dialog__err')  # 说明为什么没存，并让人直接选时间
    assert pg.locator('.dialog input').count() == 2  # 只有内容与时间两项，没有“关联到某条收藏”
    pg.click('.dialog [data-dialog=""]')
    before = len(app.web()['reminders'])
    form = pg.locator('form[data-submit="rem.new"]').first
    form.locator('input[name=text]').fill('30分钟后 关火')
    form.locator('button').first.click()
    assert len(app.web()['reminders']) == before + 1
    row = pg.locator('.page .row', has_text='给服务器续费')
    row.get_by_text('完成').click()
    assert next(x for x in app.web()['reminders'] if x['content'] == '给服务器续费')['state'] == 'done'
    app.go('/reminders?tab=done')
    assert '给服务器续费' in pg.inner_text('.page')
    assert all('resource' not in k for x in app.web()['reminders'] for k in x)


def test_due_reminder_becomes_a_notification(app):
    pg = app.open('web', '/reminders')
    pg.evaluate("() => { const s = WEB.S(); s.reminders.push({ id: 'due1', content: '到点测试', at: Date.now() - 1000, state: 'scheduled', source: '' }); WEB.save(); }")
    pg.wait_for_timeout(6500)
    s = app.web()
    assert next(x for x in s['reminders'] if x['id'] == 'due1')['state'] == 'sent'
    assert any('到点测试' in n['title'] for n in s['notifications'])


def test_vault_encrypts_on_this_device(app):
    pg = app.open('web', '/home')
    box = app.cmd('root Sup3r#Secret9 测试机', enter=False)
    assert pg.locator('.cmd').first.get_attribute('data-mode') == 'secret'
    assert pg.locator('.cmd__hint').first.is_visible()
    box.press('Enter')
    pg.wait_for_timeout(600)
    raw = pg.evaluate("localStorage.getItem('zc-web-v21')")
    assert 'Sup3r#Secret9' not in raw  # 明文没有落到存储里
    v = app.web()['vault']
    assert v['items'][0]['auto'] is True and set(v['items'][0]) >= {'eph', 'iv', 'ct', 'label', 'kinds'}
    assert 'Sup3r' not in v['items'][0]['label']
    app.go('/vault')
    assert '已上锁' in pg.inner_text('.page')
    pg.fill('form[data-submit="vault.unlock"] input[name=pw]', 'wrong-password')
    pg.click('form[data-submit="vault.unlock"] button.btn--primary')
    pg.wait_for_timeout(900)
    assert '已上锁' in pg.inner_text('.page')
    pg.fill('form[data-submit="vault.unlock"] input[name=pw]', 'zhicang-demo')
    pg.click('form[data-submit="vault.unlock"] button.btn--primary')
    pg.wait_for_timeout(900)
    pg.locator('.page .row').first.locator('[role=link]').click()
    pg.get_by_role('button', name='显示').click()
    pg.wait_for_timeout(300)
    assert 'Sup3r#Secret9' in pg.inner_text('#plain')
    pg.click('[data-act="vault.lock"]')
    assert '已上锁' in pg.inner_text('.page')


def test_library_filters_batch_and_trash(app):
    pg = app.open('web', '/library')
    total = pg.locator('.page .row').count()
    pg.locator('.chip', has_text='开源').first.click()
    pg.wait_for_timeout(200)
    assert 0 < pg.locator('.page .row').count() < total
    app.go('/library')
    pg.locator('.page .row .check').nth(0).click()
    pg.locator('.page .row .check').nth(1).click()
    pg.get_by_role('button', name='归档').first.click()
    assert sum(1 for x in app.web()['items'] if x['state'] == 'archived') == 3
    app.go('/item/r005')
    pg.get_by_role('button', name='删除').first.click()
    if pg.locator('.dialog').count():
        pg.locator('.dialog .btn--danger, .dialog .btn--primary').first.click()
    assert next(x for x in app.web()['items'] if x['id'] == 'r005')['state'] == 'deleted'


def test_reader_tags_notes_and_annotations(app):
    pg = app.open('web', '/item/r002')
    assert pg.locator('.code').count() >= 2 and 'CREATE INDEX' in pg.inner_text('#view')
    pg.locator('.toc [data-act=toc]').nth(2).click()  # 目录能跳到对应小节
    pg.click('[data-act="tag.add"]')
    pg.fill('.dialog input', '测试标签')
    pg.click('.dialog [data-dialog="ok"]')
    assert any(t['t'] == '测试标签' for t in next(x for x in app.web()['items'] if x['id'] == 'r002')['tags'])
    pg.click('[data-act="note.edit"]')
    pg.fill('.dialog textarea', '读完了，结论可以直接用')
    pg.click('.dialog [data-dialog="ok"]')
    assert next(x for x in app.web()['items'] if x['id'] == 'r002')['note'] == '读完了，结论可以直接用'


def test_settings_sections_work(app):
    pg = app.open('web', '/settings/tokens')
    pg.click('[data-act="tok.add"]')
    pg.fill('.dialog input[name=name]', '测试令牌')
    pg.click('.dialog [data-dialog="ok"]')
    pg.wait_for_timeout(200)
    shown = pg.inner_text('.dialog .token')
    assert shown.startswith('zct_') and len(shown) > 30
    pg.click('.dialog [data-dialog="ok"]')
    s = app.web()
    assert any(t['name'] == '测试令牌' for t in s['tokens']) and shown not in json.dumps(s)  # 令牌只显示一次，不存明文
    pg.locator('[data-act="sess.del"]').first.click()
    if pg.locator('.dialog').count():
        pg.locator('.dialog .btn--danger, .dialog .btn--primary').first.click()
    assert len(app.web()['sessions']) == 2
    app.go('/settings/rules')
    pg.click('[data-act="rule.add"]')
    pg.fill('.dialog input[name=name]', '测试规则')
    pg.fill('.dialog input[name=value]', 'example.org')
    pg.fill('.dialog input[name=arg]', '示例')
    pg.click('.dialog [data-dialog="ok"]')
    assert any(r['name'] == '测试规则' for r in app.web()['rules'])
    app.go('/settings/privacy')
    pg.locator('[data-act="pref.remote"]').first.click()
    if pg.locator('.dialog').count():
        pg.locator('.dialog .btn--danger, .dialog .btn--primary').first.click()
    assert app.web()['prefs']['remoteOn'] is False
    app.go('/settings/data')
    with pg.expect_download() as dl:
        pg.locator('[data-act="export"]').first.click()
    assert dl.value.suggested_filename.startswith('zhicang')
    app.go('/settings/prefs')
    pg.locator('[data-act="pref.theme"][data-v="light"]').click()
    assert pg.evaluate('document.documentElement.dataset.theme') == 'light'


def test_the_daily_budget_takes_an_amount_with_at_most_two_decimals(app):
    """ADR-030：预算是 0 到 1,000,000 美元、至多两位小数的金额，或者不设（null）；不合规的提示错误，原来的预算不变。
    回车与点“保存”走同一条校验；留空就是不设，界面显示“未设置”而不是 $0.00。"""
    pg = app.open('web', '/settings/models')
    assert app.web()['prefs']['budget'] == 2

    def enter(value, by_key=False):
        pg.locator('[data-act="budget"]').first.click()
        pg.fill('.dialog [name="v"]', value)
        if by_key:
            pg.press('.dialog [name="v"]', 'Enter')
        else:
            pg.click('.dialog [data-dialog="ok"]')
        pg.wait_for_timeout(100)

    for bad in ('0.295', '1000001', '-1', '1e3', '0.29.1'):
        enter(bad)
        assert pg.locator('.dialog__err').inner_text().strip(), bad
        pg.click('.dialog [data-dialog=""]')
        assert app.web()['prefs']['budget'] == 2, bad
    for value, by_key, want in (('0.29', True, 0.29), ('1000000', False, 1000000), ('0', True, 0)):
        enter(value, by_key)
        assert not pg.locator('.dialog').count(), value
        assert app.web()['prefs']['budget'] == want, value
    enter('', True)
    assert app.web()['prefs']['budget'] is None
    assert '未设置' in pg.inner_text('.page') and '$0.00' not in pg.inner_text('.page').replace('$0.42', '')
    pg.locator('[data-act="budget"]').first.click()
    assert pg.input_value('.dialog [name="v"]') == ''


def reload_with(app, pg, script):
    """改本机存储里的原型数据（另一个标签页或旧版原型存下的），再重新打开页面。"""
    pg.evaluate("() => { const s = JSON.parse(localStorage.getItem('zc-web-v21'));" + script + " localStorage.setItem('zc-web-v21', JSON.stringify(s)); }")
    pg.reload()
    pg.wait_for_function('window.ZC_READY === true')
    pg.wait_for_timeout(120)


def entry(app, pid):
    return next(p for p in app.web()['providers'] if p['id'] == pid)


def settle(pg):
    """等这一页排在设置锁上的保存做完，页面已按结果重画（原型的保存在 Web Lock 里依次执行，见 ADR-042 第 8 条）。"""
    pg.evaluate("() => navigator.locks.request('zc-ai-settings', () => null)")


def test_model_entries_prices_probes_and_retired_models(app):
    """ADR-042：模型分区。云端条目填价格；测试先确认这一次最多花多少，取消就什么也不发，提交的就是显示的金额；本机条目
    不计费，直接测试；测试完成后状态从“未测试”变成“正常”，记下检查时间；实例撤下的本机模型标出来、不能启用、不能测试，
    还启用着时挡住本页别的保存，停用就好；替身条目标出来；本机模型从实例的清单里选，也能删；“使用 AI 生成”关着时
    生成条目不能测试；最多 20 个条目；表空时写“还没有”。"""
    pg = app.open('web', '/settings/models')
    pg.click('[data-act="prov.add"]')
    pg.fill('.dialog [name=name]', '另一个云端')
    pg.fill('.dialog [name=url]', 'https://api.example.org/v1')
    pg.fill('.dialog [name=model]', 'example-small')
    for bad in ('0.12345', '10000.01', '-1', '1e3'):
        pg.fill('.dialog [name=inp]', bad)
        pg.click('.dialog [data-dialog="ok"]')
        assert pg.locator('.dialog__err').inner_text().strip(), bad
    pg.fill('.dialog [name=inp]', '0.1234')
    pg.click('.dialog [data-dialog="ok"]')
    new = next(p for p in app.web()['providers'] if p['name'] == '另一个云端')
    assert (new['inPrice'], new['outPrice'], new['ok'], new['type']) == (0.1234, None, None, 'openai_compatible')
    assert '价格未填' in pg.locator('tr', has_text='另一个云端').inner_text()
    unpriced = pg.locator(f'[data-act="prov.test"][data-id="{new["id"]}"]')
    assert unpriced.is_disabled() and unpriced.get_attribute('title')

    test = pg.locator('[data-act="prov.test"][data-id="p3"]')
    test.click()
    assert pg.input_value('.dialog [name=max]') == '0.01' and 'example-large' in pg.inner_text('.dialog')
    assert '实际费用会超出这个金额' in pg.inner_text('.dialog')  # 上限是按所填价格估的（R1-03）
    pg.click('.dialog [data-dialog=""]')
    assert not app.web().get('probes')  # 取消：什么也没发
    test.click()
    for bad in ('0', '1.01', '0.005'):
        pg.fill('.dialog [name=max]', bad)
        pg.click('.dialog [data-dialog="ok"]')
        assert pg.locator('.dialog__err').inner_text().strip(), bad
    pg.fill('.dialog [name=max]', '0.05')
    pg.click('.dialog [data-dialog="ok"]')
    assert [(x['provider'], x['max_cost']) for x in app.web()['probes']] == [('p3', 0.05)]
    pg.locator('[data-act="prov.test"][data-id="p1"]').click()
    assert not pg.locator('.dialog').count()
    assert app.web()['probes'][-1]['provider'] == 'p1' and app.web()['probes'][-1]['max_cost'] == 0

    # 从“未测试”开始：补上价格，测试完成后变成“正常”，记下检查时间。
    pg.click(f'[data-act="prov.edit"][data-id="{new["id"]}"]')
    pg.fill('.dialog [name=outp]', '0.5')
    pg.click('.dialog [data-dialog="ok"]')
    settle(pg)
    row = pg.locator('tr', has_text='另一个云端')
    assert '未测试' in row.inner_text() and '检查于' not in row.inner_text()
    pg.click(f'[data-act="prov.test"][data-id="{new["id"]}"]')
    pg.click('.dialog [data-dialog="ok"]')
    pg.wait_for_timeout(900)
    assert (entry(app, new['id'])['ok'], bool(entry(app, new['id']).get('checked'))) == (True, True)
    assert '正常' in row.inner_text() and '检查于' in row.inner_text()

    old = pg.locator('tr', has_text='旧的本机生成')
    assert '已撤下' in old.inner_text() and old.locator('[data-act="prov.test"]').is_disabled()
    old.locator('[data-act="prov.toggle"]').click()
    assert entry(app, 'p5')['enabled'] is False
    assert '旧的本机生成' not in pg.locator('select[data-k="private"]').inner_text()

    reload_with(app, pg, """s.providers.find((p) => p.id === 'p5').enabled = true;
      s.providers.push({ id: 'pf', name: '计数模型', location: 'remote', role: 'generation', model: 'fake-count', url: '', type: 'fake', enabled: true, ok: null, inPrice: 1, outPrice: 1 });""")
    assert '先停用它' in pg.inner_text('.page')
    badge = pg.locator('tr', has_text='计数模型').locator('.tag')
    assert badge.inner_text() == '替身' and badge.get_attribute('title') == '测试用的替身模型，不连接任何地方。'
    assert not pg.locator('tr', has_text='云端模型').locator('.tag').count()
    pg.locator('[data-act="budget"]').click()
    pg.locator('[data-act="pref.ai"]').click()
    assert not pg.locator('.dialog').count() and (app.web()['prefs']['budget'], app.web()['prefs']['aiOn']) == (2, True)
    pg.locator('tr', has_text='旧的本机生成').locator('[data-act="prov.toggle"]').click()
    settle(pg)
    assert '先停用它' not in pg.inner_text('.page')
    pg.locator('[data-act="pref.ai"]').click()
    assert app.web()['prefs']['aiOn'] is False
    assert pg.locator('[data-act="prov.test"][data-id="p3"]').is_disabled()
    assert not pg.locator('[data-act="prov.test"][data-id="p1"]').is_disabled()  # 嵌入不受它管

    pg.click('[data-act="prov.host"]')
    assert pg.locator('.dialog select[name=h] option').all_inner_texts() == ['生成 · qwen2.5:3b · ollama · http://127.0.0.1:11434/v1']
    pg.click('.dialog [data-dialog="ok"]')
    added = app.web()['providers'][-1]
    assert (added['location'], added['role'], added['model'], added['name']) == ('host', 'generation', 'qwen2.5:3b', 'qwen2.5:3b')
    assert (added['url'], added['type']) == ('http://127.0.0.1:11434/v1', 'ollama')
    assert not pg.locator('[data-act="prov.host"]').count()
    assert not pg.locator('[data-act="prov.del"][data-id="p4"]').count()  # 连接器条目归 T052
    pg.locator(f'[data-act="prov.del"][data-id="{added["id"]}"]').click()  # 本机条目也能删，删了就能再加
    assert all(p['id'] != added['id'] for p in app.web()['providers']) and pg.locator('[data-act="prov.host"]').count()

    reload_with(app, pg, """for (let i = s.providers.length; i < 20; i++) s.providers.push({ id: 'x' + i, name: '条目' + i, location: 'remote', role: 'generation', model: 'm' + i, url: 'https://api.example.com/v1', type: 'openai_compatible', enabled: false, ok: null, inPrice: null, outPrice: null });""")
    assert pg.locator('[data-act="prov.add"]').is_disabled() and '最多 20 个' in pg.inner_text('.page')
    pg.locator('[data-act="prov.del"][data-id="x19"]').click()
    assert len(app.web()['providers']) == 19 and not pg.locator('[data-act="prov.add"]').is_disabled()

    reload_with(app, pg, "s.providers = []; Object.keys(s.routing).forEach((k) => { s.routing[k] = null; });")
    assert pg.locator('.panel', has_text='添加云端模型').locator('tbody').inner_text().strip() == '还没有'


def test_the_budget_row_explains_spend_of_unknown_cost(app):
    """ADR-042：每日预算一行。费用未知、按上限计入的调用一行；今天有一次没有上限、费用至今不明的调用时，设了预算就说
    云端调用暂停到什么时候，没设预算就先说清设了会怎样；预算用完一行。"""
    pg = app.open('web', '/settings/models')
    budget = lambda: pg.locator('.setrow', has_text='云端模型每日预算').inner_text()  # noqa: E731
    assert '费用未知' not in budget() and '价格未知' not in budget()
    reload_with(app, pg, "Object.assign(s.prefs, { budget: null, spent: 0.1, spentUnknown: true, spentUnbounded: true });")
    assert '现在设预算，云端模型会暂停调用' in budget() and '按上限计入' in budget()
    reload_with(app, pg, "Object.assign(s.prefs, { budget: 2, spentUnknown: false, spentUnbounded: true });")
    assert '算不出预算还剩多少：云端模型暂停调用' in budget() and '按上限计入' not in budget()
    reload_with(app, pg, "Object.assign(s.prefs, { spent: 2.5, spentUnknown: true, spentUnbounded: false });")
    assert '$2.50 / $2.00' in budget() and '按上限计入' in budget() and '今天的预算已用完' in budget() and '价格未知' not in budget()


def test_retired_models_are_switched_off_together(app):
    """ADR-042：两条启用着的撤下条目也不会把页面锁死：停用其中一条（或“停用全部撤下的模型”）就在同一次保存里一并停用，
    指向它们的槽位保持原样，随后可以改预算；删除其中一条时，其余的同样一并停用。"""
    pg = app.open('web', '/settings/models')
    reload_with(app, pg, """s.providers.find((p) => p.id === 'p5').enabled = true; s.routing.private = 'p5';
      s.providers.push({ id: 'p6', name: '旧的本机重排', location: 'host', role: 'rerank', model: 'bge-reranker-base', url: 'http://127.0.0.1:8082/v1', type: 'local_tei', enabled: true, ok: true });""")
    assert pg.locator('.note--warn').count() == 2
    pg.locator('[data-act="budget"]').click()
    assert not pg.locator('.dialog').count()  # 还启用着：挡住
    pg.locator('tr', has_text='旧的本机生成').locator('[data-act="prov.toggle"]').click()
    assert (entry(app, 'p5')['enabled'], entry(app, 'p6')['enabled']) == (False, False)
    assert app.web()['routing']['private'] == 'p5' and not pg.locator('.note--warn').count()
    pg.locator('[data-act="budget"]').click()
    pg.fill('.dialog [name=v]', '3')
    pg.click('.dialog [data-dialog="ok"]')
    assert app.web()['prefs']['budget'] == 3

    reload_with(app, pg, "s.providers.find((p) => p.id === 'p5').enabled = true; s.providers.find((p) => p.id === 'p6').enabled = true;")
    pg.click('[data-act="prov.retire"]')
    assert (entry(app, 'p5')['enabled'], entry(app, 'p6')['enabled']) == (False, False)
    reload_with(app, pg, "s.providers.find((p) => p.id === 'p5').enabled = true; s.providers.find((p) => p.id === 'p6').enabled = true;")
    pg.locator('[data-act="prov.del"][data-id="p6"]').click()
    assert all(p['id'] != 'p6' for p in app.web()['providers']) and entry(app, 'p5')['enabled'] is False
    # 槽位离开撤下的条目以后，它就不再是选项（服务端不接受新指向撤下的条目）。
    assert '旧的本机生成' in pg.locator('select[data-k="private"]').inner_text()
    pg.select_option('select[data-k="private"]', '')
    assert app.web()['routing']['private'] is None
    assert '旧的本机生成' not in pg.locator('select[data-k="private"]').inner_text()


def test_a_host_model_is_matched_on_its_address_adapter_role_and_name(app):
    """ADR-042：本机条目与实例清单按地址、适配器、用途、模型名四项比。清单里只改了地址、或只改了适配器，原来的条目就是
    撤下的，新的那一条可以添加；同名的两条在选项里以适配器与地址区分。"""
    pg = app.open('web', '/settings/models')
    reload_with(app, pg, """s.hostModels[0].url = 'http://127.0.0.1:9081/v1'; s.hostModels[1].type = 'tei_v2';
      s.hostModels.push({ role: 'embedding', model: 'Qwen3-Embedding-0.6B', url: 'http://127.0.0.1:9082/v1', type: 'local_tei' });""")
    assert '已撤下' in pg.locator('tr', has_text='本机嵌入').inner_text()
    assert '已撤下' in pg.locator('tr', has_text='本机重排').inner_text()
    pg.click('[data-act="prov.host"]')
    assert not pg.locator('.dialog').count() and '先停用已撤下的本机模型' in pg.inner_text('.toasts')
    pg.click('[data-act="prov.retire"]')
    settle(pg)
    pg.click('[data-act="prov.host"]')
    assert pg.locator('.dialog select[name=h] option').all_inner_texts() == [
        '嵌入 · Qwen3-Embedding-0.6B · local_tei · http://127.0.0.1:9081/v1',
        '重排 · bge-reranker-v2-m3 · tei_v2 · http://127.0.0.1:8082/v1',
        '生成 · qwen2.5:3b · ollama · http://127.0.0.1:11434/v1',
        '嵌入 · Qwen3-Embedding-0.6B · local_tei · http://127.0.0.1:9082/v1',
    ]
    pg.select_option('.dialog select[name=h]', '3')
    pg.click('.dialog [data-dialog="ok"]')
    added = app.web()['providers'][-1]
    assert (added['url'], added['type'], added['role']) == ('http://127.0.0.1:9082/v1', 'local_tei', 'embedding')
    assert '已撤下' not in pg.locator('tr', has_text=added['name']).last.inner_text()


def test_a_save_after_another_page_saved_is_not_made(app):
    """ADR-042：每次保存带上读到的版本。另一个页面先保存过，这次就不保存（412）：重读设置，提示再改一次，不自动重放。"""
    pg = app.open('web', '/settings/models')
    other = app.open('web', '/settings/models', page=app.new_page())
    pg.locator('[data-act="budget"]').click()
    pg.fill('.dialog [name=v]', '7')
    other.locator('[data-act="pref.ai"]').click()  # 另一个页面关掉了 AI 生成
    assert app.web(other)['prefs']['aiOn'] is False
    pg.click('.dialog [data-dialog="ok"]')
    settle(pg)
    assert '设置刚在别处改过' in pg.inner_text('.toasts')
    state = app.web()
    assert (state['prefs']['budget'], state['prefs']['aiOn']) == (2, False)
    assert pg.locator('[data-act="pref.ai"]').get_attribute('aria-checked') == 'false'  # 显示的是重读后的
    pg.locator('[data-act="budget"]').click()
    pg.fill('.dialog [name=v]', '7')
    pg.click('.dialog [data-dialog="ok"]')
    assert (app.web()['prefs']['budget'], app.web()['prefs']['aiOn']) == (7, False)
    assert app.web()['aiRev'] == 3


def test_a_probe_is_sent_once_and_judged_on_the_version_confirmed(app):
    """ADR-042：没有收到回应时确认框留着、金额锁定，测试在后台完成了也不关掉它；恢复后原样重发，先按键取回原来的
    那一个，即使条目已经改了；确认之前条目变了（另一个页面换了密钥），提示重新确认并用新的条目重开；测试中条目变了，
    结果作废、状态不变；预算不够这一次的上限，或今天有费用无上限的调用，没测完、状态不变。"""
    pg = app.open('web', '/settings/models')
    pg.click('[data-act="prov.test"][data-id="p3"]')
    pg.fill('.dialog [name=max]', '0.03')
    app.ctx.set_offline(True)
    pg.click('.dialog [data-dialog="ok"]')
    settle(pg)
    assert '不知道这次测试发出去没有' in pg.locator('.dialog__err').inner_text()
    pg.wait_for_timeout(900)  # 那一次在后台完成了
    assert pg.locator('.dialog').count() and pg.locator('.dialog [name=max]').evaluate('(el) => el.readOnly')
    pg.click('.dialog [data-dialog="ok"]')
    settle(pg)
    assert pg.locator('.dialog').count()
    pg.evaluate("WEB.S().providers.find((p) => p.id === 'p3').inPrice = 0.6; WEB.save()")  # 重发之前条目改了价
    app.ctx.set_offline(False)
    pg.click('.dialog [data-dialog="ok"]')
    settle(pg)
    assert not pg.locator('.dialog').count() and '这个模型刚被改过' not in pg.inner_text('.toasts')
    assert [(x['provider'], x['max_cost']) for x in app.web()['probes']] == [('p3', 0.03)]  # 重发三次，只有一个
    pg.evaluate("WEB.S().providers.find((p) => p.id === 'p3').inPrice = 0.5; WEB.save()")

    other = app.open('web', '/settings/models', page=app.new_page())
    pg.evaluate("WEB.S().providers.find((p) => p.id === 'p3').ok = null; WEB.save()")
    pg.click('[data-act="prov.test"][data-id="p3"]')
    other.click('[data-act="prov.edit"][data-id="p3"]')  # 另一个页面换了一把密钥：确认作废
    other.fill('.dialog [name=key]', 'sk-another')
    other.click('.dialog [data-dialog="ok"]')
    settle(other)
    pg.click('.dialog [data-dialog="ok"]')
    settle(pg)
    assert '这个模型刚被改过' in pg.inner_text('.toasts') and len(app.web()['probes']) == 1
    assert pg.locator('.dialog').count()  # 用新的条目重新打开
    pg.click('.dialog [data-dialog="ok"]')
    assert len(app.web()['probes']) == 2
    pg.evaluate("WEB.S().providers.find((p) => p.id === 'p3').keyVer = 'replaced'; WEB.save()")  # 测试中又换了密钥
    pg.wait_for_timeout(900)
    assert '测试时模型被改过，结果作废' in pg.inner_text('.toasts') and entry(app, 'p3')['ok'] is None

    for prefs, said in (("{ budget: 2, spent: 0.1, spentUnbounded: true }", '云端调用暂停中'),
                        ("{ budget: 2, spent: 1.9995, spentUnbounded: false }", '今天的预算用完了')):
        reload_with(app, pg, f"Object.assign(s.prefs, {prefs}); Object.assign(s.providers.find((p) => p.id === 'p3'), {{ ok: null, checked: null }});")
        pg.click('[data-act="prov.test"][data-id="p3"]')
        pg.click('.dialog [data-dialog="ok"]')
        pg.wait_for_timeout(900)
        assert said in pg.inner_text('.toasts') and entry(app, 'p3')['ok'] is None and not entry(app, 'p3').get('checked')


def test_a_save_with_no_answer_shows_what_is_saved_once_read_again(app):
    """ADR-042：保存收不到回应时不知道保存了没有，页面不再显示旧的设置，只留提示；重读以后显示服务端现在的样子，
    读到的版本不是这次带的，请使用者看看改动在不在。"""
    pg = app.open('web', '/settings/models')
    app.ctx.set_offline(True)
    pg.locator('[data-act="pref.ai"]').click()
    settle(pg)
    assert '不知道刚才的改动保存了没有' in pg.inner_text('.page') and not pg.locator('[data-act="pref.ai"]').count()
    assert app.web()['prefs']['aiOn'] is False  # 最坏的情形：服务端已经保存了
    app.ctx.set_offline(False)
    pg.wait_for_timeout(200)
    assert pg.locator('[data-act="pref.ai"]').get_attribute('aria-checked') == 'false'
    assert '不知道刚才的改动保存了没有' not in pg.inner_text('.page')
    assert '请看看刚才的改动在不在' in pg.inner_text('.toasts')


def test_two_pages_saving_at_once_save_one_after_the_other(app):
    """ADR-042：原型的重读、核对版本与写入在同源的一把 Web Lock 里依次执行，代替服务端设置行的锁。另一个页面的保存
    还没做完时，这一次等它做完，再按点下去时显示的版本判定：不保存，提示再改一次，显示先保存的那一个。"""
    pg = app.open('web', '/settings/models')
    other = app.open('web', '/settings/models', page=app.new_page())
    raw = lambda: json.loads(pg.evaluate("localStorage.getItem('zc-web-v21')"))  # 不等锁  # noqa: E731
    # 另一个页面拿着锁，正在保存，还没写下
    other.evaluate("() => { window.held = new Promise((done) => { window.release = done; }); navigator.locks.request('zc-ai-settings', () => window.held); }")
    pg.locator('[data-act="budget"]').click()
    pg.fill('.dialog [name=v]', '7')
    pg.click('.dialog [data-dialog="ok"]')
    pg.wait_for_timeout(200)
    assert (raw()['prefs']['budget'], raw()['aiRev']) == (2, 1)  # 这一次等着锁
    other.evaluate("() => { const s = JSON.parse(localStorage.getItem('zc-web-v21')); s.aiRev += 1; s.prefs.aiOn = false; localStorage.setItem('zc-web-v21', JSON.stringify(s)); }")
    other.wait_for_timeout(100)  # 本页收到了另一个页面的写入，按它重画
    other.evaluate("() => window.release()")
    settle(pg)
    assert '设置刚在别处改过' in pg.inner_text('.toasts')
    state = app.web()
    assert (state['prefs']['budget'], state['prefs']['aiOn'], state['aiRev']) == (2, False, 2)
    assert pg.locator('[data-act="pref.ai"]').get_attribute('aria-checked') == 'false'


def test_a_new_probe_is_judged_on_the_entry_as_it_is_now(app):
    """ADR-042：确认框打开以后，另一个页面停用了条目、关掉了 AI 生成或删掉了条目：确认时按条目现在的样子判定，不能
    测试（422 body.provider_id，删掉的是 404），不入队，条目的状态与检查时间不变。"""
    pg = app.open('web', '/settings/models')
    other = app.open('web', '/settings/models', page=app.new_page())
    before = entry(app, 'p3')
    for act in ('[data-act="prov.toggle"][data-id="p3"]', '[data-act="pref.ai"]', '[data-act="prov.del"][data-id="p3"]'):
        pg.click('[data-act="prov.test"][data-id="p3"]')
        other.click(act)
        settle(other)
        pg.evaluate("document.querySelectorAll('.toast').forEach((t) => t.remove())")  # 只看这一次的提示
        pg.click('.dialog [data-dialog="ok"]')
        settle(pg)
        assert not pg.locator('.dialog').count() and '这个模型现在不能测试' in pg.inner_text('.toasts'), act
        assert not app.web().get('probes'), act
        if 'prov.del' not in act:
            assert (entry(app, 'p3')['ok'], entry(app, 'p3').get('checked')) == (before['ok'], before.get('checked')), act
            other.click(act)  # 改回去，再试下一种
            settle(other)
            pg.wait_for_timeout(120)


def test_a_resent_probe_shows_how_the_first_one_ended(app):
    """ADR-042：收不到回应时那一次已经在后台结束了（预算不够这一次的上限）。页面没拿到收据，那时不提示；恢复后重发
    取回原来的任务，提示它的结局而不是“正在测试”，任务仍只有一个。"""
    pg = app.open('web', '/settings/models')
    reload_with(app, pg, "Object.assign(s.prefs, { budget: 2, spent: 1.9995, spentUnbounded: false });")
    pg.click('[data-act="prov.test"][data-id="p3"]')
    app.ctx.set_offline(True)
    pg.click('.dialog [data-dialog="ok"]')
    pg.wait_for_timeout(900)
    assert not any('今天的预算用完了' in x for x in pg.locator('.toast').all_inner_texts())
    app.ctx.set_offline(False)
    pg.click('.dialog [data-dialog="ok"]')
    settle(pg)
    assert not pg.locator('.dialog').count()
    assert '今天的预算用完了' in pg.inner_text('.toasts') and '正在测试' not in pg.inner_text('.toasts')
    assert [(x['state'], x['error']) for x in app.web()['probes']] == [('failed', 'budget_exhausted')]


def test_the_budget_check_of_a_probe_is_exact(app):
    """ADR-042：原型按十进制精确比较金额，不先舍入。剩下的预算恰好等于这一次的上限（0.30 - 0.10 = 0.20），可以测试；
    已花多出一千万分之一美元，就是预算用完，状态不变。"""
    pg = app.open('web', '/settings/models')
    for spent, ok in ((0.1, True), (0.1000001, False)):
        reload_with(app, pg, f"Object.assign(s.prefs, {{ budget: 0.3, spent: {spent}, spentUnbounded: false }}); Object.assign(s.providers.find((p) => p.id === 'p3'), {{ inPrice: 100, outPrice: 0, ok: null, checked: null }});")
        pg.click('[data-act="prov.test"][data-id="p3"]')
        pg.fill('.dialog [name=max]', '0.2')
        pg.click('.dialog [data-dialog="ok"]')
        settle(pg)
        assert not pg.locator('.dialog').count(), spent  # 0.2 够这一次的上限
        pg.wait_for_timeout(900)
        assert (entry(app, 'p3')['ok'] is True, '今天的预算用完了' in pg.inner_text('.toasts')) == (ok, not ok), spent


def test_prototype_data_saved_before_the_models_page_still_opens(app):
    """ADR-042：旧版原型存下的数据没有实例清单、设置版本与新偏好，本机条目没有地址与适配器；打开模型页时补齐，
    已有的条目、路由与别的数据原样保留。"""
    pg = app.open('web', '/settings/models')
    reload_with(app, pg, """delete s.hostModels; delete s.aiRev; delete s.prefs.aiOn; delete s.prefs.spentUnknown; delete s.prefs.spentUnbounded;
      s.providers = s.providers.filter((p) => p.id !== 'p5'); s.providers.forEach((p) => { if (p.location === 'host') { delete p.url; delete p.type; } });
      s.providers.push({ id: 'mine', name: '我加的', location: 'remote', role: 'generation', model: 'mine-1', url: 'https://api.example.com/v1', enabled: true, ok: null }); s.memoMark = 'kept';""")
    assert '已撤下' not in pg.inner_text('.page') and '我加的' in pg.inner_text('.page')
    pg.locator('[data-act="budget"]').click()
    pg.fill('.dialog [name=v]', '4')
    pg.click('.dialog [data-dialog="ok"]')
    state = app.web()
    assert state['prefs']['budget'] == 4 and state['memoMark'] == 'kept' and state['routing']['private'] == 'p4'
    assert entry(app, 'p1')['url'] == 'http://127.0.0.1:8081/v1' and entry(app, 'mine')['model'] == 'mine-1'


def test_editing_a_cloud_model_keeps_or_drops_its_key(app):
    """ADR-042：编辑云端条目。密钥框留空保留已存的密钥；改了地址又没填新密钥，已存的作废；勾选删除就删，框里填了新密钥
    也是删；改了模型身份、价格或密钥，原来的测试结果不再显示。没改的地址原样保留：替身条目没有地址、不带密钥的 http
    条目，都可以只改价格；改过的地址与带着密钥的条目要 https。"""
    pg = app.open('web', '/settings/models')

    def edit(pid='p3', **fields):
        pg.click(f'[data-act="prov.edit"][data-id="{pid}"]')
        for name, value in fields.items():
            if name == 'nokey':
                pg.check('.dialog [name=nokey]')
            else:
                pg.fill(f'.dialog [name={name}]', value)
        pg.click('.dialog [data-dialog="ok"]')
        return entry(app, pid)

    p3 = edit(name='改个名字')
    assert (p3['name'], p3['key'], p3['ok']) == ('改个名字', True, True)
    p3 = edit(outp='2')
    assert (p3['outPrice'], p3['key'], p3['ok']) == (2, True, None)
    p3 = edit(url='https://api.example.net/v1')
    assert (p3['key'], p3['ok']) == (False, None)
    p3 = edit(key='sk-example')
    assert p3['key'] is True and 'sk-example' not in json.dumps(app.web())
    p3 = edit(nokey=True)
    assert p3['key'] is False
    edit(key='sk-example')
    p3 = edit(key='sk-other', nokey=True)  # 删除优先
    assert p3['key'] is False
    edit(key='sk-example')
    pg.evaluate("() => { Object.assign(WEB.S().providers.find((p) => p.id === 'p3'), { ok: true, checked: Date.now() }); WEB.save(); }")
    p3 = edit(key='sk-example')  # 同一把密钥再填一遍：版本不变，测试结果留着（ADR-036 第 2 条）
    assert (p3['key'], p3['ok'], bool(p3.get('checked'))) == (True, True, True)
    p3 = edit(key='sk-other')
    assert (p3['key'], p3['ok']) == (True, None) and 'sk-example' not in json.dumps(app.web()) and 'sk-other' not in json.dumps(app.web())

    reload_with(app, pg, """s.providers.push({ id: 'pf', name: '计数模型', location: 'remote', role: 'generation', model: 'fake-count', url: '', type: 'fake', enabled: true, ok: null, inPrice: 1, outPrice: 1 });
      s.providers.push({ id: 'ph', name: '内网直连', location: 'remote', role: 'generation', model: 'lan-1', url: 'http://10.0.0.5:8000/v1', type: 'openai_compatible', enabled: true, ok: null, key: false, inPrice: null, outPrice: null });""")
    assert edit('pf', inp='2')['inPrice'] == 2
    assert edit('ph', inp='0.3')['inPrice'] == 0.3
    pg.click('[data-act="prov.edit"][data-id="ph"]')
    pg.fill('.dialog [name=key]', 'sk-example')
    pg.click('.dialog [data-dialog="ok"]')
    assert 'https://' in pg.locator('.dialog__err').inner_text()  # 带密钥就要 https
    pg.fill('.dialog [name=key]', '')
    pg.fill('.dialog [name=url]', 'http://10.0.0.6:8000/v1')
    pg.click('.dialog [data-dialog="ok"]')
    assert 'https://' in pg.locator('.dialog__err').inner_text()  # 改过的地址要 https
    pg.click('.dialog [data-dialog=""]')
    assert entry(app, 'ph')['url'] == 'http://10.0.0.5:8000/v1'


def test_import_wizard_runs_to_the_end(app, tmp_path):
    pg = app.open('web', '/import')
    before = len(app.web()['imports'])
    # 一、粘贴链接清单：两条新链接，一条已经收藏过
    pg.locator('[data-act="imp.src"][data-v="links"]').click()
    pg.locator('[data-act="imp.go"][data-v="2"]').click()
    pg.fill('#imp-text', '向量数据库\nhttps://github.com/example-org/vector-db\nhttps://example.com/post/42  这篇讲索引\nhttps://github.com/kestrel-ai/agentkit')
    pg.locator('[data-act="imp.scan"]').click()
    pg.wait_for_timeout(300)
    assert '导入 2 项' in pg.inner_text('[data-act="imp.run"]')
    pg.locator('[data-act="imp.run"]').click()
    pg.wait_for_function("(n) => JSON.parse(localStorage.getItem('zc-web-v21')).imports.length === n + 1", arg=before, timeout=15000)
    s = app.web()
    assert any(x.get('url') == 'https://github.com/example-org/vector-db' and x['type'] == 'project' for x in s['items'])
    assert s['imports'][0]['ok'] == 2 or s['imports'][-1]['ok'] == 2
    # 二、浏览器书签文件
    f = tmp_path / 'bookmarks.html'
    f.write_text('<DL><DT><A HREF="https://tools.example.org/diff">文本比较</A><DT><A HREF="https://tools.example.org/cron">Cron 表达式</A></DL>', encoding='utf-8')
    assert '导入完成：2 项' in pg.locator('.note--ok').inner_text()
    pg.locator('[data-act="imp.go"][data-v="1"]').click()  # 再导入一批
    pg.locator('[data-act="imp.src"][data-v="bookmarks"]').click()
    pg.locator('[data-act="imp.go"][data-v="2"]').click()
    pg.set_input_files('#imp-file', str(f))
    pg.locator('[data-act="imp.scan"]').click()
    pg.wait_for_timeout(300)
    pg.locator('[data-act="imp.run"]').click()
    pg.wait_for_function("(n) => JSON.parse(localStorage.getItem('zc-web-v21')).imports.length === n + 2", arg=before, timeout=15000)
    assert sum(1 for x in app.web()['items'] if x.get('domain') == 'tools.example.org' and x.get('subtype') == 'bookmark') == 2


def test_sign_in_and_invite_only_registration(app):
    pg = app.open('web', '/login')
    assert FULL_NAME.split(' — ')[1] in pg.inner_text('body')
    pg.locator('form[data-submit=login] button.btn--primary').click()
    assert pg.locator('.dialog__err, .auth__err').first.inner_text().strip()
    pg.get_by_text('用邀请码注册').click()
    pg.fill('form[data-submit=register] input[name=code]', 'not-a-code')
    pg.fill('form[data-submit=register] input[name=user]', 'newbie')
    pg.locator('form[data-submit=register] button.btn--primary').click()
    assert '邀请码无效' in pg.inner_text('body')


def test_mobile_layout_has_no_horizontal_scroll(browser, base):
    a = App(browser, base, size=(390, 844))
    try:
        for route in ('/home', '/library', '/later', '/reminders', '/item/r002', '/settings/prefs'):
            pg = a.open('web', route)
            assert pg.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1'), route
        assert not a.errors, a.errors
    finally:
        a.close()


# ---------------------------------------------------------------- 管理后台
def test_admin_invite_is_shown_once_and_can_be_revoked(app):
    pg = app.open('admin', '/users?tab=invites')
    pg.click('[data-act="invite.add"]')
    pg.fill('.dialog input[name=email]', 'not-an-email')
    pg.click('.dialog [data-dialog="ok"]')
    assert pg.locator('.dialog__err').inner_text().strip()
    pg.fill('.dialog input[name=email]', 'new@example.com')
    pg.fill('.dialog input[name=note]', '测试邀请')
    pg.click('.dialog [data-dialog="ok"]')
    pg.wait_for_timeout(200)
    code = pg.inner_text('.dialog .token')
    assert re.fullmatch(r'inv_[0-9a-f]{32}', code)
    pg.click('.dialog [data-dialog="ok"]')
    s = app.admin()
    assert s['invites'][0]['note'] == '测试邀请' and code not in json.dumps(s) and s['audit'][0]['action'] == 'invite.create'
    pg.locator('tr', has_text='测试邀请').get_by_text('撤销').click()
    assert app.admin()['invites'][0]['state'] == 'revoked'


def test_admin_cannot_disable_the_last_admin(app):
    pg = app.open('admin', '/users')
    pg.locator('tr', has_text='lin').first.get_by_role('button', name='停用').click()
    pg.wait_for_timeout(200)
    assert pg.locator('.dialog').count() == 0 and app.admin()['users'][0]['disabled'] is False
    pg.locator('tr', has_text='mira').get_by_role('button', name='停用').click()
    pg.click('.dialog .btn--danger')
    s = app.admin()
    assert s['users'][1]['disabled'] is True and next(w for w in s['workspaces'] if w['owner'] == 'mira')['disabled'] is True
    assert s['audit'][0]['action'] == 'user.disable'
    pg.fill('#uq', 'okabe')
    pg.press('#uq', 'Enter')
    pg.wait_for_timeout(200)
    assert pg.locator('tbody tr').count() == 1


def test_admin_quota_jobs_models_audit_settings(app):
    pg = app.open('admin', '/workspaces')
    pg.locator('tr', has_text='zhaowei').get_by_role('button', name='配额').click()
    pg.fill('form[data-submit=quota] input[name=tokens]', '-5')
    pg.click('form[data-submit=quota] button.btn--primary')
    assert pg.inner_text('#q-err').strip()
    pg.fill('form[data-submit=quota] input[name=tokens]', '5000000')
    pg.click('form[data-submit=quota] button.btn--primary')
    s = app.admin()
    assert next(w for w in s['workspaces'] if w['owner'] == 'zhaowei')['quota']['ai_remote_tokens'] == 5000000 and s['audit'][0]['action'] == 'workspace.quota.update'
    assert '云端用量已满' not in pg.locator('tr', has_text='zhaowei').inner_text()
    app.go('/jobs?state=failed')
    assert pg.locator('tbody tr').count() == 1
    pg.get_by_role('button', name='重试', exact=True).click()
    s = app.admin()
    assert not any(j['state'] == 'failed' for j in s['jobs']) and s['audit'][0]['action'] == 'job.retry'
    app.go('/jobs?state=queued')
    pg.get_by_role('button', name='取消', exact=True).first.click()
    pg.click('.dialog .btn--danger')
    assert app.admin()['audit'][0]['action'] == 'job.cancel'
    app.go('/models')
    pg.click('[data-act="remote.toggle"]')
    pg.click('.dialog .btn--danger')
    assert app.admin()['settings']['allowRemote'] is False and '第三方模型已关闭' in (app.go('/overview') or pg.inner_text('.page'))
    app.go('/audit')
    pg.fill('#aq', 'job.')
    pg.press('#aq', 'Enter')
    pg.wait_for_timeout(200)
    assert pg.locator('tbody tr').count() >= 2 and all('job.' in t for t in pg.locator('tbody tr td:nth-child(3)').all_inner_texts())
    with pg.expect_download() as dl:
        pg.click('[data-act="audit.export"]')
    assert dl.value.suggested_filename.endswith('.csv')
    app.go('/settings')
    pg.fill('form[data-submit=settings] input[name=auditDays]', '5')
    pg.click('form[data-submit=settings] button.btn--primary')
    assert pg.inner_text('#s-err').strip()
    pg.fill('form[data-submit=settings] input[name=auditDays]', '400')
    pg.fill('form[data-submit=settings] input[name=zh]', '测试公告')
    pg.click('form[data-submit=settings] button.btn--primary')
    assert app.admin()['settings']['auditDays'] == 400 and app.admin()['settings']['announceZh'] == '测试公告'


def test_admin_shows_no_user_content(app):
    """管理后台里没有任何人的内容：标题、链接、备注、密文标签都不出现。"""
    pg = app.open('web', '/home')
    web = app.web()
    needles = [x['title'] for x in web['items'] if len(x['title']) > 6] + [x['url'] for x in web['items'] if x.get('url')] + [v['label'] for v in web['vault']['items']] + [m['content'] for m in web['reminders']]
    assert len(needles) > 30
    for route in ADMIN_ROUTES:
        text = app.open('admin', route).inner_text('body')
        hit = [n for n in needles if n in text]
        assert not hit, (route, hit)
    assert 'title' not in json.dumps(app.admin()['jobs']) and 'url' not in json.dumps(app.admin()['jobs'])


# ---------------------------------------------------------------- 浏览器扩展
def test_extension_four_actions_write_to_the_same_data(app):
    pg = app.open('extension', '/popup')
    popup = pg.locator('#popup')
    assert [x.strip() for x in popup.locator('.action b').all_inner_texts()] == ['收藏文章', '收藏网址', '收藏图片', '收藏选中内容']
    assert popup.locator('.switch').count() == 1 and '待看' in popup.inner_text() and '提醒我' not in popup.inner_text()
    assert '已收藏' in popup.inner_text()  # 第一个标签页是已经收藏过的文章
    pg.locator('.browser__tab').nth(1).click()
    pg.locator('#popup .switch').click()  # 收藏时放进待看
    pg.locator('#popup [data-act="act.article"]').click()
    pg.wait_for_function("() => JSON.parse(localStorage.getItem('zc-web-v21')).items.some((x) => x.url === 'https://github.com/tidepool/queue-pg' && x.state === 'saved' && x.via === 'extension')")
    it = next(x for x in app.web()['items'] if x.get('via') == 'extension')
    assert it['type'] == 'project' and it['later'] and it['later']['done'] is None and set(it['later']) == {'at', 'done'}
    pg.locator('.browser__tab').nth(2).click()
    pg.locator('#popup [data-act="act.link"]').click()
    pg.wait_for_function("() => JSON.parse(localStorage.getItem('zc-web-v21')).items.some((x) => x.url === 'https://members.example.com/post/8841' && x.subtype === 'bookmark')")
    assert '已收藏' in pg.locator('#popup').inner_text()  # 弹窗留着，状态变成已收藏
    pg.locator('#popup [data-act="act.image"]').click()
    assert pg.locator('#popup').count() == 0 and pg.locator('.site__fig.is-pick').count() == 1
    pg.locator('.site__fig.is-pick').click()
    pg.wait_for_function("() => JSON.parse(localStorage.getItem('zc-web-v21')).items.some((x) => x.type === 'image' && x.via === 'extension')")
    pg.evaluate("() => { const p = document.querySelector('#site p:nth-of-type(2)'), r = document.createRange(); r.selectNodeContents(p); const s = getSelection(); s.removeAllRanges(); s.addRange(r); }")
    pg.wait_for_timeout(200)
    pg.locator('.browser__ext').click()
    assert pg.locator('#popup [data-act="act.selection"]').get_attribute('aria-disabled') is None
    pg.locator('#popup [data-act="act.selection"]').click()
    pg.wait_for_function("() => JSON.parse(localStorage.getItem('zc-web-v21')).items.some((x) => x.subtype === 'snippet' && x.via === 'extension' && x.url === 'https://members.example.com/post/8841')")
    web = app.open('web', '/library', page=app.new_page())  # 网页端读到的是同一份数据
    assert 'tidepool/queue-pg' in web.inner_text('.page')


def test_extension_command_bar_search_secret_and_reminder(app):
    pg = app.open('extension', '/overlay')
    assert pg.locator('.overlay .cmd').count() == 1
    box = app.cmd('向量', enter=False)
    pg.wait_for_timeout(600)
    assert pg.locator('.overlay #live .row').count() >= 2
    box.press('Escape')
    box.press('Escape')
    assert pg.locator('.overlay').count() == 0
    pg.keyboard.press('Alt+Shift+K')
    assert pg.locator('.overlay').count() == 1
    app.cmd('/提醒 明天 9点 交周报')
    pg.wait_for_function("() => JSON.parse(localStorage.getItem('zc-web-v21')).reminders.some((x) => x.content === '交周报')")
    # 保险箱还没设置时，敏感内容不落盘，引导去网页端设置
    pg.keyboard.press('Alt+Shift+K') if pg.locator('.overlay').count() == 0 else None
    app.cmd('root Sup3r#Secret9 测试机')
    pg.wait_for_timeout(400)
    assert pg.locator('.dialog').count() == 1 and 'Sup3r#Secret9' not in pg.evaluate("localStorage.getItem('zc-web-v21') + localStorage.getItem('zc-ext-v21')")
    pg.click('.dialog [data-dialog=""]')
    web = app.open('web', '/home', page=app.new_page())  # 网页端首次打开会建好演示保险箱
    web.wait_for_function("() => !!JSON.parse(localStorage.getItem('zc-web-v21')).vault.keys")
    web.close()
    pg.reload()
    pg.wait_for_function('window.ZC_READY === true')
    n = len(app.web(pg)['vault']['items'])
    app.cmd('root Sup3r#Secret9 测试机')
    pg.wait_for_function("(n) => JSON.parse(localStorage.getItem('zc-web-v21')).vault.items.length === n + 1", arg=n)
    assert 'Sup3r#Secret9' not in pg.evaluate("localStorage.getItem('zc-web-v21') + localStorage.getItem('zc-ext-v21')")


def test_extension_offline_queue_and_options(app):
    pg = app.open('extension', '/popup')
    pg.locator('[data-act="online.toggle"]').click()
    pg.locator('.browser__tab').nth(1).click()
    pg.locator('#popup [data-act="act.link"]').click()
    pg.wait_for_timeout(900)
    assert not any(x.get('via') == 'extension' for x in app.web()['items']) and '已排队' in pg.inner_text('.capture')
    pg.locator('[data-act="online.toggle"]').click()
    pg.wait_for_function("() => JSON.parse(localStorage.getItem('zc-web-v21')).items.some((x) => x.via === 'extension')")
    assert '已存入' in pg.inner_text('.capture')
    app.go('/options')
    pg.locator('[data-act="rec"][data-k="shortcutBar"]').click()
    pg.keyboard.press('Alt+Shift+S')  # 已被另一个动作占用
    assert json.loads(pg.evaluate("localStorage.getItem('zc-ext-v21')"))['shortcutBar'] == 'Alt+Shift+K'
    pg.keyboard.press('Control+Shift+L')
    assert json.loads(pg.evaluate("localStorage.getItem('zc-ext-v21')"))['shortcutBar'] == 'Ctrl+Shift+L'
    pg.click('[data-act="disconnect"]')
    pg.click('.dialog .btn--danger')
    pg.fill('form[data-submit=connect] input[name=server]', 'http://insecure.example.com')
    pg.fill('form[data-submit=connect] input[name=token]', 'abc')
    pg.click('form[data-submit=connect] button.btn--primary')
    assert 'https://' in pg.inner_text('#c-err')
    pg.fill('form[data-submit=connect] input[name=server]', 'https://zhicang.example.com')
    pg.click('form[data-submit=connect] button.btn--primary')
    assert 'zct_' in pg.inner_text('#c-err')
    pg.click('[data-act="connect.demo"]')
    pg.click('form[data-submit=connect] button.btn--primary')
    assert json.loads(pg.evaluate("localStorage.getItem('zc-ext-v21')"))['connected'] is True
    assert '读取所有网站' in pg.inner_text('.options') and 'activeTab' in pg.inner_text('.options')


def test_a_probe_and_a_save_from_two_pages_keep_both(app):
    """ADR-042：原型的测试入队也在设置锁里。另一个页面拿着锁、读了设置正在保存时，这边确认的测试等它写完，再在它写下
    的设置上加上任务：新的版本与预算、唯一的任务都在。"""
    pg = app.open('web', '/settings/models')
    other = app.open('web', '/settings/models', page=app.new_page())
    other.evaluate("""() => { window.held = new Promise((done) => { window.release = done; });
      navigator.locks.request('zc-ai-settings', async () => { const s = JSON.parse(localStorage.getItem('zc-web-v21')); await window.held;
        s.aiRev += 1; s.prefs.budget = 9; localStorage.setItem('zc-web-v21', JSON.stringify(s)); }); }""")
    pg.click('[data-act="prov.test"][data-id="p3"]')
    pg.fill('.dialog [name=max]', '0.05')
    pg.click('.dialog [data-dialog="ok"]')
    pg.wait_for_timeout(200)
    assert pg.locator('.dialog').count() and pg.locator('.dialog [name=max]').evaluate('(el) => el.readOnly')  # 等着锁，金额锁定
    pg.click('.dialog [data-dialog="ok"]')  # 等的时候再点一次：同一个键、同一个请求体
    other.evaluate("() => window.release()")
    settle(pg)
    state = app.web()
    assert (state['aiRev'], state['prefs']['budget'], [(x['provider'], x['max_cost']) for x in state['probes']]) == (2, 9, [('p3', 0.05)])


def test_a_probe_the_settings_no_longer_allow_marks_the_entry_down(app):
    """ADR-042：入队以后关掉了外发、关掉了 AI 生成、停用了条目，或实例撤下了这个本机模型：出口因设置拒绝，是关于条目
    的确定失败（ADR-036 第 6 条）：任务失败，提示现在的设置不允许，条目记为不可用并记下检查时间。"""
    pg = app.open('web', '/settings/models')
    for change, code in (("s.prefs.remoteOn = false", 'workspace_remote_disabled'), ("s.prefs.aiOn = false", 'workspace_ai_disabled'),
                         ("s.providers.find((p) => p.id === 'p3').enabled = false", 'entry_disabled')):
        reload_with(app, pg, "Object.assign(s.providers.find((p) => p.id === 'p3'), { ok: null, checked: null, enabled: true }); Object.assign(s.prefs, { remoteOn: true, aiOn: true });")
        pg.click('[data-act="prov.test"][data-id="p3"]')
        pg.click('.dialog [data-dialog="ok"]')
        settle(pg)
        pg.evaluate("() => { const s = WEB.S(); %s; WEB.save(); }" % change)
        pg.wait_for_timeout(900)
        assert '现在的设置不允许这次调用' in pg.inner_text('.toasts'), code
        assert (app.web()['probes'][-1]['error'], entry(app, 'p3')['ok'], bool(entry(app, 'p3').get('checked'))) == (code, False, True)
    reload_with(app, pg, "Object.assign(s.providers.find((p) => p.id === 'p1'), { ok: true, checked: null });")
    pg.click('[data-act="prov.test"][data-id="p1"]')  # 本机条目不弹框
    settle(pg)
    pg.evaluate("() => { const s = WEB.S(); s.hostModels[0].url = 'http://127.0.0.1:9999/v1'; WEB.save(); }")  # 实例撤下了它
    pg.wait_for_timeout(900)
    assert '现在的设置不允许这次调用' in pg.inner_text('.toasts')
    assert (app.web()['probes'][-1]['error'], entry(app, 'p1')['ok'], bool(entry(app, 'p1').get('checked'))) == ('host_model_not_configured', False, True)


def test_a_probe_whose_resend_was_refused_is_resent_as_it_was(app):
    """ADR-042：结果未知以后重发只得到“现在不能测试”（422 body.provider_id），说明不了原来那次不会再入队。页面记着那次
    的键与请求体：条目恢复以后再测，确认框以锁定的金额打开，原样重发；拿到收据以后，下一次才是新的确认。"""
    pg = app.open('web', '/settings/models')
    other = app.open('web', '/settings/models', page=app.new_page())
    pg.click('[data-act="prov.test"][data-id="p3"]')
    pg.fill('.dialog [name=max]', '0.03')
    other.click('[data-act="prov.toggle"][data-id="p3"]')  # 另一个页面停用了它
    settle(other)
    app.ctx.set_offline(True)
    pg.click('.dialog [data-dialog="ok"]')
    settle(pg)
    app.ctx.set_offline(False)
    pg.click('.dialog [data-dialog="ok"]')
    settle(pg)
    assert not pg.locator('.dialog').count() and '这个模型现在不能测试' in pg.inner_text('.toasts')
    other.click('[data-act="prov.toggle"][data-id="p3"]')  # 又启用了
    settle(other)
    pg.wait_for_timeout(120)
    pg.click('[data-act="prov.test"][data-id="p3"]')
    box = pg.locator('.dialog [name=max]')
    assert box.input_value() == '0.03' and box.evaluate('(el) => el.readOnly')
    pg.click('.dialog [data-dialog="ok"]')
    settle(pg)
    assert [(x['provider'], x['max_cost']) for x in app.web()['probes']] == [('p3', 0.03)]
    pg.wait_for_timeout(900)
    pg.click('[data-act="prov.test"][data-id="p3"]')
    assert pg.locator('.dialog [name=max]').input_value() == '0.01'  # 拿到了收据：这次是新的确认


def test_a_probe_raised_after_too_little_is_a_new_confirmation(app):
    """ADR-042：确认时金额不够（422 body.max_cost，另一个页面刚调高了价格）是明确的结果：这次确认结束，金额解锁，
    调高以后再点“测试”是新的确认，用新的键入队；结果未知以后原额重发，用的还是确认时的键，只有一个任务。"""
    pg = app.open('web', '/settings/models')
    other = app.open('web', '/settings/models', page=app.new_page())
    reload_with(app, pg, "Object.assign(s.providers.find((p) => p.id === 'p3'), { inPrice: 1, outPrice: 1 });")
    pg.evaluate("() => { const f = ZCUI.uid; window.uids = []; ZCUI.uid = () => { const x = f(); window.uids.push(x); return x; }; }")
    price = "(v) => { const s = JSON.parse(localStorage.getItem('zc-web-v21')); s.providers.find((p) => p.id === 'p3').inPrice = v; localStorage.setItem('zc-web-v21', JSON.stringify(s)); }"

    def opened():  # 点“测试”时生成的标识，其中有这次确认的键
        before = pg.evaluate('() => window.uids.length')
        pg.click('[data-act="prov.test"][data-id="p3"]')
        return pg.evaluate('(n) => window.uids.slice(n)', before)

    first = opened()
    other.evaluate(price, 100)  # 另一个页面调高了价格：0.01 不够一次
    pg.click('.dialog [data-dialog="ok"]')
    settle(pg)
    box = pg.locator('.dialog [name=max]')
    assert '这个金额不够一次测试' in pg.inner_text('.dialog') and not box.evaluate('(el) => el.readOnly')
    assert not app.web().get('probes')
    other.evaluate(price, 1)  # 又改回原来的价格：条目的版本与打开确认框时相同
    box.fill('0.5')
    pg.click('.dialog [data-dialog="ok"]')
    settle(pg)
    assert not pg.locator('.dialog').count()
    (job,) = app.web()['probes']
    assert (job['max_cost'], job['key'] in first, job['key'] in pg.evaluate('() => window.uids')) == (0.5, False, True)
    pg.wait_for_timeout(900)
    again = opened()
    app.ctx.set_offline(True)
    pg.click('.dialog [data-dialog="ok"]')
    settle(pg)
    app.ctx.set_offline(False)
    pg.click('.dialog [data-dialog="ok"]')  # 原额重发：同一个键
    settle(pg)
    assert not pg.locator('.dialog').count()
    assert [(x['max_cost'], x['key'] in again) for x in app.web()['probes']] == [(0.5, False), (0.01, True)]


def test_a_click_while_a_probe_waits_shares_its_request(app):
    """ADR-042：键、金额与版本在点下“测试”时定下；等回应时再点不另发请求，等的是同一个回应。第一次得到“金额不够”、
    价格随后改回，再调高金额测试：只有调高后的那一个任务，等着的第二次点击没有带着旧金额入队。"""
    pg = app.open('web', '/settings/models')
    other = app.open('web', '/settings/models', page=app.new_page())
    reload_with(app, pg, "Object.assign(s.providers.find((p) => p.id === 'p3'), { inPrice: 1, outPrice: 1 });")
    price = "s.providers.find((p) => p.id === 'p3').inPrice = %s; localStorage.setItem('zc-web-v21', JSON.stringify(s));"
    other.evaluate("""() => { window.held = new Promise((done) => { window.release = done; });
      navigator.locks.request('zc-ai-settings', async () => { await window.held; const s = JSON.parse(localStorage.getItem('zc-web-v21')); %s }); }""" % (price % 100))
    pg.click('[data-act="prov.test"][data-id="p3"]')
    pg.click('.dialog [data-dialog="ok"]')  # 等着锁；锁里的另一个页面调高了价格，0.01 不够一次
    pg.wait_for_timeout(100)
    other.evaluate("""() => { navigator.locks.request('zc-ai-settings', () => { const s = JSON.parse(localStorage.getItem('zc-web-v21')); %s }); }""" % (price % 1))
    pg.wait_for_timeout(100)
    pg.click('.dialog [data-dialog="ok"]')  # 还在等：再点一次
    pg.wait_for_timeout(100)
    assert pg.evaluate("() => navigator.locks.query().then((q) => q.pending.length)") == 2  # 第一次点击与改回价格在排队，第二次点击没有另发
    other.evaluate("() => window.release()")
    settle(pg)
    box = pg.locator('.dialog [name=max]')
    assert pg.locator('.dialog').count() and '这个金额不够一次测试' in pg.inner_text('.dialog') and not box.evaluate('(el) => el.readOnly')
    assert not app.web().get('probes')
    box.fill('0.5')
    pg.click('.dialog [data-dialog="ok"]')
    settle(pg)
    assert not pg.locator('.dialog').count()
    assert [(x['provider'], x['max_cost']) for x in app.web()['probes']] == [('p3', 0.5)]
