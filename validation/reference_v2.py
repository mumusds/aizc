"""2.0 新增确定性规则的参考实现（可执行规格），不是产品代码。

命令匹配、模式识别、自动加密检测、实时搜索防泄漏、提醒时间解析、链接清单解析、
链接类型判定、代码块归一化、Obsidian 解析。前端 TypeScript 与后端 Python 的正式实现
都必须通过 contracts/vectors/ 下的同一批向量；向量与本文件冲突时以向量为准并修本文件。
"""
from __future__ import annotations
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit

import yaml
from bs4 import BeautifulSoup, Tag

from validation.reference import github_candidate

R = Path(__file__).resolve().parents[1]
REGISTRY = json.loads((R / 'contracts/commands.json').read_text(encoding='utf-8'))
ENUMS = json.loads((R / 'contracts/enums.json').read_text(encoding='utf-8'))
LIMITS = ENUMS['limits']
COMMANDS = REGISTRY['commands']

URL_RE = re.compile(r'https?://[^\s<>"\']+')
GIT_SCP_RE = re.compile(r'\bgit@([A-Za-z0-9.-]+):([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?=$|[\s,，;；])')
TRAILING_PUNCT = '。，；、,;)）】》>'


# ---------------------------------------------------------------- 命令
def _norm_token(token: str) -> str:
    return unicodedata.normalize('NFKC', token).lower()


def command_keys(cmd: dict) -> list[str]:
    return [cmd['name_zh']] + list(cmd['aliases'])


def match_commands(token: str) -> list[str]:
    """菜单过滤：完全匹配的排第一，其余按注册表顺序列出前缀匹配。"""
    t = _norm_token(token)
    if t == '':
        return [c['id'] for c in COMMANDS]
    exact = [c['id'] for c in COMMANDS if t in command_keys(c)]
    prefix = [c['id'] for c in COMMANDS
              if c['id'] not in exact and any(k.startswith(t) for k in command_keys(c))]
    return exact + prefix


def parse_command(text: str) -> dict:
    """解析提交的输入。空格或回车选中候选列表第一项，所以非完全匹配的前缀也解析为第一候选。"""
    m = re.match(r'^/(\S*)(?:\s+([\s\S]*))?$', text)
    if not m:
        return {'command': None, 'unknown': False, 'rest': text}
    token, rest = m.group(1), (m.group(2) or '')
    if token == '':
        return {'command': None, 'unknown': False, 'rest': rest}
    found = match_commands(token)
    if not found:
        return {'command': None, 'unknown': True, 'rest': text}
    return {'command': found[0], 'unknown': False, 'rest': rest.strip()}


# ---------------------------------------------------------------- 自动加密
_B, _E = r'(?<![A-Za-z0-9_])', r'(?![A-Za-z0-9_])'
_PW_KW = rf'(?:密码|口令|{_B}(?:password|passwd|pwd|pass){_E})'
_KNOWN_USERS = rf'{_B}(?:root|admin|administrator|sa|ubuntu|postgres|mysql){_E}'
# 用户名：强关键字后可直接跟用户名；“用户/user/login”是常用词，必须带分隔符才算。
_USERNAME_RE = re.compile(
    rf'(?i)(?:(?:账号|帐号|用户名|{_B}username{_E})\s*[:：=]?\s*|(?:用户|{_B}(?:user|login){_E})\s*[:：=]\s*)([!-~]+)')
