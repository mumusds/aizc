/* 知藏原型的公共部分：语言、主题、本地存储、提示、对话框、事件委托、命令栏组件。
   三个应用（web、admin、extension）共用。原型没有后端：数据存在浏览器本地（localStorage），
   正式实现时把各应用里的 api.* 换成 contracts/openapi.yaml 的对应操作即可。 */
(function (root) {
  'use strict';
  const doc = document, html = doc.documentElement;
  const qs = new URLSearchParams(location.search);
  const ls = { get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }, set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* 预览环境可能没有存储 */ } }, del(k) { try { localStorage.removeItem(k); } catch (e) { /* 同上 */ } } };
  const $ = (s, r) => (r || doc).querySelector(s), $$ = (s, r) => Array.from((r || doc).querySelectorAll(s));
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const uid = () => 'x' + Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);

  // ---- 语言：T('中文', 'English')。产品实现使用 contracts/i18n 的文案目录。
  let lang = qs.get('lang') || ls.get('zc-lang') || 'zh';
  const T = (zh, en) => (lang === 'en' && en != null ? en : zh);
  const setLang = (l) => { lang = l; ls.set('zc-lang', l); html.lang = l === 'en' ? 'en' : 'zh-CN'; };
  html.lang = lang === 'en' ? 'en' : 'zh-CN';

  // ---- 主题
  const applyTheme = (t) => { if (t === 'dark' || t === 'light') html.dataset.theme = t; else delete html.dataset.theme; };
  applyTheme(qs.get('theme') || ls.get('zc-theme'));
  const isDark = () => (html.dataset.theme ? html.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches);
  const setTheme = (t) => { applyTheme(t); if (t === 'system') ls.del('zc-theme'); else ls.set('zc-theme', t); };

  // ---- 图标与小部件
  const ICON = {
    home: '<path d="M4 11.5 12 5l8 6.5"/><path d="M6.5 10v9h11v-9"/>', library: '<path d="M5 5h3v14H5zM10.5 5h3v14h-3z"/><path d="m16 6.5 2.8-.8 3 12.6-2.8.8z"/>',
    repo: '<path d="M9 7 4 12l5 5M15 7l5 5-5 5"/>', link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3A4 4 0 0 0 11 18.7l1-1"/>',
    memo: '<path d="M6 4h9l4 4v12H6z"/><path d="M9 11h7M9 15h5"/>', later: '<path d="M7 4h10v16l-5-3.5L7 20z"/>', clock: '<circle cx="12" cy="12" r="8"/><path d="M12 8v4.5l3 2"/>',
    lock: '<rect x="5.5" y="10.5" width="13" height="9" rx="2"/><path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5"/>', spark: '<path d="M12 4v4M12 16v4M4 12h4M16 12h4M6.5 6.5l2.5 2.5M15 15l2.5 2.5M17.5 6.5 15 9M9 15l-2.5 2.5"/>',
    review: '<path d="M5 19V9M10 19V5M15 19v-7M20 19v-11"/>', gear: '<circle cx="12" cy="12" r="3"/><path d="M12 3.5v3M12 17.5v3M3.5 12h3M17.5 12h3M6 6l2 2M16 16l2 2M18 6l-2 2M8 16l-2 2"/>',
    users: '<circle cx="9" cy="9" r="3.2"/><path d="M3.5 19a5.5 5.5 0 0 1 11 0"/><path d="M16 6.2a3 3 0 0 1 0 5.6M17.5 19a5 5 0 0 0-2-4"/>', box: '<path d="m12 4 7.5 4v8L12 20l-7.5-4V8z"/><path d="M4.5 8 12 12l7.5-4M12 12v8"/>',
    queue: '<path d="M5 6h14M5 12h14M5 18h9"/>', chip: '<rect x="7" y="7" width="10" height="10" rx="2"/><path d="M10 3.5V7M14 3.5V7M10 17v3.5M14 17v3.5M3.5 10H7M3.5 14H7M17 10h3.5M17 14h3.5"/>',
    scroll: '<path d="M7 4h11v13a3 3 0 0 1-3 3H6a2 2 0 0 1 0-4h9"/><path d="M10 9h5M10 12.5h5"/>', bell: '<path d="M6.5 16.5V11a5.5 5.5 0 0 1 11 0v5.5l1.5 2h-14z"/><path d="M10.5 20.5h3"/>',
    theme: '<path d="M19 13.5A7.5 7.5 0 1 1 10.5 5a6 6 0 0 0 8.5 8.5z"/>', plus: '<path d="M12 6v12M6 12h12"/>', image: '<rect x="4.5" y="5.5" width="15" height="13" rx="2"/><path d="m5 16 4.5-4.5 3.5 3.5 2-2 4 4"/><circle cx="15.5" cy="9.5" r="1.3"/>',
    import: '<path d="M12 4v10M8 10.5l4 4 4-4"/><path d="M5 18.5h14"/>', x: '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>', back: '<path d="M14 6l-6 6 6 6"/>', out: '<path d="M10 5H6v14h4M14 8l4 4-4 4M18 12H10"/>',
  };
  const icon = (n) => `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${ICON[n] || ''}</svg>`;
  const GLYPH = { project: ['源', 'R'], article: ['页', 'A'], bookmark: ['址', 'L'], video: ['视', 'V'], document: ['笔', 'N'], memo: ['备', 'M'], snippet: ['片', 'S'], image: ['图', 'I'], secret: ['密', 'K'] };
  const kindOf = (it) => (it.type === 'website' ? (it.subtype || 'bookmark') : it.type === 'note' ? (it.subtype || 'memo') : it.type);
  const KIND_NAME = { project: ['开源', 'Repo'], article: ['网页', 'Article'], bookmark: ['网址', 'Link'], video: ['视频', 'Video'], document: ['笔记', 'Note'], memo: ['备忘', 'Memo'], snippet: ['片段', 'Snippet'], image: ['图片', 'Image'], secret: ['密文', 'Secret'] };
  const kindName = (k) => T(...KIND_NAME[k]);
  const MARK_CLASS = { bookmark: 'website', memo: 'note' };
  const mark = (kind, sm) => `<span class="mark mark--${MARK_CLASS[kind] || kind}${sm ? ' mark--sm' : ''}" title="${esc(kindName(kind))}">${T(...GLYPH[kind])}</span>`;
  const pill = (text, kind, spin) => `<span class="pill${kind ? ' pill--' + kind : ''}">${spin ? '<i class="spin"></i>' : ''}${esc(text)}</span>`;
  const tags = (list, removableId) => (list || []).map((t) => `<span class="tag${t.ai ? ' tag--ai' : ''}" title="${t.ai ? T('AI 加的', 'Added by AI') : T('你加的', 'Yours')}">${esc(t.t)}${removableId ? `<button class="tag__x" data-act="tag.remove" data-id="${removableId}" data-tag="${esc(t.t)}" aria-label="${T('移除标签', 'Remove tag')}">×</button>` : ''}</span>`).join('');

  // ---- 时间
  const p2 = (n) => String(n).padStart(2, '0');
  const sameDay = (a, b) => new Date(a).toDateString() === new Date(b).toDateString();
  const hm = (ts) => { const d = new Date(ts); return `${p2(d.getHours())}:${p2(d.getMinutes())}`; };
  const WD = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'], WDE = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  const dayLabel = (ts) => {
    const d = new Date(ts), now = Date.now(), DAY = 864e5;
    if (sameDay(ts, now)) return T('今天', 'Today');
    if (sameDay(ts, now + DAY)) return T('明天', 'Tomorrow');
    if (sameDay(ts, now - DAY)) return T('昨天', 'Yesterday');
    return T(`${d.getMonth() + 1} 月 ${d.getDate()} 日 ${WD[d.getDay()]}`, `${WDE[d.getDay()]} ${d.getMonth() + 1}/${d.getDate()}`);
  };
  const ago = (ts) => {
    const s = (Date.now() - ts) / 1000;
    if (s < 60) return T('刚刚', 'just now');
    if (s < 3600) return T(`${Math.floor(s / 60)} 分钟前`, `${Math.floor(s / 60)} min ago`);
    if (s < 86400 && sameDay(ts, Date.now())) return T(`${Math.floor(s / 3600)} 小时前`, `${Math.floor(s / 3600)} h ago`);
    return dayLabel(ts);
  };
  const full = (ts) => `${dayLabel(ts)} ${hm(ts)}`;
  /** 当前时刻的 ISO 字符串，带本地时区偏移（提醒解析要用）。 */
  const isoLocal = (ts) => { const d = new Date(ts), o = -d.getTimezoneOffset(), a = Math.abs(o); return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}T${p2(d.getHours())}:${p2(d.getMinutes())}:${p2(d.getSeconds())}${o >= 0 ? '+' : '-'}${p2(Math.floor(a / 60))}:${p2(a % 60)}`; };
  const toInput = (ts) => isoLocal(ts).slice(0, 16);
  const num = (n) => (n == null ? T('未知', 'Unknown') : Number(n).toLocaleString('en-US'));
  const bytes = (n) => (n >= 1073741824 ? (n / 1073741824).toFixed(1) + ' GB' : n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.ceil(n / 1024) + ' KB');

  // ---- 本地存储的数据
  function store(key, seed) {
    let state;
    const raw = ls.get(key);
    try { state = raw ? JSON.parse(raw) : null; } catch (e) { state = null; }
    if (!state || qs.get('fresh') === '1') { state = seed(); ls.set(key, JSON.stringify(state)); }
    const api = { get state() { return state; }, save() { ls.set(key, JSON.stringify(state)); }, reset() { state = seed(); api.save(); },
      /** 重新读一遍本机存储：另一个标签页（比如扩展原型）改过数据时用。 */
      load() { try { const s = JSON.parse(ls.get(key) || 'null'); if (s) state = s; } catch (e) { /* 保留内存里的 */ } return state; } };
    return api;
  }

  // ---- 提示条与对话框
  function toast(message, opts) {
    let host = $('.toasts');
    if (!host) { host = doc.createElement('div'); host.className = 'toasts'; host.setAttribute('aria-live', 'polite'); doc.body.appendChild(host); }
    const el = doc.createElement('div');
    el.className = 'toast' + (opts && opts.kind ? ' toast--' + opts.kind : '');
    el.innerHTML = `<span>${esc(message)}</span>${opts && opts.undo ? `<button class="btn btn--sm">${T('撤销', 'Undo')}</button>` : ''}`;
    if (opts && opts.undo) el.querySelector('button').onclick = () => { opts.undo(); el.remove(); };
    host.appendChild(el);
    setTimeout(() => el.remove(), (opts && opts.ms) || 4200);
  }
  let openDialog = null;
  function closeDialog(value) { if (openDialog) { const d = openDialog; openDialog = null; d.el.remove(); d.resolve(value); if (d.last && d.last.focus) d.last.focus(); } }
  /** dialog({title, body, actions:[{label, value, kind}], wide}) → Promise<value>；body 是 HTML 字符串。表单值在 resolve 前由 collect 读出。 */
  function dialog(o) {
    closeDialog(null);
    return new Promise((resolve) => {
      const el = doc.createElement('div');
      el.className = 'scrim-dialog';
      el.innerHTML = `<div class="dialog${o.wide ? ' dialog--wide' : ''}" role="dialog" aria-modal="true" aria-label="${esc(o.title)}"><div class="dialog__head"><h2>${esc(o.title)}</h2><button class="btn btn--ghost btn--sm" data-dialog="" aria-label="${T('关闭', 'Close')}">${icon('x')}</button></div>` +
        `<form class="dialog__body">${o.body || ''}</form><div class="dialog__foot">${(o.actions || [{ label: T('好', 'OK'), value: true, kind: 'primary' }]).map((a) => `<button class="btn${a.kind ? ' btn--' + a.kind : ''}" data-dialog="${esc(a.value === undefined ? '' : String(a.value))}">${esc(a.label)}</button>`).join('')}</div></div>`;
      doc.body.appendChild(el);
      openDialog = { el, resolve, last: doc.activeElement };
      const form = $('form', el);
      const finish = (v) => {
        if (v === '' || v === 'false' || v == null) return closeDialog(null);
        const data = {};
        $$('[name]', form).forEach((f) => { data[f.name] = f.type === 'checkbox' ? f.checked : f.value; });
        const shown = (err) => { let e = $('.dialog__err', el); if (!e) { e = doc.createElement('div'); e.className = 'dialog__err'; form.appendChild(e); } e.textContent = err; };
        const close = () => closeDialog(o.body && $$('[name]', form).length ? Object.assign(data, { _action: v }) : v);
        // validate 可以返回 Promise（要等锁或等回应的校验）：有话就留在框里提示，没有就关；等的时候框被关掉了就什么也不做。
        if (o.validate) { const err = o.validate(data, v); if (err && typeof err.then === 'function') { err.then((m) => { if (!openDialog || openDialog.el !== el) return; if (m) shown(m); else close(); }); return; } if (err) { shown(err); return; } }
        close();
      };
      el.addEventListener('click', (e) => { const b = e.target.closest('[data-dialog]'); if (b) { e.preventDefault(); finish(b.dataset.dialog); } else if (e.target === el) closeDialog(null); });
      form.addEventListener('submit', (e) => { e.preventDefault(); const primary = $('.dialog__foot .btn--primary, .dialog__foot .btn--danger', el); finish(primary ? primary.dataset.dialog : 'true'); });
      el.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeDialog(null); });
      const first = $('input, textarea, select', form) || $('.dialog__foot .btn--primary', el) || $('.dialog__foot .btn', el);
      if (first) first.focus();
      if (o.onMount) o.onMount(el);
    });
  }
  const confirmBox = (title, detail, okLabel, danger) => dialog({ title, body: detail ? `<p class="muted">${esc(detail)}</p>` : '', actions: [{ label: T('取消', 'Cancel'), value: '' }, { label: okLabel, value: 'ok', kind: danger ? 'danger' : 'primary' }] }).then((v) => !!v);
  const field = (label, name, value, o) => `<label class="field"><span class="label">${esc(label)}</span>${o && o.type === 'textarea' ? `<textarea class="input" name="${name}" rows="${o.rows || 4}" placeholder="${esc((o && o.placeholder) || '')}">${esc(value || '')}</textarea>` : o && o.options ? `<select class="select" name="${name}">${o.options.map(([v, l]) => `<option value="${esc(v)}"${String(v) === String(value) ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select>` : `<input class="input${o && o.mono ? ' input--mono' : ''}" name="${name}" type="${(o && o.type) || 'text'}" value="${esc(value == null ? '' : value)}" placeholder="${esc((o && o.placeholder) || '')}"${o && o.required ? ' required' : ''}>`}${o && o.help ? `<span class="help">${esc(o.help)}</span>` : ''}</label>`;
  const copy = (text) => {
    const done = () => toast(T('已复制', 'Copied'));
    const legacy = () => { const ta = doc.createElement('textarea'); ta.value = text; ta.style.cssText = 'position:fixed;opacity:0'; doc.body.appendChild(ta); ta.select(); let ok = false; try { ok = doc.execCommand('copy'); } catch (e) { ok = false; } ta.remove(); if (ok) done(); else toast(T('这个环境不允许写剪贴板，请手动选中复制', 'The clipboard is blocked here; select the text and copy it yourself'), { kind: 'warn' }); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, legacy); else legacy();
  };
  /** 下载一个文本文件。嵌在别的页面里预览时（比如聊天里的预览窗）浏览器不让页面自己发起下载，这时改成把内容显示出来供复制。返回是否真的发起了下载。 */
  const download = (name, text, type) => {
    let embedded = false;
    try { embedded = root.self !== root.top; } catch (e) { embedded = true; }
    if (embedded) {
      dialog({ title: name, wide: true, body: `<p class="muted">${T('这个预览环境不允许下载文件。内容在下面，可以复制；解压开发包后直接打开页面就能正常下载。', 'This preview cannot download files. The content is below to copy; opened from the unzipped pack, the download works.')}</p><textarea class="input input--mono" rows="12" readonly>${esc(text.length > 20000 ? text.slice(0, 20000) + '\n…' : text)}</textarea>`, actions: [{ label: T('复制', 'Copy'), value: 'copy' }, { label: T('关闭', 'Close'), value: 'ok', kind: 'primary' }] }).then((v) => { if (v === 'copy') copy(text); });
      return false;
    }
    const a = doc.createElement('a'); a.href = URL.createObjectURL(new Blob([text], { type: type || 'text/plain;charset=utf-8' })); a.download = name; doc.body.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
    return true;
  };

  // ---- 事件委托：<button data-act="名字">；on('名字', (el, ev) => …)
  const handlers = {};
  const on = (name, fn) => { handlers[name] = fn; };
  doc.addEventListener('click', (e) => {
    const el = e.target.closest('[data-act]');
    if (!el || el.disabled) return;
    const fn = handlers[el.dataset.act];
    if (fn) { if (el.tagName === 'A' || el.tagName === 'BUTTON') e.preventDefault(); fn(el, e); }
  });
  doc.addEventListener('keydown', (e) => { if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('[data-act][role], .switch[data-act]')) { e.preventDefault(); e.target.click(); } });
  on('theme', () => setTheme(isDark() ? 'light' : 'dark'));

  // ---- 路由：#/路径?参数
  function route() {
    const h = location.hash.replace(/^#/, '') || '/';
    const [path, query] = h.split('?');
    return { path, parts: path.split('/').filter(Boolean), q: new URLSearchParams(query || '') };
  }
  const go = (hash) => { if (location.hash === '#' + hash) root.dispatchEvent(new Event('hashchange')); else location.hash = hash; };

  // ---- 命令栏组件。识别规则来自 command-core.js。
  const MODES = { save: ['存入', 'Save', '存入', 'Save'], search: ['搜索', 'Search', '搜索', 'Search'], ask: ['提问', 'Ask', '提问', 'Ask'], memo: ['备忘', 'Memo', '记下', 'Jot down'], secret: ['加密', 'Encrypt', '加密存入', 'Encrypt and save'], remind: ['提醒', 'Remind', '设提醒', 'Set reminder'], import: ['导入', 'Import', '导入', 'Import'], browse: ['浏览', 'Browse', '打开', 'Open'] };
  const modeName = (m) => T(MODES[m][0], MODES[m][1]);
  let core = null;
  const getCore = () => core || (core = root.ZC.create(root.ZC_REGISTRY, root.ZC_LIMITS));
  const cmdName = (c) => T(c.name_zh, c.name_en);

  function cmdbarHTML(o) {
    o = o || {};
    return `<div class="cmd${o.hero ? ' cmd--hero' : ''}" data-mode="${o.idle || 'search'}"><span class="cmd__mode" aria-live="polite"></span><div class="cmd__field">` +
      `<textarea class="cmd__input" rows="1" aria-label="${T('命令栏', 'Command bar')}" placeholder="${esc(o.placeholder || (root.matchMedia && root.matchMedia('(max-width: 760px)').matches ? T('写点什么，或输入 /', 'Write something, or type /') : T('粘贴链接、写点什么，或输入 / 看命令', 'Paste a link, write something, or type / for commands')))}" spellcheck="false"></textarea>` +
      `<div class="cmd__files"></div><div class="cmd__hint" hidden></div></div><button class="cmd__go" type="button"><span></span> <kbd class="kbd">Enter</kbd></button>` +
      `<div class="menu" hidden role="listbox"><ul class="menu__list"></ul><div class="menu__foot"><span><kbd class="kbd">↑</kbd> <kbd class="kbd">↓</kbd> ${T('移动', 'move')}</span><span><kbd class="kbd">Enter</kbd> <kbd class="kbd">Tab</kbd> ${T('选中', 'select')}</span><span><kbd class="kbd">Esc</kbd> ${T('关闭', 'close')}</span></div></div></div>`;
  }
  /** 挂载命令栏。o: {idle, weak, onSubmit(payload), onLive(text), value, pinMenu} */
  function mountCmd(bar, o) {
    const c = getCore(), byId = Object.fromEntries(c.commands.map((x) => [x.id, x]));
    const input = $('.cmd__input', bar), chip = $('.cmd__mode', bar), goLabel = $('.cmd__go span', bar), hint = $('.cmd__hint', bar), menu = $('.menu', bar), list = $('.menu__list', bar), filesBox = $('.cmd__files', bar);
    let matches = [], active = 0, forced = null, touched = !!o.pinMenu, files = [], liveTimer = null;
    const token = () => { const m = /^\/(\S*)$/.exec(input.value); return m ? m[1] : null; };
    const detect = () => c.detectMode(input.value, { hasFiles: files.length > 0, autoEncryptWeak: (o.weak && o.weak()) || 'encrypt', shortTextEnter: (o.shortEnter && o.shortEnter()) || 'search' });
    function renderMenu() {
      const t = token();
      if (t === null || !touched) { menu.hidden = true; return; }
      matches = c.matchCommands(t);
      active = Math.min(active, Math.max(0, matches.length - 1));
      const needle = t.normalize('NFKC').toLowerCase();
      const DIR = { save: T('存', 'save'), find: T('取', 'find'), both: T('存、取', 'save / find') };
      list.innerHTML = matches.length ? matches.map((id, i) => {
        const x = byId[id];
        const keys = (lang === 'en' ? [x.name_zh] : []).concat(x.aliases);
        const alias = keys.map((a) => (needle && a.startsWith(needle) ? `<mark>${esc(a.slice(0, needle.length))}</mark>${esc(a.slice(needle.length))}` : esc(a))).join('  ');
        return `<li class="menu__item" role="option" data-id="${id}" aria-selected="${i === active}"><span class="menu__name">${esc(cmdName(x))}</span><span class="menu__alias">${alias}</span><span class="menu__desc">${esc(T(x.description_zh, x.description_en))}</span><span class="dir">${DIR[x.direction]}</span></li>`;
      }).join('') : `<li class="menu__item menu__item--none">${T('没有匹配的命令，回车将按普通文字处理。', 'No matching command. Press Enter to treat this as plain text.')}</li>`;
      menu.hidden = false;
    }
    function pick(id) { input.value = '/' + cmdName(byId[id]) + ' '; menu.hidden = true; update(); input.focus(); }
    function update() {
      const found = detect();
      let mode = found.mode;
      if (forced && !found.command && (mode === 'save' || mode === 'search' || mode === 'memo')) mode = forced; else forced = null;
      const empty = input.value.trim() === '' && !files.length;
      if (empty) mode = o.idle || 'search';
      bar.dataset.mode = mode;
      chip.textContent = modeName(mode);
      goLabel.textContent = T(MODES[mode][2], MODES[mode][3]);
      const secretAuto = mode === 'secret' && !found.command;
      hint.hidden = empty || (!secretAuto && !found.prompt_encrypt);
      hint.textContent = found.prompt_encrypt ? T('看起来包含 IP 或邮箱。想加密就在前面加 /加密', 'Contains an IP or email address. Prefix it with /encrypt to encrypt it.') : T('看起来是敏感内容：将在本机加密后存入保险箱，边输边搜已暂停。', 'Looks sensitive: it will be encrypted on this device before saving. Search-as-you-type is paused.');
      input.style.height = 'auto';
      input.style.height = Math.min(input.scrollHeight, 180) + 'px';
      filesBox.innerHTML = files.map((f, i) => `<span class="tag">${esc(f.name)} <button class="tag__x" type="button" data-file="${i}" aria-label="${T('移除', 'Remove')}">×</button></span>`).join('');
      renderMenu();
      clearTimeout(liveTimer);
      if (o.onLive && mode === 'search' && !found.command && !empty && c.liveSearchAllowed(input.value, null)) liveTimer = setTimeout(() => o.onLive(input.value.trim()), root.ZC_LIMITS.live_search_debounce_ms);
      else if (o.onLive) o.onLive(null);
      return { found, mode };
    }
    function submit() {
      const { found, mode } = update();
      const text = input.value.trim();
      if (!text && !files.length) return;
      const parsed = c.parseCommand(text);
      const payload = { text, mode, command: found.command, rest: found.command ? parsed.rest : text, files, secret: c.detectSecret(found.command ? parsed.rest : text) };
      input.value = ''; files = []; forced = null; touched = false;
      update();
      o.onSubmit(payload);
    }
    filesBox.addEventListener('click', (e) => { const b = e.target.closest('[data-file]'); if (b) { files.splice(+b.dataset.file, 1); update(); } });
    input.addEventListener('input', () => { active = 0; touched = true; update(); });
    input.addEventListener('keydown', (e) => {
      if (e.isComposing || e.keyCode === 229) return;                       // 输入法组词期间什么都不做
      const open = !menu.hidden && token() !== null;
      if (open && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) { e.preventDefault(); active = (active + (e.key === 'ArrowDown' ? 1 : matches.length - 1)) % Math.max(1, matches.length); renderMenu(); }
      else if (open && (e.key === 'Enter' || e.key === 'Tab' || e.key === ' ')) {
        if (matches.length) {
          e.preventDefault();
          // 命令词恰好是某个命令的全名或别名时，回车直接执行（不带内容的形式）；否则只是选中。
          const t = token().normalize('NFKC').toLowerCase(), x = byId[matches[active]];
          const exact = e.key === 'Enter' && [x.name_zh, x.name_en].concat(x.aliases).some((k) => String(k).normalize('NFKC').toLowerCase() === t);
          pick(matches[active]);
          if (exact) submit();
        }
      }
      else if (e.key === 'Escape') { if (open) menu.hidden = true; else if (input.value) { input.value = ''; update(); } else if (o.onEscape) o.onEscape(); }
      else if (e.key === 'Tab' && !open && !e.shiftKey && input.value.trim()) { const m = bar.dataset.mode; if (m === 'save' || m === 'search' || m === 'memo') { e.preventDefault(); const auto = detect().mode; forced = m === 'search' ? (auto === 'memo' ? 'memo' : 'save') : 'search'; update(); } }
      else if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit(); }
    });
    list.addEventListener('mousedown', (e) => { const li = e.target.closest('[data-id]'); if (li) { e.preventDefault(); pick(li.dataset.id); } });
    $('.cmd__go', bar).addEventListener('click', submit);
    const addFiles = (fl) => { for (const f of fl) if (files.length < root.ZC_LIMITS.files_per_batch) files.push(f); update(); };
    input.addEventListener('paste', (e) => { const fl = e.clipboardData && e.clipboardData.files; if (fl && fl.length) { e.preventDefault(); addFiles(fl); } });
    bar.addEventListener('dragover', (e) => { e.preventDefault(); bar.classList.add('is-drop'); });
    bar.addEventListener('dragleave', () => bar.classList.remove('is-drop'));
    bar.addEventListener('drop', (e) => { e.preventDefault(); bar.classList.remove('is-drop'); if (e.dataTransfer.files.length) addFiles(e.dataTransfer.files); });
    doc.addEventListener('mousedown', (e) => { if (!bar.contains(e.target)) menu.hidden = true; });
    if (o.value != null) input.value = o.value;
    update();
    return { input, set(v, show) { input.value = v; touched = !!show; active = 0; update(); input.focus(); }, focus() { input.focus(); } };
  }
  // “/” 与 Ctrl/⌘+K 聚焦命令栏
  doc.addEventListener('keydown', (e) => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(doc.activeElement.tagName) || doc.activeElement.isContentEditable;
    if ((e.key === '/' && !typing && !openDialog) || (e.key.toLowerCase() === 'k' && (e.metaKey || e.ctrlKey))) {
      const input = $('.cmd .cmd__input');
      if (input) { e.preventDefault(); input.focus(); if (e.key === '/') { input.value = '/'; input.dispatchEvent(new Event('input')); } }
    }
  });

  root.ZCUI = { $, $$, esc, uid, T, get lang() { return lang; }, setLang, setTheme, isDark, icon, mark, pill, tags, kindOf, kindName, KIND_NAME, hm, dayLabel, ago, full, isoLocal, toInput, sameDay, num, bytes, store, toast, dialog, confirmBox, closeDialog, field, copy, download, on, acts: () => Object.keys(handlers), route, go, cmdbarHTML, mountCmd, getCore, modeName, qs, ls };
})(window);
