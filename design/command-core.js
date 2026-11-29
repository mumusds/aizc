/* 知藏命令栏规则的 JavaScript 参考实现（设计页面使用，也可作为前端 command-core 包的起点）。
 *
 * 覆盖：命令匹配、命令解析、敏感内容检测与标签生成、边输边搜防护、模式自动识别、提醒时间解析。
 * 验收标准是 contracts/vectors/ 下的 command_match.json、mode_detect.json、secret_detect.json、reminder_parse.json；
 * design/command-core.test.mjs 用 Node 逐条运行这些向量。2.1 起也包含提醒时间解析（reminder_parse.json）。
 *
 * 浏览器里挂在 window.ZC 上；Node 里是 module.exports。需要传入 commands.json 的内容与 enums.json 的 limits。
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.ZC = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const W = '[\\p{L}\\p{N}_]';                       // Python 的 \w（Unicode）
  const WB = `(?<!${W})`, WE = `(?!${W})`;           // Python 的 \b，用于词首与词尾
  const B = '(?<![A-Za-z0-9_])', E = '(?![A-Za-z0-9_])';   // 只看 ASCII 的词边界
  const ASCII = '[!-~]+';
  const URL_SRC = 'https?://[^\\s<>"\']+';
  const GIT_SCP_SRC = `${WB}git@([A-Za-z0-9.-]+):([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\\.git)?(?=$|[\\s,，;；])`;
  const TRAILING = '。，；、,;)）】》>';
  const PW_KW = `(?:密码|口令|${B}(?:password|passwd|pwd|pass)${E})`;
  const KNOWN_USERS = `${B}(?:root|admin|administrator|sa|ubuntu|postgres|mysql)${E}`;
  const USERNAME_SRC = `(?:(?:账号|帐号|用户名|${B}username${E})\\s*[:：=]?\\s*|(?:用户|${B}(?:user|login)${E})\\s*[:：=]\\s*)(${ASCII})`;
  const IP_SRC = '(?<![\\d.])(?:(?:25[0-5]|2[0-4]\\d|1?\\d?\\d)\\.){3}(?:25[0-5]|2[0-4]\\d|1?\\d?\\d)(?::\\d{1,5})?(?![\\d.])';
  const EMAIL_SRC = '[A-Za-z0-9._%+\\-]+@[A-Za-z0-9\\-]+(?:\\.[A-Za-z0-9\\-]+)*\\.[A-Za-z]{2,}';
  const PEM_SRC = '-----BEGIN [A-Z ]*PRIVATE KEY-----[\\s\\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$(?![\\s\\S]))';
  const CONN_SRC = `${WB}[a-zA-Z][a-zA-Z0-9+.\\-]*://[^\\s/:@]+:[^\\s/@]+@[^\\s/]+\\S*`;
  const KEY_SRCS = [
    [`${WB}sk-[A-Za-z0-9_\\-]{16,}`, 'gu'],
    [`${WB}gh[pousr]_[A-Za-z0-9]{20,}`, 'gu'],
    [`${WB}github_pat_[A-Za-z0-9_]{20,}`, 'gu'],
    [`${WB}AKIA[0-9A-Z]{16}${WE}`, 'gu'],
    [`${WB}xox[baprs]-[A-Za-z0-9\\-]{10,}`, 'gu'],
    ['(?:api[_-]?key|access[_-]?key|secret[_-]?key|token|密钥|令牌)\\s*[:=：]\\s*[!-~]{8,}', 'giu'],
  ];
  const FALLBACK_ORDER = ['private_key', 'api_key', 'connection', 'credential', 'ip', 'email'];
  const LABEL_NOISE = new RegExp(`(?:密码|口令|账号|帐号|用户名|${B}(?:password|passwd|pwd|pass|username)${E})\\s*[:：=]?`, 'giu');
  const PRE_TRIGGER = new RegExp(
    '(?:^|[\\s:：=,，])(?:root|admin|administrator|password|passwd|pwd|pass|token|secret|api[_-]?key)(?![A-Za-z0-9_])\\s*[:：=]?\\s*[!-~]' +
    '|(?:账号|帐号|用户名|密码|口令|密钥|令牌)\\s*[:：=]?\\s*[!-~]', 'iu');
  const LINE_SPLIT = new RegExp('\\r\\n|[\\n\\r\\x0b\\x0c\\x1c\\x1d\\x1e\\x85\\u{2028}\\u{2029}]', 'u');

  const re = (src, flags) => new RegExp(src, flags);
  const all = (src, flags, text) => Array.from(text.matchAll(re(src, flags)));
  const rstripChars = (s, chars) => { let e = s.length; while (e > 0 && chars.includes(s[e - 1])) e--; return s.slice(0, e); };
  const stripChars = (s, chars) => { let a = 0, e = s.length; while (a < e && chars.includes(s[a])) a++; while (e > a && chars.includes(s[e - 1])) e--; return s.slice(a, e); };
  const lines = (s) => s.split(LINE_SPLIT).filter((ln) => ln.trim() !== '');

  function create(registry, limits) {
    const COMMANDS = registry.commands;
    const keys = (c) => [c.name_zh].concat(c.aliases);
    const norm = (t) => t.normalize('NFKC').toLowerCase();

    function matchCommands(token) {
      const t = norm(token);
      if (t === '') return COMMANDS.map((c) => c.id);
      const exact = COMMANDS.filter((c) => keys(c).includes(t)).map((c) => c.id);
      const prefix = COMMANDS.filter((c) => !exact.includes(c.id) && keys(c).some((k) => k.startsWith(t))).map((c) => c.id);
      return exact.concat(prefix);
    }

    function parseCommand(text) {
      const m = /^\/(\S*)(?:\s+([\s\S]*))?$/.exec(text);
      if (!m) return { command: null, unknown: false, rest: text };
      const token = m[1], rest = m[2] || '';
      if (token === '') return { command: null, unknown: false, rest };
      const found = matchCommands(token);
      if (!found.length) return { command: null, unknown: true, rest: text };
      return { command: found[0], unknown: false, rest: rest.trim() };
    }

    function pwlike(tok) {
      if (tok.length < 6 || !re(`^${ASCII}$`, 'u').test(tok)) return false;
      const classes = [/[A-Za-z]/, /\d/, /[^A-Za-z0-9]/].filter((p) => p.test(tok)).length;
      return classes >= 2 || /^\d+$/.test(tok);
    }

    function detectSecret(text) {
      const none = (short) => ({ short, kinds: [], strength: null, label: '', fallback_kind: null });
      const spans = [], kinds = [];
      const hit = (kind, a, b) => { spans.push([a, b]); if (!kinds.includes(kind)) kinds.push(kind); };
      const span = (m, off = 0) => [off + m.index, off + m.index + m[0].length];

      for (const m of all(PEM_SRC, 'gu', text)) hit('private_key', ...span(m));
      const residual = text.replace(re(PEM_SRC, 'gu'), ' ');
      const short = lines(residual).length <= limits.secret_short_max_lines && residual.trim().length <= limits.secret_short_max_chars;
      if (!short) return none(false);

      let work = text;
      const blank = (a, b) => { work = work.slice(0, a) + ' '.repeat(b - a) + work.slice(b); };
      spans.forEach(([a, b]) => blank(a, b));
      for (const m of all(CONN_SRC, 'gu', work)) hit('connection', ...span(m));
      spans.slice().forEach(([a, b]) => blank(a, b));
      for (const [src, flags] of KEY_SRCS) {
        for (const m of all(src, flags, work)) { hit('api_key', ...span(m)); blank(...span(m)); }
      }

      const urls = all(URL_SRC, 'gu', work).map((m) => [m.index, m.index + m[0].length, rstripChars(m[0], TRAILING)]);
      const hosts = [];
      for (const [a, b, u] of urls) {
        let host = '';
        try { host = new URL(u).hostname; } catch (e) { host = ''; }
        hosts.push(re(`^${IP_SRC}$`, 'u').test(host) ? '' : host);
        for (const m of all(IP_SRC, 'gu', work.slice(a, b))) hit('ip', ...span(m, a));
        blank(a, b);
      }

      for (const m of all(`${PW_KW}\\s*([:：=]?)\\s*(${ASCII})`, 'giu', work)) {
        if ((m[1] && m[2].length >= 4) || pwlike(m[2])) hit('credential', ...span(m));
      }
      const usernames = all(USERNAME_SRC, 'giu', work);
      for (const m of usernames) {
        const end = m.index + m[0].length;
        const nxt = re(`^\\s+(${ASCII})`, 'u').exec(work.slice(end));
        if (nxt && pwlike(nxt[1])) hit('credential', m.index, end + nxt[0].length);
      }
      for (const m of all(`${KNOWN_USERS}\\s+(${ASCII})`, 'giu', work)) {
        if (pwlike(m[1])) hit('credential', ...span(m));
      }
      if (urls.length && usernames.length) usernames.forEach((m) => hit('credential', ...span(m)));
      if (kinds.includes('credential')) {
        usernames.forEach((m) => spans.push(span(m)));
        all(KNOWN_USERS, 'giu', work).forEach((m) => spans.push(span(m)));
      }
      spans.forEach(([a, b]) => blank(a, b));

      for (const m of all(IP_SRC, 'gu', work)) hit('ip', ...span(m));
      for (const m of all(EMAIL_SRC, 'gu', work)) {
        const end = m.index + m[0].length;
        if (m[0].split('@', 1)[0] === 'git' && work[end] === ':') continue;   // git@host:owner/repo 是仓库地址
        hit('email', m.index, end);
      }

      const strong = ['api_key', 'private_key', 'connection', 'credential'];
      const strength = kinds.some((k) => strong.includes(k)) ? 'strong' : (kinds.length ? 'weak' : null);
      if (strength === null) return none(true);

      // 标签：抹掉敏感片段，链接换成主机名，其余文字保留。
      const chars = Array.from({ length: text.length }, (_, i) => text[i]);
      spans.forEach(([a, b]) => { for (let i = a; i < b; i++) chars[i] = ' '; });
      urls.map((u, i) => [u, hosts[i]]).sort((x, y) => y[0][0] - x[0][0])
        .forEach(([[a, b], keep]) => chars.splice(a, b - a, ...(' ' + keep + ' ')));
      let label = chars.join('').replace(LABEL_NOISE, ' ');
      label = stripChars(label.replace(/\s+/gu, ' '), ' ,，;；:：-—|/');
      const cp = Array.from(label);  // 按码点截断，与 VaultItemWrite.label 的 maxLength 一致
      if (cp.length > 200) label = cp.slice(0, 199).join('') + '…';
      return { short: true, kinds, strength, label, fallback_kind: FALLBACK_ORDER.find((k) => kinds.includes(k)) };
    }

    function liveSearchAllowed(text, command) {
      if (command === 'encrypt') return false;
      if (detectSecret(text).strength !== null) return false;
      return !PRE_TRIGGER.test(text.replace(re(URL_SRC, 'gu'), ' '));
    }

    const hasLink = (text) => re(URL_SRC, 'u').test(text) || re(GIT_SCP_SRC, 'u').test(text);

    function detectMode(text, opts) {
      const o = Object.assign({ hasFiles: false, autoEncryptWeak: 'encrypt', shortTextEnter: 'search' }, opts);
      const parsed = parseCommand(text);
      if (parsed.command) {
        const cmd = COMMANDS.find((c) => c.id === parsed.command);
        return { mode: cmd.mode, command: cmd.id, prompt_encrypt: false };
      }
      const secret = detectSecret(text);
      if (secret.strength === 'strong' || (secret.strength === 'weak' && o.autoEncryptWeak === 'encrypt')) {
        return { mode: 'secret', command: null, prompt_encrypt: false };
      }
      const prompt = secret.strength === 'weak';
      const stripped = text.trim();
      const n = lines(stripped).length;
      let mode;
      if (o.hasFiles || hasLink(stripped)) mode = 'save';
      else if (n <= 1 && /[?？]$/.test(stripped)) mode = 'ask';
      else if (n > 1 || Array.from(stripped).length > limits.short_text_max_chars) mode = 'save';
      else mode = o.shortTextEnter === 'memo' ? 'memo' : 'search';  // 使用者的设置只改第 5 条（D06）
      return { mode, command: null, prompt_encrypt: prompt };
    }


    // ---- 提醒时间解析（规格：validation/reference_v2.py 的 parse_reminder；向量：contracts/vectors/reminder_parse.json）
    // nowIso 带时区偏移；全部按“墙上时钟”计算，结果用同一个偏移。解析不了返回 null。
    const CN = { 零: 0, 一: 1, 二: 2, 两: 2, 三: 3, 四: 4, 五: 5, 六: 6, 七: 7, 八: 8, 九: 9, 十: 10 };
    const WD_CN = { 一: 0, 二: 1, 三: 2, 四: 3, 五: 4, 六: 5, 日: 6, 天: 6 };
    const WD_EN = { mon: 0, tue: 1, wed: 2, thu: 3, fri: 4, sat: 5, sun: 6 };
    const PERIOD = { 凌晨: 1, 早上: 8, 明早: 8, 上午: 9, 中午: 12, 下午: 15, 傍晚: 18, 晚上: 20, 今晚: 20, 明晚: 20 };
    const NUM = '(?:\\d{1,2}|[零一二两三四五六七八九十]{1,3})';
    const num = (x) => {
      if (/^\d+$/.test(x)) return parseInt(x, 10);
      if (x === '半') return 30;
      if (x.length === 1) return CN[x];
      if (x[0] === '十') return 10 + (x.length > 1 ? CN[x[1]] : 0);
      if (x[x.length - 1] === '十') return CN[x[0]] * 10;
      if (x.includes('十')) { const [a, b] = x.split('十'); return CN[a] * 10 + CN[b]; }
      return parseInt(Array.from(x).map((c) => CN[c]).join(''), 10);
    };

    function parseReminder(text, nowIso) {
      const mo = /^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)(?::(\d\d))?(?:\.\d+)?(Z|[+-]\d\d:\d\d)$/.exec(nowIso);
      if (!mo) throw new Error('nowIso 需要带时区偏移');
      const off = mo[7] === 'Z' ? '+00:00' : mo[7];
      const MIN = 60000, DAY = 86400000, p2 = (n) => String(n).padStart(2, '0');
      const now = Date.UTC(+mo[1], +mo[2] - 1, +mo[3], +mo[4], +mo[5], +(mo[6] || 0));
      const parts = (ms) => { const d = new Date(ms); return [d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate(), d.getUTCHours(), d.getUTCMinutes()]; };
      const fmt = (ms) => { const [y, m, d, h, mi] = parts(ms); return `${y}-${p2(m + 1)}-${p2(d)}T${p2(h)}:${p2(mi)}:00${off}`; };
      const midnight = (ms) => { const [y, m, d] = parts(ms); return Date.UTC(y, m, d); };
      const weekday = (ms) => (new Date(ms).getUTCDay() + 6) % 7;
      const ymd = (y, m, d) => { const ms = Date.UTC(y, m - 1, d); const q = parts(ms); return q[0] === y && q[1] === m - 1 && q[2] === d ? ms : NaN; };
      const s = text.trim();
      const strip = (x) => x.replace(/^[\s，,:：]+|[\s，,:：]+$/g, '');
      const E2 = '(?![\\p{L}\\p{N}_])';
      let pos = 0, day = null, hour = null, minute = null, period = null;
      const eat = (src, flags = '') => { const r = new RegExp(src, flags + 'uy'); r.lastIndex = pos; const m = r.exec(s); if (m) pos = r.lastIndex; return m; };

      let m = eat(`(${NUM}|半)\\s*(分钟|小时|天|周)(?:以)?后`) || eat(`in\\s+(\\d+)\\s*(minute|min|hour|day|week)s?${E2}`, 'i');
      if (m) {
        const qty = m[1] === '半' ? 0.5 : num(m[1]);
        const unit = { 分钟: MIN, minute: MIN, min: MIN, 小时: 60 * MIN, hour: 60 * MIN, 天: DAY, day: DAY, 周: 7 * DAY, week: 7 * DAY }[m[2].toLowerCase()];
        const at = Math.floor((now + qty * unit) / MIN) * MIN;
        return { remind_at: fmt(at), content: strip(s.slice(pos)), in_past: false };
      }
      m = eat('(\\d{4})[-/.](\\d{1,2})[-/.](\\d{1,2})');
      if (m) { day = ymd(+m[1], +m[2], +m[3]); if (Number.isNaN(day)) return null; }
      if (day === null) {
        m = eat('(\\d{1,2})月(\\d{1,2})[日号]?');
        if (m) {
          const y = parts(now)[0];
          day = ymd(y, +m[1], +m[2]);
          if (Number.isNaN(day)) return null;
          if (day < midnight(now)) day = ymd(y + 1, +m[1], +m[2]);
        }
      }
      if (day === null) {
        m = eat('(大后天|后天|明天|明早|明晚|今天|今晚)') || eat(`(today|tonight|tomorrow)${E2}`, 'i');
        if (m) {
          const w = m[1].toLowerCase();
          day = midnight(now) + { 今天: 0, 今晚: 0, today: 0, tonight: 0, 明天: 1, 明早: 1, 明晚: 1, tomorrow: 1, 后天: 2, 大后天: 3 }[w] * DAY;
          period = { 今晚: '今晚', tonight: '今晚', 明早: '明早', 明晚: '明晚' }[w] || null;
        }
      }
      let nearest = false;
      if (day === null) {
        const monday = midnight(now) - weekday(now) * DAY;
        m = eat('(下下|下|本|这)?(?:周|星期|礼拜)([一二三四五六日天])');
        if (m) {
          const target = WD_CN[m[2]];
          if (m[1] === '下' || m[1] === '下下') day = monday + (target + (m[1] === '下' ? 7 : 14)) * DAY;
          else if (m[1] === '本' || m[1] === '这') day = monday + target * DAY;
          else { day = midnight(now) + ((target - weekday(now) + 7) % 7) * DAY; nearest = true; }
        } else {
          m = eat(`(next\\s+)?(mon|tue|wed|thu|fri|sat|sun)[a-z]*${E2}`, 'i');
          if (m) {
            const target = WD_EN[m[2].toLowerCase()];
            if (m[1]) day = monday + (target + 7) * DAY;
            else { day = midnight(now) + ((target - weekday(now) + 7) % 7) * DAY; nearest = true; }
          }
        }
      }
      eat('[\\sT]*');
      m = eat('(凌晨|早上|上午|中午|下午|傍晚|晚上)');
      if (m) period = m[1];
      eat('\\s*');
      m = eat(`(${NUM})\\s*[点时](?:(半)|(一刻)|(三刻)|(${NUM})分?)?`);
      if (m) {
        hour = num(m[1]);
        minute = m[2] ? 30 : m[3] ? 15 : m[4] ? 45 : (m[5] ? num(m[5]) : 0);
      } else {
        m = eat('(\\d{1,2})[:：](\\d{2})(?:\\s*(am|pm))?', 'i') || eat(`(\\d{1,2})()\\s*(am|pm)${E2}`, 'i');
        if (m) {
          hour = +m[1]; minute = +(m[2] || 0);
          const ap = (m[3] || '').toLowerCase();
          if (ap === 'pm' && hour < 12) hour += 12;
          if (ap === 'am' && hour === 12) hour = 0;
          if (ap || m[2]) period = '__explicit__';
        }
      }
      if (day === null && hour === null && period === null) return null;
      if (day === null) day = midnight(now);
      if (hour === null) { hour = period in PERIOD ? PERIOD[period] : 9; minute = 0; }
      else if (['下午', '傍晚', '晚上', '今晚', '明晚'].includes(period) && hour < 12) hour += 12;
      else if (period === '中午' && hour < 11) hour += 12;
      else if (period === null && hour >= 1 && hour <= 6) hour += 12;
      if (!(hour >= 0 && hour <= 23 && minute >= 0 && minute <= 59)) return null;
      let at = day + hour * 60 * MIN + minute * MIN;
      if (nearest && at <= now) at += 7 * DAY;
      return { remind_at: fmt(at), content: strip(s.slice(pos)), in_past: at <= now };
    }

    return { matchCommands, parseCommand, detectSecret, liveSearchAllowed, detectMode, parseReminder, commands: COMMANDS };
  }

  return { create };
});