_ASCII_TOKEN = r'[!-~]+'
_IP_RE = re.compile(r'(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?::\d{1,5})?(?![\d.])')
_EMAIL_RE = re.compile(r'[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}')
_PEM_RE = re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)')
_CONN_RE = re.compile(r'\b[a-zA-Z][a-zA-Z0-9+.\-]*://[^\s/:@]+:[^\s/@]+@[^\s/]+\S*')
_KEY_RES = [
    re.compile(r'\bsk-[A-Za-z0-9_\-]{16,}'),
    re.compile(r'\bgh[pousr]_[A-Za-z0-9]{20,}'),
    re.compile(r'\bgithub_pat_[A-Za-z0-9_]{20,}'),
    re.compile(r'\bAKIA[0-9A-Z]{16}\b'),
    re.compile(r'\bxox[baprs]-[A-Za-z0-9\-]{10,}'),
    re.compile(r'(?i)(?:api[_-]?key|access[_-]?key|secret[_-]?key|token|密钥|令牌)\s*[:=：]\s*[!-~]{8,}'),
]
_FALLBACK_ORDER = ['private_key', 'api_key', 'connection', 'credential', 'ip', 'email']
LABEL_MAX_CHARS = 200
_LABEL_NOISE = re.compile(rf'(?i)(?:密码|口令|账号|帐号|用户名|{_B}(?:password|passwd|pwd|pass|username){_E})\s*[:：=]?')


def _pwlike(tok: str) -> bool:
    """疑似密码：可打印 ASCII、不少于 6 位，且至少两类字符或全为数字。"""
    if len(tok) < 6 or not re.fullmatch(_ASCII_TOKEN, tok):
        return False
    classes = sum(bool(re.search(p, tok)) for p in (r'[A-Za-z]', r'\d', r'[^A-Za-z0-9]'))
    return classes >= 2 or tok.isdigit()


def detect_secret(text: str) -> dict:
    """返回是否命中、强弱、种类与本地生成的标签。全程规则，不调用模型。"""
    spans: list[tuple[int, int]] = []
    kinds: list[str] = []

    def hit(kind: str, a: int, b: int):
        spans.append((a, b))
        if kind not in kinds:
            kinds.append(kind)

    for m in _PEM_RE.finditer(text):
        hit('private_key', *m.span())
    residual = _PEM_RE.sub(' ', text)
    lines = [ln for ln in residual.splitlines() if ln.strip()]
    short = len(lines) <= LIMITS['secret_short_max_lines'] and len(residual.strip()) <= LIMITS['secret_short_max_chars']
    if not short:
        return {'short': False, 'kinds': [], 'strength': None, 'label': '', 'fallback_kind': None}

    work = text
    def blank(a: int, b: int):
        nonlocal work
        work = work[:a] + ' ' * (b - a) + work[b:]
    for a, b in spans:
        blank(a, b)

    for m in _CONN_RE.finditer(work):
        hit('connection', *m.span())
    for a, b in [s for s in spans]:
        blank(a, b)
    for rx in _KEY_RES:
        for m in rx.finditer(work):
            hit('api_key', *m.span())
            blank(*m.span())

    # 链接先留出主机名，再从文本里抹掉，避免路径中的 user/login 被当成用户名关键字。
    urls = [(m.start(), m.end(), m.group().rstrip(TRAILING_PUNCT)) for m in URL_RE.finditer(work)]
    hosts: list[tuple[int, str]] = []
    for a, b, u in urls:
        host = urlsplit(u).hostname or ''
        keep = '' if _IP_RE.fullmatch(host) else host
        hosts.append((a, keep))
        for m in _IP_RE.finditer(work[a:b]):
            hit('ip', a + m.start(), a + m.end())
        blank(a, b)

    for m in re.finditer(rf'(?i){_PW_KW}\s*([:：=]?)\s*({_ASCII_TOKEN})', work):
        tok = m.group(2)
        if (m.group(1) and len(tok) >= 4) or _pwlike(tok):
            hit('credential', *m.span())
    for m in _USERNAME_RE.finditer(work):
        nxt = re.match(rf'\s+({_ASCII_TOKEN})', work[m.end():])
        if nxt and _pwlike(nxt.group(1)):
            hit('credential', m.start(), m.end() + nxt.end())
    for m in re.finditer(rf'(?i){_KNOWN_USERS}\s+({_ASCII_TOKEN})', work):
        if _pwlike(m.group(1)):
            hit('credential', *m.span())
    usernames = list(_USERNAME_RE.finditer(work))
    if urls and usernames:
        for m in usernames:
            hit('credential', *m.span())
    if 'credential' in kinds:
        # 命中后，“用户名关键字＋用户名”和常见管理员用户名一并算敏感部分，不进标签。
        for m in usernames:
            spans.append(m.span())
        for m in re.finditer(rf'(?i){_KNOWN_USERS}', work):
            spans.append(m.span())
    for a, b in spans:
        blank(a, b)

    for m in _IP_RE.finditer(work):
        hit('ip', *m.span())
    for m in _EMAIL_RE.finditer(work):
        local = m.group().split('@', 1)[0]
        if local == 'git' and work[m.end():m.end() + 1] == ':':
            continue  # git@host:owner/repo 是仓库地址，不是邮箱
        hit('email', *m.span())

    strong = {'api_key', 'private_key', 'connection', 'credential'}
    strength = 'strong' if strong & set(kinds) else ('weak' if kinds else None)
    if strength is None:
        return {'short': True, 'kinds': [], 'strength': None, 'label': '', 'fallback_kind': None}

    # 标签：抹掉敏感片段，链接换成主机名，其余文字保留。
    chars = list(text)
    for a, b in spans:
        for i in range(a, b):
            chars[i] = ' '
    for (a, b, _u), (_a, keep) in sorted(zip(urls, hosts), reverse=True):
        chars[a:b] = list(' ' + keep + ' ')
    label = _LABEL_NOISE.sub(' ', ''.join(chars))
    label = re.sub(r'\s+', ' ', label).strip(' ,，;；:：-—|/')
    if len(label) > LABEL_MAX_CHARS:  # 按码点计，与 OpenAPI VaultItemWrite.label 的 maxLength 一致
        label = label[:LABEL_MAX_CHARS - 1] + '…'
    fallback = next(k for k in _FALLBACK_ORDER if k in kinds)
    return {'short': True, 'kinds': kinds, 'strength': strength, 'label': label, 'fallback_kind': fallback}


_PRE_TRIGGER = re.compile(
    r'(?i)(?:^|[\s:：=,，])(?:root|admin|administrator|password|passwd|pwd|pass|token|secret|api[_-]?key)(?![A-Za-z0-9_])\s*[:：=]?\s*[!-~]'
    r'|(?:账号|帐号|用户名|密码|口令|密钥|令牌)\s*[:：=]?\s*[!-~]')


def live_search_allowed(text: str, command: str | None = None) -> bool:
    """实时搜索会把输入发往服务器。命中敏感特征，或看起来正要输入凭据时，停止发送。"""
    if command == 'encrypt':
        return False
    if detect_secret(text)['strength'] is not None:
        return False
    stripped = URL_RE.sub(' ', text)
    return not _PRE_TRIGGER.search(stripped)


# ---------------------------------------------------------------- 模式识别
def has_link(text: str) -> bool:
    return bool(URL_RE.search(text) or GIT_SCP_RE.search(text))


def detect_mode(text: str, has_files: bool = False, auto_encrypt_weak: str = 'encrypt', short_text_enter: str = 'search') -> dict:
    """不带命令时的自动识别（D06）。返回模式，以及弱信号在“只提示”设置下是否需要询问。
    short_text_enter 是使用者的设置，只改第 5 条：search（默认）或 memo。"""
    parsed = parse_command(text)
    if parsed['command']:
        cmd = next(c for c in COMMANDS if c['id'] == parsed['command'])
        return {'mode': cmd['mode'], 'command': cmd['id'], 'prompt_encrypt': False}
    body = text
    secret = detect_secret(body)
    prompt = False
    if secret['strength'] == 'strong' or (secret['strength'] == 'weak' and auto_encrypt_weak == 'encrypt'):
        return {'mode': 'secret', 'command': None, 'prompt_encrypt': False}
    if secret['strength'] == 'weak':
        prompt = True
    stripped = body.strip()
    lines = [ln for ln in stripped.splitlines() if ln.strip()]
    if has_files or has_link(stripped):
        mode = 'save'
    elif len(lines) <= 1 and stripped.endswith(('?', '？')):
        mode = 'ask'
    elif len(lines) > 1 or len(stripped) > LIMITS['short_text_max_chars']:
        mode = 'save'
    else:
        mode = 'memo' if short_text_enter == 'memo' else 'search'
    return {'mode': mode, 'command': None, 'prompt_encrypt': prompt}


# ---------------------------------------------------------------- 提醒时间
_CN_NUM = {'零': 0, '一': 1, '二': 2, '两': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9, '十': 10}
_WD_CN = {'一': 0, '二': 1, '三': 2, '四': 3, '五': 4, '六': 5, '日': 6, '天': 6}
_WD_EN = {'mon': 0, 'tue': 1, 'wed': 2, 'thu': 3, 'fri': 4, 'sat': 5, 'sun': 6}
_PERIOD_DEFAULT = {'凌晨': 1, '早上': 8, '明早': 8, '上午': 9, '中午': 12, '下午': 15, '傍晚': 18, '晚上': 20, '今晚': 20, '明晚': 20}
_NUM = r'(?:\d{1,2}|[零一二两三四五六七八九十]{1,3})'


def _num(s: str) -> int:
    if s.isdigit():
        return int(s)
    if s == '半':
        return 30
    if len(s) == 1:
        return _CN_NUM[s]
    if s[0] == '十':
        return 10 + (_CN_NUM[s[1]] if len(s) > 1 else 0)
    if s[-1] == '十':
        return _CN_NUM[s[0]] * 10
    if '十' in s:
        a, b = s.split('十')
        return _CN_NUM[a] * 10 + _CN_NUM[b]
    return int(''.join(str(_CN_NUM[c]) for c in s))


def parse_reminder(text: str, now_iso: str) -> dict | None:
    """规则解析开头的时间表达。解析不了返回 None，由调用方决定是否交给模型。

    now_iso 带时区偏移；结果用同一偏移。只给日期默认 09:00；无时段且钟点为 1–6 时按下午。
    """
    now = datetime.fromisoformat(now_iso)
    s = text.strip()
    day: datetime | None = None
    hour = minute = None
    period = None
    pos = 0

    def eat(rx: str, flags=0):
        nonlocal pos
        m = re.compile(rx, flags).match(s, pos)
        if m:
            pos = m.end()
        return m

    # 相对时长：N 分钟后 / in N hours
    m = eat(rf'({_NUM}|半)\s*(分钟|小时|天|周)(?:以)?后') or eat(r'in\s+(\d+)\s*(minute|min|hour|day|week)s?\b', re.I)
    if m:
        n, unit = m.group(1), m.group(2).lower()
        qty = 0.5 if n == '半' else _num(n)
        delta = {'分钟': timedelta(minutes=qty), 'minute': timedelta(minutes=qty), 'min': timedelta(minutes=qty),
                 '小时': timedelta(hours=qty), 'hour': timedelta(hours=qty),
                 '天': timedelta(days=qty), 'day': timedelta(days=qty),
                 '周': timedelta(weeks=qty), 'week': timedelta(weeks=qty)}[unit]
        at = (now + delta).replace(second=0, microsecond=0)
        return {'remind_at': at.isoformat(), 'content': s[pos:].strip(' ，,:：'), 'in_past': False}

    m = eat(r'(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})')
    if m:
        day = now.replace(year=int(m.group(1)), month=int(m.group(2)), day=int(m.group(3)))
    if day is None:
        m = eat(r'(\d{1,2})月(\d{1,2})[日号]?')
        if m:
            day = now.replace(month=int(m.group(1)), day=int(m.group(2)))
            if day.date() < now.date():
                day = day.replace(year=day.year + 1)
    if day is None:
        m = eat(r'(大后天|后天|明天|明早|明晚|今天|今晚)') or eat(r'(today|tonight|tomorrow)\b', re.I)
        if m:
            w = m.group(1).lower()
            off = {'今天': 0, '今晚': 0, 'today': 0, 'tonight': 0, '明天': 1, '明早': 1, '明晚': 1,
                   'tomorrow': 1, '后天': 2, '大后天': 3}[w]
            day = now + timedelta(days=off)
            period = {'今晚': '今晚', 'tonight': '今晚', '明早': '明早', '明晚': '明晚'}.get(w)
    if day is None:
        m = eat(r'(下下|下|本|这)?(?:周|星期|礼拜)([一二三四五六日天])')
        if m:
            target = _WD_CN[m.group(2)]
            monday = now - timedelta(days=now.weekday())
            if m.group(1) in ('下', '下下'):
                day = monday + timedelta(days=target + (7 if m.group(1) == '下' else 14))
            elif m.group(1) in ('本', '这'):
                day = monday + timedelta(days=target)
            else:
                day = now + timedelta(days=(target - now.weekday()) % 7)
                period = period or '__nearest__'  # 若解析后的时刻已过，顺延一周
        else:
            m = eat(r'(next\s+)?(mon|tue|wed|thu|fri|sat|sun)[a-z]*\b', re.I)
            if m:
                target = _WD_EN[m.group(2).lower()]
                monday = now - timedelta(days=now.weekday())
                if m.group(1):
                    day = monday + timedelta(days=target + 7)
                else:
                    day = now + timedelta(days=(target - now.weekday()) % 7)
                    period = '__nearest__'
    nearest = period == '__nearest__'
    if nearest:
        period = None

    eat(r'[\sT]*')
    m = eat(r'(凌晨|早上|上午|中午|下午|傍晚|晚上)')
    if m:
        period = m.group(1)
    eat(r'\s*')
    m = eat(rf'({_NUM})\s*[点时](?:(半)|(一刻)|(三刻)|({_NUM})分?)?')
    if m:
        hour = _num(m.group(1))
        minute = 30 if m.group(2) else 15 if m.group(3) else 45 if m.group(4) else (_num(m.group(5)) if m.group(5) else 0)
    else:
        m = eat(r'(\d{1,2})[:：](\d{2})(?:\s*(am|pm))?', re.I) or eat(r'(\d{1,2})()\s*(am|pm)\b', re.I)
        if m:
            hour, minute = int(m.group(1)), int(m.group(2) or 0)
            ap = (m.group(3) or '').lower()
            if ap == 'pm' and hour < 12:
                hour += 12
            if ap == 'am' and hour == 12:
                hour = 0
            if ap or m.group(2):
                period = '__explicit__'  # 写了 am/pm 或 HH:MM 的按字面，不套用下午推断

    if day is None and hour is None and period is None:
        return None
    if day is None:
        day = now
    if hour is None:
        hour, minute = (_PERIOD_DEFAULT[period], 0) if period in _PERIOD_DEFAULT else (9, 0)
    elif period in ('下午', '傍晚', '晚上', '今晚', '明晚') and hour < 12:
        hour += 12
    elif period == '中午' and hour < 11:
        hour += 12
    elif period is None and 1 <= hour <= 6:
        hour += 12
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    at = day.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if nearest and at <= now:
        at += timedelta(days=7)
    return {'remind_at': at.isoformat(), 'content': s[pos:].strip(' ，,:：'), 'in_past': at <= now}


# ---------------------------------------------------------------- 链接清单与类型
_LIST_MARK = re.compile(r'^\s*(?:[-*+•]|\d+[.)、])\s*')


def _clean_note(line: str) -> str:
    line = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1 ', line)  # [文字](链接) 只留文字
    line = URL_RE.sub(' ', line)
    line = GIT_SCP_RE.sub(' ', line)
    line = _LIST_MARK.sub('', line)
    return re.sub(r'\s+', ' ', line).strip(' :：-—|,，。;；[]()')


def parse_link_file(text: str, kind: str = 'any') -> list[dict]:
    """从 txt/md 里找链接和备注：同一行的文字优先，否则取紧邻上方、不含链接的那一行。

    kind='github' 只取仓库链接，并按仓库去重；kind='any' 取全部 http(s) 链接。
    """
    out: list[dict] = []
    seen: set[str] = set()
    carry = ''
    for raw in text.splitlines():
        if not raw.strip():
            carry = ''
            continue
        found = [m.group().rstrip(TRAILING_PUNCT) for m in URL_RE.finditer(raw)]
        found += [f'https://{m.group(1)}/{m.group(2)}/{m.group(3)}' for m in GIT_SCP_RE.finditer(raw)]
        if not found:
            carry = _clean_note(raw.lstrip('#').strip())
            continue
        note = _clean_note(raw) or carry
        for u in found:
            if kind == 'github':
                repo = github_candidate(u)
                if not repo:
                    continue
                key, url = repo, f'https://github.com/{repo}'
            else:
                key = url = u
            if key in seen:
                continue
            seen.add(key)
            out.append({'url': url, 'note': note})
    return out


_VIDEO_RULES = [
    (r'(?:^|\.)youtube\.com$', r'^/(?:watch|shorts/|live/)'), (r'^youtu\.be$', r'^/.+'),
    (r'(?:^|\.)bilibili\.com$', r'^/video/'), (r'^b23\.tv$', r'^/.+'),
    (r'^v\.qq\.com$', r'^/x/'), (r'(?:^|\.)vimeo\.com$', r'^/\d+'),
    (r'(?:^|\.)douyin\.com$', r'^/video/'), (r'(?:^|\.)tiktok\.com$', r'/video/'),
    (r'(?:^|\.)ixigua\.com$', r'^/\d+'),
]
_FORGE_RESERVED = {'explore', 'topics', 'search', 'login', 'users', 'groups', 'help', 'about', 'pricing', 'features', '-'}


def classify_url(url: str) -> str:
    """抓取前的链接类型判定：project / video / article / website。抓取后正文过短的 article 再降为 website。"""
    if GIT_SCP_RE.search(url):
        return 'project'
    p = urlsplit(url)
    host, path = (p.hostname or '').lower(), p.path or '/'
    if github_candidate(url):
        return 'project'
    if host in ('gitee.com', 'gitlab.com'):
        parts = [x for x in path.split('/') if x]
        if len(parts) >= 2 and parts[0].lower() not in _FORGE_RESERVED:
            return 'project'
    for h, pth in _VIDEO_RULES:
        if re.search(h, host) and re.search(pth, path):
            return 'video'
    if path in ('', '/') and not p.query:
        return 'website'
    return 'article'


# ---------------------------------------------------------------- 代码块归一化
_LANG_CLASS = re.compile(r'(?:^|\s)(?:language|lang)-([A-Za-z0-9+#_.\-]+)')
_BRUSH = re.compile(r'brush:\s*([A-Za-z0-9+#]+)')
_DECOR = ('gutter', 'lineno', 'linenos', 'line-numbers-rows', 'line-number', 'code-snippet__line-index', 'hljs-ln-numbers')
_LINE_CLASSES = {'line', 'code-line', 'hljs-ln-line', 'cl'}


def _classes(el: Tag) -> list[str]:
    c = el.get('class') or []
    return c if isinstance(c, list) else str(c).split()


def _language(pre: Tag) -> str | None:
    chain = [pre] + list(pre.find_all(True, limit=4)) + list(pre.parents)[:6]
    for el in chain:
        if not isinstance(el, Tag):
            continue
        for attr in ('data-lang', 'data-language'):
            if el.get(attr):
                return str(el[attr]).strip().lower()
        cls = ' '.join(_classes(el))
        m = _LANG_CLASS.search(cls) or _BRUSH.search(cls)
        if m:
            return m.group(1).lower()
    return None


def _strip_decor(pre: Tag) -> None:
    for el in list(pre.find_all(True)):
        if el.decomposed:
            continue
        cls = _classes(el)
        if el.name == 'button' or any(d in c for c in cls for d in _DECOR) or any('copy' in c.lower() for c in cls):
            el.decompose()


def _top_lines(pre: Tag) -> list[Tag]:
    """带“行”类名、且不嵌在另一个行元素里的元素。"""
    out = []
    for e in pre.find_all(True):
        if not (_LINE_CLASSES & set(_classes(e))):
            continue
        anc, nested = e.parent, False
        while anc is not None and anc is not pre:
            if isinstance(anc, Tag) and (_LINE_CLASSES & set(_classes(anc))):
                nested = True
                break
            anc = anc.parent
        if not nested:
            out.append(e)
    return out


def _line_text(el: Tag) -> str:
    for br in el.find_all('br'):
        br.replace_with('\n')
    return el.get_text().rstrip('\n')


def normalize_code_blocks(html: str) -> list[dict]:
    """把网页里的代码容器还原成 [{language, code}]。code 保留缩进与内部空行，去掉首尾空行。"""
    soup = BeautifulSoup(html, 'html.parser')
    for el in soup.find_all(['script', 'style']):
        el.decompose()
    blocks: list[dict] = []
    containers = [el for el in soup.find_all(['pre', 'td'])
                  if el.name == 'pre' or ('code' in _classes(el) and not el.find('pre'))]
    for pre in containers:
        if pre.decomposed or pre.find_parent('pre'):
            continue
        if any(any(d in c for d in _DECOR) for anc in pre.parents if isinstance(anc, Tag) for c in _classes(anc)):
            continue  # 行号列里的 pre
        language = _language(pre)
        _strip_decor(pre)
        code_children = pre.find_all('code', recursive=False)
        line_els = _top_lines(pre)
        list_items = pre.find_all('li')
        if len(code_children) > 1:
            lines = [_line_text(c) for c in code_children]
        elif line_els:
            lines = [_line_text(e) for e in line_els]
        elif list_items:
            lines = [_line_text(li) for li in list_items]
        else:
            lines = [_line_text(pre)]
        code = '\n'.join(lines).replace('\xa0', ' ').replace('\r\n', '\n').replace('\r', '\n')
        code = re.sub(r'^\n+|\s+\Z', '', code)
        if code:
            blocks.append({'language': language, 'code': code})
    return blocks


# ---------------------------------------------------------------- Obsidian
_FENCE = re.compile(r'```[\s\S]*?```|~~~[\s\S]*?~~~|`[^`\n]*`')


def parse_obsidian(md: str) -> dict:
    """解析一篇 Obsidian 笔记：头部标签、行内标签、双链、嵌入、相对路径图片。"""
    tags: list[str] = []
    body = md
    m = re.match(r'^---\n([\s\S]*?)\n---\n?', md)
    if m:
        body = md[m.end():]
        try:
            fm = yaml.safe_load(m.group(1)) or {}
        except yaml.YAMLError:
            fm = {}
        raw = fm.get('tags', fm.get('tag', [])) if isinstance(fm, dict) else []
        if isinstance(raw, str):
            raw = re.split(r'[,\s]+', raw)
        tags += [str(t).lstrip('#').strip() for t in (raw or []) if str(t).strip()]
    plain = _FENCE.sub(' ', body)
    for t in re.findall(r'(?<![\w/#&(\[])#([A-Za-z0-9_一-鿿][\w一-鿿/\-]*)', plain):
        if not t.isdigit():
            tags.append(t)
    embeds = [x.strip() for x in re.findall(r'!\[\[([^\]|]+)(?:\|[^\]]*)?\]\]', plain)]
    links = [x.strip() for x in re.findall(r'(?<!!)\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]', plain)]
    images = []
    for href in re.findall(r'!\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)', plain):
        if not re.match(r'^[a-zA-Z][a-zA-Z0-9+.\-]*:', href) and not href.startswith(('//', '#')):
            images.append(unquote(href))
    dedup = lambda xs: list(dict.fromkeys(xs))
    return {'tags': dedup(tags), 'wikilinks': dedup(links), 'embeds': dedup(embeds), 'images': dedup(images)}


# ---------------------------------------------------------------- 浏览器书签文件（Netscape 格式）
_BM_TOKEN = re.compile(r'<H3[^>]*>(?P<folder>.*?)</H3>|<(?P<open>DL)\b[^>]*>|</(?P<close>DL)>|<A\b(?P<attrs>[^>]*)>(?P<title>.*?)</A>',
                       re.I | re.S)


def parse_bookmarks_html(html: str) -> list[dict]:
    """返回 [{url, title, folders}]。只收 http(s) 链接；同一链接只保留第一次出现；文件夹路径作为标签建议。"""
    import html as _html
    stack: list[str | None] = []
    pending: str | None = None
    seen: set[str] = set()
    out: list[dict] = []
    for m in _BM_TOKEN.finditer(html):
        if m.group('folder') is not None:
            pending = _html.unescape(re.sub(r'<[^>]+>', '', m.group('folder'))).strip()
        elif m.group('open'):
            stack.append(pending)
            pending = None
        elif m.group('close'):
            if stack:
                stack.pop()
        else:
            href = re.search(r'HREF\s*=\s*"([^"]*)"', m.group('attrs'), re.I)
            url = _html.unescape(href.group(1)).strip() if href else ''
            if not re.match(r'^https?://', url, re.I) or url in seen:
                continue
            seen.add(url)
            title = _html.unescape(re.sub(r'<[^>]+>', '', m.group('title'))).strip()
            out.append({'url': url, 'title': title, 'folders': [f for f in stack if f]})
    return out


# ---------------------------------------------------------------- 印象笔记 ENEX
def parse_enex(xml_text: str) -> list[dict]:
    """返回每条笔记的标题、标签、来源链接、创建时间、正文文字、附件数。

    ENEX 是不可信输入。这里在解析前拒绝任何实体声明；产品实现必须使用禁用实体与外部引用的 XML 解析器。
    """
    import xml.etree.ElementTree as ET
    if re.search(r'<!ENTITY', xml_text, re.I):
        raise ValueError('ENEX 含实体声明，拒绝解析')
    cleaned = re.sub(r'<!DOCTYPE[^>]*>', '', xml_text, count=1)
    root = ET.fromstring(cleaned.encode('utf-8'))
    notes = []
    for note in root.iter('note'):
        raw = note.findtext('content') or ''
        raw = re.sub(r'<\?xml[^>]*\?>|<!DOCTYPE[^>]*>', '', raw)
        soup = BeautifulSoup(raw, 'html.parser')
        text = '\n'.join(s.strip() for s in soup.get_text('\n').split('\n') if s.strip())
        created = note.findtext('created')
        iso = None
        if created and re.fullmatch(r'\d{8}T\d{6}Z', created):
            iso = f'{created[0:4]}-{created[4:6]}-{created[6:8]}T{created[9:11]}:{created[11:13]}:{created[13:15]}Z'
        attrs = note.find('note-attributes')
        notes.append({'title': (note.findtext('title') or '').strip(), 'tags': [t.text.strip() for t in note.findall('tag') if t.text],
                      'source_url': (attrs.findtext('source-url') if attrs is not None else None) or None,
                      'created': iso, 'text': text, 'attachments': len(note.findall('resource'))})
    return notes
