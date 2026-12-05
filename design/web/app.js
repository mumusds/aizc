/* 知藏网页端原型（一）：外壳、存入与命令分发、首页、搜索、问答、资料库、详情、开源、网址、备忘、待看、提醒、发现、回顾。
   数据在浏览器本地；每个 act.* 对应正式实现里的一个接口操作，名字写在注释里。 */
(function () {
  'use strict';
  const U = window.ZCUI, { $, $$, esc, T, icon, mark, pill, tags, kindOf, kindName, on, go, toast, dialog, confirmBox, field } = U;
  // 旧版原型存下的数据（ADR-042 之前）缺实例的本机模型清单、设置的版本与几项偏好：按演示数据补齐，已有的条目、路由与别的数据原样保留；
  // 旧数据的本机条目只记了用途与模型名，补上清单里同用途、同模型名那一条的地址与适配器。
  const upgrade = (s) => { if (!s || (s.aiRev && s.hostModels && s.hostModels.every((h) => h.url))) return s; const seed = window.ZC_SEED.web();
    if (!s.hostModels || !s.hostModels.every((h) => h.url)) s.hostModels = seed.hostModels; s.aiRev = s.aiRev || 1; s.prefs = Object.assign({ aiOn: seed.prefs.aiOn, spentUnknown: false, spentUnbounded: false }, s.prefs);
    (s.providers || []).forEach((p) => { const h = p.location === 'host' && !p.url && s.hostModels.find((m) => m.role === p.role && m.model === p.model); if (h) Object.assign(p, { url: h.url, type: h.type }); }); return s; };
  const db = U.store('zc-web-v21', window.ZC_SEED.web);
  upgrade(db.state);
  const S = () => db.state, save = () => db.save();
  window.addEventListener('storage', (e) => { if (e.key !== 'zc-web-v21') return; upgrade(db.load()); const el = document.activeElement; if (!document.querySelector('.scrim-dialog') && !(el && /^(TEXTAREA|INPUT|SELECT)$/.test(el.tagName))) window.WEB.render(); });
  const W = window.WEB = { db, S, save, views: {}, receipts: [], sel: new Set(), vaultKey: null, vaultUntil: 0, popOpen: false };
  W.reload = () => upgrade(db.load());  // 重读本机存储（另一个标签页可能刚写过），补齐旧数据
  const items = (f) => S().items.filter(f || (() => true));
  const byId = (id) => S().items.find((x) => x.id === id);
  const live = (it) => it.state === 'saved';
  const NAV = [['home', '首页', 'Home', '/home'], ['library', '资料库', 'Library', '/library'], ['repo', '开源', 'Repos', '/projects'], ['link', '网址', 'Links', '/links'], ['memo', '备忘', 'Memos', '/memos'],
    ['later', '待看', 'Later', '/later'], ['clock', '提醒', 'Reminders', '/reminders'], ['lock', '保险箱', 'Vault', '/vault'], ['spark', '发现', 'Discover', '/discover'], ['review', '回顾', 'Review', '/review']];
  const POLICY = { remote_allowed: ['允许云端', 'Cloud allowed'], local_only: ['仅内网模型', 'Private model only'], disabled: ['不用模型', 'No models'] };
  const policyOf = (it) => (it.policy && it.policy !== 'inherit' ? it.policy : S().prefs.policy[it.type] || 'remote_allowed');
  const STAGES = [['抓取', 'Fetch'], ['归档', 'Archive'], ['清洗', 'Clean'], ['嵌入', 'Embed'], ['整理', 'Organize']];
  W.POLICY = POLICY; W.policyOf = policyOf; W.byId = byId;

  // ---------------------------------------------------------------- 外壳
  const laterCount = () => items((x) => live(x) && x.later && !x.later.done).length;
  const dueCount = () => S().reminders.filter((r) => r.state === 'sent').length;
  function shell(view, o) {
    const r = U.route(), cur = '/' + (r.parts[0] || 'home');
    const badge = { '/later': laterCount(), '/reminders': dueCount() };
    const PRIMARY = ['/home', '/library', '/later', '/reminders'];   // 手机上底栏只放这四个，其余收进“更多”
    const isCur = (path) => path === cur || (path === '/library' && ['/search', '/ask', '/item', '/import'].includes(cur));
    const link = ([ic, zh, en, path], cls) => `<a href="#${path}"${cls ? ` class="${cls}"` : ''}${isCur(path) ? ' aria-current="page"' : ''}>${icon(ic)}<span>${T(zh, en)}</span>${badge[path] ? `<i class="badge">${badge[path]}</i>` : ''}</a>`;
    const EXTRA = NAV.filter((x) => !PRIMARY.includes(x[3])).concat([['gear', '设置', 'Settings', '/settings']]);
    const nav = NAV.map((x) => link(x, PRIMARY.includes(x[3]) ? '' : 'nav__extra')).join('') + `<a href="#" class="nav__more" data-act="nav.more" aria-expanded="${!!W.navOpen}"${EXTRA.some((x) => isCur(x[3])) ? ' aria-current="page"' : ''}>${icon('queue')}<span>${T('更多', 'More')}</span></a>`;
    const sheet = W.navOpen ? `<div class="sheet" role="menu">${EXTRA.map((x) => link(x[3] === '/settings' ? ['gear', '设置', 'Settings', '/settings/prefs'] : x)).join('')}</div>` : '';
    const unread = S().notifications.filter((n) => !n.read).length;
    const tools = `<div class="topbar__tools">${(o && o.tools) || ''}<span class="anchor"><button class="btn btn--ghost" data-act="pop.toggle" aria-label="${T('通知', 'Notifications')}">${icon('bell')}${unread ? `<i class="count">${unread}</i>` : ''}</button><div id="pop"></div></span><button class="avatar" data-act="nav" data-to="/settings/prefs" title="${esc(S().session.user)}">${esc(S().session.user[0].toUpperCase())}</button></div>`;
    const c = S().connectors.find((x) => x.state === 'active');
    const proc = items((x) => x.proc !== 'ready' && x.proc !== 'needs_action').length;
    const unlocked = W.vaultKey && Date.now() < W.vaultUntil;
    return `<div class="app"><aside class="rail"><a class="brand" href="#/home" aria-label="${T('知藏首页', 'Zhicang home')}">藏</a><nav class="nav" aria-label="${T('主导航', 'Main')}">${nav}</nav><div class="rail__spacer"></div>` +
      `<nav class="nav nav--foot"><a href="#/settings/prefs"${cur === '/settings' ? ' aria-current="page"' : ''}>${icon('gear')}<span>${T('设置', 'Settings')}</span></a></nav></aside>${sheet}` +
      `<div class="main">${o && o.hero ? `<header class="topbar" style="border:0;background:none;justify-content:flex-end">${tools}</header>` : `<header class="topbar">${U.cmdbarHTML({ idle: (o && o.idle) || 'search' })}${tools}</header>`}<div id="view">${view}</div></div></div>` +
      `<footer class="statusbar"><span><button data-act="about"><i class="dot dot--ok"></i>${T('原型：数据只存在这台浏览器', 'Prototype: data stays in this browser')}</button></span><span class="hide-sm">${T('整理中', 'Processing')} <b class="num">${proc}</b></span>` +
      `<span class="hide-sm"><i class="dot dot--ok"></i>${T('本机嵌入', 'Embeddings')}</span><span class="hide-sm"><i class="dot dot--${c && c.online ? 'ok' : 'warn'}"></i>${T('内网模型', 'Private model')} ${c ? (c.online ? T('在线', 'online') : T('离线', 'offline')) : T('未接入', 'none')}</span>` +
      `<span class="hide-sm"><i class="dot dot--${S().prefs.remoteOn ? 'info' : ''}"></i>${T('云端模型', 'Cloud model')} ${S().prefs.remoteOn ? T('已启用', 'on') : T('已关闭', 'off')}</span><span class="statusbar__grow"></span>` +
      `<span class="hide-sm"><button data-act="nav" data-to="/vault">${T('保险箱', 'Vault')} ${unlocked ? T('已解锁', 'unlocked') : T('已上锁', 'locked')}</button></span><span><button data-act="lang">${U.lang === 'en' ? '中文' : 'English'}</button></span><span><button data-act="theme" aria-label="${T('切换明暗主题', 'Switch theme')}">${icon('theme')}</button></span></footer>`;
  }
  let cmd = null;
  function render() {
    const r = U.route();
    if (!S().session && r.parts[0] !== 'login') return go('/login');
    const name = r.parts[0] || 'home';
    const view = W.views[name] || W.views.notfound;
    const out = view(r);
    document.title = `${out.title} · ${T('知藏 — AI 智能知识收藏系统', 'Zhicang — AI Knowledge Collection System')}`;
    document.body.innerHTML = out.bare ? out.html : shell(out.html, out);
    const bar = $('.cmd');
    if (bar && !out.bare) cmd = U.mountCmd(bar, { idle: out.idle || 'search', value: out.cmdValue, pinMenu: out.pinMenu, weak: () => S().prefs.weak, shortEnter: () => S().prefs.shortEnter, onSubmit: submit, onLive: out.hero ? liveResults : null });
    if (out.pinMenu) cmd.set(out.cmdValue, true);
    if (W.popOpen) W.renderPop();
    if (out.after) out.after();
    if (out.hero && !r.q.get('demo')) cmd.focus();
  }
  W.render = render;
  window.addEventListener('hashchange', () => { W.sel.clear(); W.popOpen = false; render(); window.scrollTo(0, 0); });
  on('nav', (el) => go(el.dataset.to));
  on('lang', () => { U.setLang(U.lang === 'en' ? 'zh' : 'en'); render(); });
  on('nav.more', () => { W.navOpen = !W.navOpen; render(); });
  // 三个原型之间的入口。ZC_BASE 是 design/ 目录相对当前页面的位置，默认上一级。
  const BASE = window.ZC_BASE == null ? '../' : window.ZC_BASE, GALLERY = window.ZC_GALLERY || BASE + 'index.html';
  on('about', () => dialog({ title: T('关于这个原型', 'About this prototype'), wide: true,
    body: `<p>${T('这是“知藏 — AI 智能知识收藏系统”的界面原型：每个按钮都能用，你存的东西留在这台浏览器里，刷新还在。', 'This is the interface prototype of Zhicang — AI Knowledge Collection System. Every control works, and what you save stays in this browser across reloads.')}</p>` +
      `<p class="muted" style="margin-top:8px">${T('它没有后端，所以不会真的抓取网页、做语义检索、调用模型、发送通知；这些地方界面上都写明了。保险箱是真的在本机加密。', 'It has no backend, so nothing is really fetched, semantically searched, sent to a model or delivered as a notification; the interface says so wherever that matters. The vault really encrypts on this device.')}</p>` +
      `<div class="inline" style="margin-top:16px"><a class="btn" href="${BASE}extension/index.html">${T('浏览器扩展原型', 'Browser extension')}</a><a class="btn" href="${BASE}admin/index.html">${T('管理后台原型', 'Admin console')}</a><a class="btn" href="${GALLERY}">${T('全部界面一览', 'All screens')}</a></div>`,
    actions: [{ label: T('恢复演示数据', 'Restore demo data'), value: 'reset' }, { label: T('知道了', 'Got it'), value: 'ok', kind: 'primary' }] }).then((v) => { if (v === 'reset') go('/settings/data'); }));
  window.addEventListener('hashchange', () => { W.navOpen = false; });
  document.addEventListener('click', (e) => { if (W.navOpen && !e.target.closest('.sheet, .nav__more')) { W.navOpen = false; render(); } });
  const page = (title, desc, tools, body, cls) => `<div class="page${cls ? ' ' + cls : ''}"><div class="page__head"><div><h1 class="page__title">${title}</h1>${desc ? `<p class="page__desc">${desc}</p>` : ''}</div>${tools ? `<div class="inline">${tools}</div>` : ''}</div>${body}</div>`;
  const empty = (title, text) => `<div class="empty"><b>${title}</b>${text || ''}</div>`;
  const chips = (list, cur, act) => list.map(([v, label, n]) => `<button class="chip${String(v) === String(cur) ? ' is-on' : ''}" data-act="${act}" data-v="${esc(v)}">${esc(label)}${n != null ? ` <span class="num">${n}</span>` : ''}</button>`).join('');
  const segs = (list, cur, act) => `<div class="seg">${list.map(([v, label]) => `<button aria-pressed="${String(v) === String(cur)}" data-act="${act}" data-v="${esc(v)}">${esc(label)}</button>`).join('')}</div>`;
  const setQ = (k, v) => { const r = U.route(); if (v === '' || v == null) r.q.delete(k); else r.q.set(k, v); const s = r.q.toString(); go(r.path + (s ? '?' + s : '')); };
  on('q', (el) => setQ(el.dataset.k, el.dataset.v));
  Object.assign(W, { page, empty, chips, segs, setQ });

  // ---------------------------------------------------------------- 行
  function row(it, o) {
    o = o || {};
    const k = kindOf(it), pol = policyOf(it);
    const title = it.type === 'project' ? `<span class="mono">${esc(it.title)}</span>` : esc(it.title);
    const stage = it.proc === 'processing' ? pill(T(...STAGES[it.stage || 0]), 'info', true) : it.proc === 'queued' ? pill(T('排队中', 'Queued')) : it.proc === 'needs_action' ? pill(T('需要处理', 'Needs attention'), 'danger') : '';
    const foot = [tags(it.tags), it.domain ? `<span class="src">${esc(it.domain)}</span>` : '', it.lang === 'en' && U.lang !== 'en' ? '<span class="pill">EN</span>' : '', pol !== 'remote_allowed' && it.type !== 'secret' ? pill(T(...POLICY[pol])) : '',
      it.later && !o.noLater ? pill(it.later.done ? T('已看', 'Read') : T('待看', 'To read'), it.later.done ? '' : 'warn') : '', o.extra || ''].filter(Boolean).join('');
    const meta = [stage, it.type === 'project' ? `<span class="num">★ ${U.num(it.stars)}</span>` : '', `<span>${U.ago(it.created)}</span>`].filter(Boolean).join('');
    const lead = o.select ? `<span class="check${W.sel.has(it.id) ? ' is-on' : ''}" role="checkbox" aria-checked="${W.sel.has(it.id)}" tabindex="0" data-act="sel" data-id="${it.id}"></span>` : '';
    return `<div class="row${W.sel.has(it.id) ? ' is-selected' : ''}">${lead}${mark(k)}<div data-act="open" data-id="${it.id}" role="link" tabindex="0"><div class="row__title">${o.hl ? o.hl(title) : title}</div>` +
      `${it.summary || it.note ? `<div class="row__sub">${o.hl ? o.hl(esc(it.summary || it.note)) : esc(it.summary || it.note)}</div>` : ''}${foot ? `<div class="row__foot">${foot}</div>` : ''}</div><div class="row__meta">${o.actions || meta}</div></div>`;
  }
  W.row = row;
  on('open', (el) => go('/item/' + el.dataset.id));

  // ---------------------------------------------------------------- 存入（createIngestion）
  const URL_RE = /https?:\/\/[^\s<>"']+/g, VIDEO = /(^|\.)(youtube\.com|youtu\.be|bilibili\.com|vimeo\.com|video\.example\.com)$/;
  const cleanUrl = (u) => u.replace(/[。，；、,;)）】》>]+$/, '').replace(/#.*$/, '').replace(/\/$/, '');
  function classify(url) {
    let h = '', p = '';
    try { const x = new URL(url); h = x.hostname.replace(/^www\./, ''); p = x.pathname; } catch (e) { /* 留空 */ }
    const m = h === 'github.com' && /^\/([\w.-]+)\/([\w.-]+)/.exec(p);
    if (m) return { type: 'project', title: `${m[1]}/${m[2].replace(/\.git$/, '')}`, url: `https://github.com/${m[1]}/${m[2].replace(/\.git$/, '')}`, domain: h };
    if (VIDEO.test(h)) return { type: 'website', subtype: 'video', title: url, url, domain: h };
    return { type: p === '' || p === '/' ? 'website' : 'article', subtype: p === '' || p === '/' ? 'bookmark' : undefined, title: url, url, domain: h };
  }
  function applyRules(it) {
    S().rules.filter((r) => r.enabled).forEach((r) => {
      const hit = r.cond === 'domain' ? it.domain === r.value : r.cond === 'type' ? it.type === r.value : (it.title + ' ' + (it.url || '')).includes(r.value);
      if (!hit) return;
      if (r.action === 'add_tag' && !it.tags.some((x) => x.t === r.arg)) it.tags.push({ t: r.arg, ai: true });
      if (r.action === 'mark_read_later' && !it.later) it.later = { at: Date.now(), done: null };
      if (r.action === 'set_ai_policy') it.policy = r.arg;
    });
  }
  function simulate(it) {
    it.proc = 'queued'; it.stage = 0;
    const step = () => {
      if (!byId(it.id)) return;
      if (it.proc === 'queued') it.proc = 'processing'; else it.stage += 1;
      if (it.stage >= STAGES.length) {
        it.proc = 'ready'; delete it.stage;
        if (/^https?:/.test(it.title)) { try { const x = new URL(it.url); it.title = decodeURIComponent(x.pathname.split('/').filter(Boolean).pop() || x.hostname).replace(/[-_]/g, ' '); } catch (e) { /* 保留链接 */ } }
        if (!it.summary) it.summary = T('演示环境没有后端，不会真的抓取。接入后这里是 AI 写的简介。', 'This demo has no backend and does not fetch the page. With one, an AI summary appears here.');
        applyRules(it);
      } else setTimeout(step, 700);
      save();
      if (['home', 'library', 'item', 'links', 'later'].includes(U.route().parts[0] || 'home') && !document.querySelector('.scrim-dialog') && document.activeElement.tagName !== 'TEXTAREA' && document.activeElement.tagName !== 'INPUT') render();
    };
    setTimeout(step, 500);
  }
  function addItem(o, simulateIt) {
    const it = Object.assign({ id: U.uid(), state: 'saved', proc: 'ready', tags: [], note: '', summary: '', lang: 'zh', policy: 'inherit', later: null, annotations: [], created: Date.now() }, o);
    S().items.unshift(it);
    if (simulateIt) simulate(it); else applyRules(it);
    return it;
  }
  W.addItem = addItem;
  const receipt = (kind, title, detail, state, o) => { W.receipts.unshift(Object.assign({ kind, title, detail, state, at: Date.now() }, o || {})); W.receipts.length = Math.min(W.receipts.length, 12); };
  /** 把一段文字存进来：链接各成一项，#标签原样保存，其余文字是备注。返回新建或合并的条目。 */
  function saveText(text, o) {
    o = o || {};
    const urls = Array.from(new Set((text.match(URL_RE) || []).map(cleanUrl)));
    const userTags = Array.from(new Set((text.match(/(?<![\w/])#([^\s#]+)/g) || []).map((x) => x.slice(1))));
    const note = text.replace(URL_RE, ' ').replace(/(?<![\w/])#[^\s#]+/g, ' ').replace(/\s+/g, ' ').trim();
    const out = [];
    if (!urls.length) {
      if (!text.trim()) return out;
      const first = text.trim().split('\n')[0].slice(0, 80);
      const it = addItem(o.asDocument ? { type: 'document', title: first, body: text.split(/\n{2,}/).map((x) => ({ t: 'p', x })), tags: userTags.map((t) => ({ t })) } : { type: 'note', subtype: 'snippet', title: first, note: text.trim().length > first.length ? text.trim() : '', tags: userTags.map((t) => ({ t })), policy: 'local_only' });
      receipt(kindOf(it), it.title, o.asDocument ? T('已存为笔记', 'Saved as a note') : T('已存为片段', 'Saved as a snippet'), 'ok', { id: it.id });
      return [it];
    }
    urls.forEach((u) => {
      const c = classify(u);
      if (o.bookmark && c.type === 'article') { c.type = 'website'; c.subtype = 'bookmark'; }
      const dup = S().items.find((x) => x.url && cleanUrl(x.url) === cleanUrl(c.url) && x.state !== 'deleted');
      if (dup) {
        if (note && !dup.note.includes(note)) dup.note = dup.note ? dup.note + '；' + note : note;
        userTags.forEach((t) => { if (!dup.tags.some((x) => x.t === t)) dup.tags.push({ t }); });
        if (dup.state !== 'saved') dup.state = 'saved';
        if (o.later && !dup.later) dup.later = { at: Date.now(), done: null };
        receipt(kindOf(dup), dup.title, T('已存在，已合并备注与标签', 'Already saved; note and tags merged'), 'dup', { id: dup.id });
        out.push(dup);
        return;
      }
      const it = addItem(Object.assign(c, { note, tags: userTags.map((t) => ({ t })), later: o.later ? { at: Date.now(), done: null } : null, stars: c.type === 'project' ? null : undefined }, o.policy ? { policy: o.policy } : {}), true);  // 导入默认 local_only（ADR-013）
      receipt(kindOf(it), it.title, o.later ? T('已存入，并放进待看', 'Saved and added to Later') : T('已存入，正在后台整理', 'Saved; organizing in the background'), 'ok', { id: it.id });
      out.push(it);
    });
    save();
    return out;
  }
  W.saveText = saveText;
  const DOC_EXT = /\.(md|markdown|txt|html?|docx|pdf|xlsx|csv)$/i, IMG_EXT = /\.(png|jpe?g|gif|webp)$/i;
  function saveFiles(files, o) {
    Array.from(files).forEach((f) => {
      if (f.size > window.ZC_LIMITS.file_max_bytes) return receipt('document', f.name, T('超过 25 MB 的上限，没有存入', 'Over the 25 MB limit; not saved'), 'fail');
      if (o && o.linkList && /\.(txt|md|markdown)$/i.test(f.name)) {
        const fr = new FileReader();
        fr.onload = () => { const lines = String(fr.result).split('\n').filter((l) => (o.linkList === 'github' ? /github\.com[/:]/.test(l) : URL_RE.test(l) || /https?:/.test(l))); lines.forEach((l) => saveText(l.replace(/^[-*\s]+/, '').replace(/\[([^\]]*)\]\(([^)]+)\)/g, '$1 $2'))); save(); render(); toast(T(`从 ${f.name} 识别出 ${lines.length} 行链接`, `Found ${lines.length} link lines in ${f.name}`)); };
        return fr.readAsText(f);
      }
      if (IMG_EXT.test(f.name)) { const it = addItem({ type: 'image', title: f.name, summary: T('演示环境不做文字识别。接入后这里是识别出的文字。', 'No OCR in this demo. With a backend, recognized text appears here.'), policy: 'local_only' }); return receipt('image', it.title, T('已存为图片', 'Saved as an image'), 'ok', { id: it.id }); }
      if (!DOC_EXT.test(f.name)) return receipt('document', f.name, T('不支持这种文件', 'This file type is not supported'), 'fail');
      const it = addItem({ type: 'document', title: f.name, summary: T(`${U.bytes(f.size)}，已转成清洁正文`, `${U.bytes(f.size)}, converted to clean text`), policy: 'local_only' });
      receipt('document', it.title, T('已存为笔记', 'Saved as a note'), 'ok', { id: it.id });
      if (/\.(md|markdown|txt)$/i.test(f.name)) { const fr = new FileReader(); fr.onload = () => { it.body = String(fr.result).split(/\n{2,}/).slice(0, 200).map((x) => (/^#+\s/.test(x) ? { t: 'h2', x: x.replace(/^#+\s/, '') } : /^```/.test(x) ? { t: 'code', lang: '', x: x.replace(/^```\w*\n?|```$/g, '') } : { t: 'p', x })); save(); }; fr.readAsText(f); }
    });
    save();
  }
  W.saveFiles = saveFiles;

  // ---------------------------------------------------------------- 命令分发
  function submit(p) {
    const c = p.command, rest = p.rest, has = rest || p.files.length;
    const home = () => { if ((U.route().parts[0] || 'home') === 'home') render(); else go('/home'); };
    if (!c && p.mode === 'memo') { W.addMemo(p.text); return home(); }   // “短文本回车存为备忘”：标签已显示“备忘”（D06）
    if (c === 'search' || (!c && p.mode === 'search')) return go('/search?q=' + encodeURIComponent(rest));
    if (c === 'ask' || (!c && p.mode === 'ask')) return go('/ask?q=' + encodeURIComponent(rest));
    if (c === 'urls') return go('/links' + (rest ? '?q=' + encodeURIComponent(rest) : ''));
    if (c === 'top') return go('/projects');
    if (c === 'recent') return go('/library');
    if (c === 'discover') return go('/discover');
    if (c === 'review') return go('/review');
    if (c === 'import') { if (p.files.length) saveFiles(p.files); return go('/import'); }
    if (c === 'memo') { if (!has) return go('/memos'); W.addMemo(rest); return home(); }
    if (c === 'later') { if (!has) return go('/later'); saveText(rest, { later: true }); if (p.files.length) saveFiles(p.files); return home(); }
    if (c === 'remind') { if (!rest) return go('/reminders'); W.addReminderFromText(rest); return home(); }
    if (c === 'encrypt' || (!c && p.mode === 'secret')) { if (!rest) return go('/vault'); return W.vaultSave(rest, !c).then((ok) => { if (ok === false) { if (cmd) cmd.set(p.text); return; } home(); }); }  // 取消设置主密码：什么都不存，文字留在命令栏
    if (c === 'open_source') { if (!has) return go('/projects'); if (rest) saveText(rest); if (p.files.length) saveFiles(p.files, { linkList: 'github' }); return home(); }
    if (c === 'web') { if (!has) return go('/library?type=article'); if (rest) saveText(rest); if (p.files.length) saveFiles(p.files, { linkList: 'any' }); return home(); }
    if (c === 'document') { if (!has) return go('/library?type=document'); if (rest) saveText(rest, { asDocument: true }); if (p.files.length) saveFiles(p.files); return home(); }
    if (rest) saveText(rest);
    if (p.files.length) saveFiles(p.files);
    home();
  }
  W.addMemo = (text) => { const it = addItem({ type: 'note', subtype: 'memo', title: text.trim(), policy: 'local_only' }); save(); receipt('memo', it.title, T('已记下', 'Jotted down'), 'ok', { id: it.id }); return it; };

  // ---------------------------------------------------------------- 搜索（searchKnowledge）
  const textOf = (it) => [it.title, it.note, it.summary, (it.tags || []).map((x) => x.t).join(' '), it.url || '', (it.body || []).map((b) => b.x).join(' ')].join(' ').toLowerCase();
  function search(q, pool) {
    const terms = q.toLowerCase().split(/\s+/).filter(Boolean);
    if (!terms.length) return [];
    return (pool || items(live)).map((it) => { const hay = textOf(it); const score = terms.reduce((n, t) => n + (hay.includes(t) ? 1 + (it.title.toLowerCase().includes(t) ? 1 : 0) : 0), 0); return { it, score }; })
      .filter((x) => x.score >= Math.min(terms.length, 1)).sort((a, b) => b.score - a.score || b.it.created - a.it.created);
  }
  const hl = (q) => { const terms = q.split(/\s+/).filter(Boolean).map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')); const re = terms.length ? new RegExp('(' + terms.join('|') + ')', 'gi') : null; return (s) => (re ? s.replace(/(<[^>]+>)|([^<]+)/g, (m, tag, txt) => tag || txt.replace(re, '<mark>$1</mark>')) : s); };
  W.search = search;
  function liveResults(q) {
    const box = $('#live');
    if (!box) return;
    if (!q) { box.innerHTML = ''; return; }
    const found = search(q).slice(0, 5);
    box.innerHTML = found.length ? `<div class="section-title"><span>${T('边输边搜', 'As you type')}</span><span class="faint">${T('回车看全部结果', 'Press Enter for all results')}</span></div><div class="list">${found.map((x) => row(x.it, { hl: hl(q) })).join('')}</div>` : '';
  }

  // ---------------------------------------------------------------- 首页
  W.views.home = (r) => {
    const demo = r.q.get('demo');
    if (demo === 'receipts' && !W.receipts.length) {
      saveText('ai 编程 https://github.com/northwind/agent-notes'); saveText('#数据库 讲索引的 https://blog.example.dev/btree-vs-hash'); W.addMemo('周三前把导入向导的文案过一遍');
      W.addReminderFromText('明天下午三点 续域名', true); receipt('secret', '公司 VPN', T('内容已在本机加密，服务器只保存密文', 'Encrypted on this device; the server stores only ciphertext'), 'ok', { vault: true });
      receipt('article', 'https://members.example.com/post/8841', T('这个页面需要登录才能读取。你的输入已保留，可以用浏览器扩展收藏', 'This page needs sign-in. Your input was kept; save it with the browser extension'), 'fail');
    }
    const EX = [[T('存', 'Save'), 'ai 编程 https://github.com/xxx/xxx'], [T('搜', 'Search'), T('向量数据库', 'vector database')], [T('问', 'Ask'), T('pgvector 怎么建索引？', 'How do I index pgvector?')], [T('提醒', 'Remind'), T('/提醒 明天下午三点 续域名', '/remind tomorrow 3pm renew domain')], [T('加密', 'Encrypt'), 'root Abc@12345 ' + T('测试机', 'test box')]];
    const rc = W.receipts.map((x) => `<div class="row">${x.reminder ? `<span class="mark mark--image">${T('提', 'R')}</span>` : mark(x.kind)}<div${x.id ? ` data-act="open" data-id="${x.id}" role="link" tabindex="0"` : x.vault ? ' data-act="nav" data-to="/vault" role="link" tabindex="0"' : x.reminder ? ' data-act="nav" data-to="/reminders" role="link" tabindex="0"' : ''}><div class="row__title">${esc(x.title)}</div><div class="row__sub">${esc(x.detail)}</div></div><div class="row__meta">${pill(x.state === 'ok' ? T('完成', 'Done') : x.state === 'dup' ? T('已合并', 'Merged') : T('没有存入', 'Not saved'), x.state === 'ok' ? 'ok' : x.state === 'dup' ? '' : 'danger')}</div></div>`).join('');
    const recent = items(live).sort((a, b) => b.created - a.created).slice(0, 8);
    return {
      title: T('首页', 'Home'), hero: true, cmdValue: demo === 'menu' ? '/' : demo ? '' : null, pinMenu: demo === 'menu',
      html: `<main class="home"><div class="wordmark"><span class="wordmark__name">${T('知藏', 'Zhicang')}</span><span class="wordmark__sub">${T('— AI 智能知识收藏系统', '— AI Knowledge Collection System')}</span></div>` +
        `<p class="lead"><b>${T('随手存，随时找。', 'Save anything, find it anytime.')}</b>${T('链接、文章、开源项目、笔记、密码，都交给这一个输入框。', ' Links, articles, repos, notes and passwords all go in this one box.')}</p>` +
        U.cmdbarHTML({ hero: true }) + `<div class="examples">${EX.map(([l, f]) => `<button class="example" data-act="example" data-fill="${esc(f)}"><b>${l}</b><span class="mono">${esc(f)}</span></button>`).join('')}</div><div id="live"></div>` +
        (demo === 'menu' ? '<div style="height:640px"></div>' : '') +
        (rc ? `<div class="section-title"><span>${T('刚才的操作', 'Just now')}</span><button class="linkish" data-act="receipts.clear">${T('清空', 'Clear')}</button></div><div class="list">${rc}</div>` : '') +
        `<div class="section-title"><span>${T('最近存入', 'Recently saved')}</span><a class="faint" href="#/library">${T(`全部 ${items(live).length} 条`, `All ${items(live).length}`)}</a></div><div class="list">${recent.map((x) => row(x)).join('')}</div></main>`,
    };
  };
  on('example', (el) => cmd.set(el.dataset.fill, true));
  on('receipts.clear', () => { W.receipts = []; render(); });

  // ---------------------------------------------------------------- 搜索与问答
  W.views.search = (r) => {
    const q = r.q.get('q') || '', type = r.q.get('type') || '', sort = r.q.get('sort') || 'rel';
    let found = search(q);
    const count = {}; found.forEach((x) => { const k = kindOf(x.it); count[k] = (count[k] || 0) + 1; });
    const total = found.length;
    if (type) found = found.filter((x) => kindOf(x.it) === type);
    if (sort === 'new') found.sort((a, b) => b.it.created - a.it.created);
    if (sort === 'stars') found.sort((a, b) => (b.it.stars || 0) - (a.it.stars || 0));
    const secrets = S().vault.items.filter((v) => q && v.label.toLowerCase().includes(q.toLowerCase()));
    const list = found.map((x) => row(x.it, { hl: hl(q), extra: pill(T('关键词', 'Keyword')) })).join('') +
      (type ? '' : secrets.map((v) => `<div class="row">${mark('secret')}<div data-act="nav" data-to="/vault" role="link" tabindex="0"><div class="row__title">${hl(q)(esc(v.label))}</div><div class="row__foot">${pill(W.kindLabel(v.kinds[0]), 'danger')}<span>${T('密文只按标签命中，内容不参与搜索', 'Secrets match by label only; content is never searched')}</span></div></div><div class="row__meta">${icon('lock')}</div></div>`).join(''));
    return { title: T('搜索', 'Search'), cmdValue: q, html: page(`“${esc(q)}”`, T(`找到 ${total + secrets.length} 条。`, `${total + secrets.length} results.`) + ' ' + T('原型只做关键词匹配；语义检索由后端提供。', 'This prototype matches keywords only; semantic search needs the backend.'),
      segs([['rel', T('相关度', 'Relevance')], ['new', T('最新', 'Newest')], ['stars', T('星标', 'Stars')]], sort, 'q.sort') + `<button class="btn btn--sm" data-act="nav" data-to="/ask?q=${encodeURIComponent(q)}">${T('改为提问', 'Ask instead')}</button>`,
      `<div class="filters">${chips([['', T('全部', 'All'), total]].concat(Object.keys(count).map((k) => [k, kindName(k), count[k]])), type, 'q.type')}</div>` + (list ? `<div class="list">${list}</div>` : empty(T('没有找到', 'Nothing found'), T('换个说法，或直接提问试试。', 'Try other words, or ask a question instead.')))) };
  };
  on('q.sort', (el) => setQ('sort', el.dataset.v)); on('q.type', (el) => setQ('type', el.dataset.v));
  W.views.ask = (r) => {
    const q = r.q.get('q') || '';
    const found = search(q.replace(/[?？]/g, ' ')).slice(0, 4);
    const priv = found.filter((x) => policyOf(x.it) !== 'remote_allowed').length;
    const c = S().connectors.find((x) => x.state === 'active');
    const model = priv ? (c && c.online ? T(`内网模型 ${c.model}`, `your private model ${c.model}`) : null) : (S().prefs.remoteOn ? T('云端模型', 'the cloud model') : null);
    const src = found.map((x, i) => row(x.it, { hl: hl(q), extra: `<span class="cite">${i + 1}</span>` })).join('');
    return { title: T('问答', 'Ask'), cmdValue: q, idle: 'ask', html: page(esc(q), found.length ? T(`依据你的 ${found.length} 条收藏回答。`, `Answered from ${found.length} of your saved items.`) : '', `<button class="btn btn--sm" data-act="nav" data-to="/search?q=${encodeURIComponent(q)}">${T('看搜索结果', 'See search results')}</button>`,
      (found.length ? `<section class="panel"><div class="panel__body"><div class="answer"><p class="muted">${model ? T(`正式环境里，这里由${model}只根据下面的引用写出回答，每个论断带编号${priv ? `；因为引用里有 ${priv} 条私有内容，所以不会用云端模型` : ''}。`, `In production, ${model} writes the answer here from the sources below only, with a numbered citation on every claim${priv ? `; ${priv} private items are cited, so the cloud model is not used` : ''}.`) : T('引用里有私有内容，但内网模型不在线，云端模型也不能看这些内容：正式环境里会提示你等待，或只用公开内容回答。', 'Private items are cited but your private model is offline, and the cloud model may not see them: production asks you to wait, or to answer from public items only.')}</p></div></div><div class="panel__foot">${T('原型没有接入模型，所以只展示检索到的依据。回答只依据你的收藏，不会去公网搜索。', 'No model is connected in this prototype, so only the retrieved sources are shown. Answers never use the public web.')}</div></section>` +
        `<div class="section-title"><span>${T('引用', 'Sources')}</span></div><div class="list">${src}</div>` : empty(T('你的收藏里没有找到依据', 'Nothing you have saved supports an answer'), T('没有依据时不会编造回答。', 'No answer is made up without evidence.'))), 'page--narrow') };
  };

  // ---------------------------------------------------------------- 资料库（listResources、batchUpdateResources）
  W.views.library = (r) => {
    const type = r.q.get('type') || '', tag = r.q.get('tag') || '', sort = r.q.get('sort') || 'new', st = r.q.get('state') || 'saved';
    const pool = items((x) => x.state === st);
    const count = {}; pool.forEach((x) => { const k = kindOf(x); count[k] = (count[k] || 0) + 1; });
    let list = pool.filter((x) => (!type || kindOf(x) === type) && (!tag || x.tags.some((t) => t.t === tag)));
    list.sort(sort === 'old' ? (a, b) => a.created - b.created : sort === 'stars' ? (a, b) => (b.stars || 0) - (a.stars || 0) : (a, b) => b.created - a.created);
    const tagCount = {}; pool.forEach((x) => x.tags.forEach((t) => { tagCount[t.t] = (tagCount[t.t] || 0) + 1; }));
    const n = W.sel.size;
    const bar = n ? `<div class="note"><span><b>${T(`已选 ${n} 项`, `${n} selected`)}</b></span><span class="inline" style="margin-left:auto">${st === 'saved' ? `<button class="btn btn--sm" data-act="batch" data-v="tag">${T('加标签', 'Add tag')}</button><button class="btn btn--sm" data-act="batch" data-v="later">${T('放进待看', 'Add to Later')}</button><button class="btn btn--sm" data-act="batch" data-v="archive">${T('归档', 'Archive')}</button><button class="btn btn--sm btn--danger" data-act="batch" data-v="delete">${T('删除', 'Delete')}</button>` : `<button class="btn btn--sm" data-act="batch" data-v="restore">${T('恢复', 'Restore')}</button>${st === 'deleted' ? `<button class="btn btn--sm btn--danger" data-act="batch" data-v="purge">${T('永久删除', 'Delete forever')}</button>` : ''}`}<button class="btn btn--sm btn--ghost" data-act="sel.clear">${T('取消选择', 'Clear')}</button></span></div>` : '';
    const side = `<div class="stack"><section class="panel"><div class="panel__head"><h2 class="panel__title">${T('标签', 'Tags')}</h2>${tag ? `<button class="linkish" data-act="q.tag" data-v="">${T('清除', 'Clear')}</button>` : ''}</div><div class="panel__body"><div class="inline">${Object.keys(tagCount).sort((a, b) => tagCount[b] - tagCount[a]).slice(0, 24).map((t) => `<button class="chip${t === tag ? ' is-on' : ''}" data-act="q.tag" data-v="${esc(t)}">${esc(t)} <span class="num">${tagCount[t]}</span></button>`).join('') || `<span class="muted">${T('还没有标签', 'No tags yet')}</span>`}</div></div></section>` +
      `<section class="panel"><div class="panel__body stack">${[['saved', T('收藏', 'Saved')], ['archived', T('已归档', 'Archived')], ['deleted', T('回收站', 'Trash')]].map(([v, l]) => `<div class="spread"><button class="linkish" data-act="q.state" data-v="${v === 'saved' ? '' : v}"${v === st ? ' style="font-weight:650"' : ''}>${l}</button><span class="num faint">${items((x) => x.state === v).length}</span></div>`).join('')}<p class="faint" style="font-size:12px">${T('回收站保留 30 天。', 'Trash is kept for 30 days.')}</p></div></section></div>`;
    return { title: T('资料库', 'Library'), html: page(st === 'saved' ? T('资料库', 'Library') : st === 'archived' ? T('已归档', 'Archived') : T('回收站', 'Trash'), T(`共 ${pool.length} 条。虚线框的标签是 AI 加的，实线框是你加的。`, `${pool.length} items. Dashed tags were added by AI; solid ones are yours.`),
      segs([['new', T('最新', 'Newest')], ['old', T('最早', 'Oldest')], ['stars', T('星标', 'Stars')]], sort, 'q.sort') + `<button class="btn btn--sm" data-act="nav" data-to="/import">${icon('import')}${T('导入', 'Import')}</button>`,
      `<div class="filters">${chips([['', T('全部', 'All'), pool.length]].concat(Object.keys(U.KIND_NAME).filter((k) => count[k]).map((k) => [k, kindName(k), count[k]])), type, 'q.type')}</div>${bar}<div class="split"><div>${list.length ? `<div class="list">${list.map((x) => row(x, { select: true })).join('')}</div>` : empty(T('这里是空的', 'Nothing here'), T('在上面的输入框里粘贴一个链接试试。', 'Paste a link in the box above.'))}</div>${side}</div>`) };
  };
  on('q.tag', (el) => setQ('tag', el.dataset.v)); on('q.state', (el) => { W.sel.clear(); setQ('state', el.dataset.v); });
  on('sel', (el) => { const id = el.dataset.id; if (W.sel.has(id)) W.sel.delete(id); else W.sel.add(id); render(); });
  on('sel.clear', () => { W.sel.clear(); render(); });
  on('batch', async (el) => {
    const ids = Array.from(W.sel), v = el.dataset.v, list = ids.map(byId).filter(Boolean);
    const before = JSON.stringify(list.map((x) => [x.id, x.state, x.later, x.tags]));
    const undo = () => { JSON.parse(before).forEach(([id, state, later, tg]) => { const it = byId(id); if (it) Object.assign(it, { state, later, tags: tg }); }); save(); render(); };
    if (v === 'tag') { const d = await dialog({ title: T('给选中的条目加标签', 'Add a tag to the selected items'), body: field(T('标签', 'Tag'), 'tag', '', { required: true }), actions: [{ label: T('取消', 'Cancel'), value: '' }, { label: T('加上', 'Add'), value: 'ok', kind: 'primary' }], validate: (x) => (x.tag.trim() ? '' : T('写一个标签', 'Enter a tag')) }); if (!d) return; list.forEach((x) => { if (!x.tags.some((t) => t.t === d.tag.trim())) x.tags.push({ t: d.tag.trim() }); }); }
    else if (v === 'later') list.forEach((x) => { if (!x.later) x.later = { at: Date.now(), done: null }; });
    else if (v === 'archive') list.forEach((x) => { x.state = 'archived'; });
    else if (v === 'delete') list.forEach((x) => { x.state = 'deleted'; x.deletedAt = Date.now(); });
    else if (v === 'restore') list.forEach((x) => { x.state = 'saved'; });
    else if (v === 'purge') { if (!(await confirmBox(T(`永久删除 ${ids.length} 项`, `Delete ${ids.length} items forever`), T('删除后无法恢复。', 'This cannot be undone.'), T('永久删除', 'Delete forever'), true))) return; S().items = S().items.filter((x) => !W.sel.has(x.id)); }
    W.sel.clear(); save(); render();
    toast({ tag: T('已加标签', 'Tag added'), later: T('已放进待看', 'Added to Later'), archive: T('已归档', 'Archived'), delete: T('已移到回收站', 'Moved to Trash'), restore: T('已恢复', 'Restored'), purge: T('已永久删除', 'Deleted forever') }[v], v === 'purge' ? null : { undo });
  });

  // ---------------------------------------------------------------- 详情与阅读器（getResource、getContent、updateResource）
  const hlCode = (s) => esc(s).replace(/(--[^\n]*|#[^\n]*)/g, '<span class="c">$1</span>').replace(/\b(CREATE|TABLE|INDEX|EXTENSION|IF NOT EXISTS|PRIMARY KEY|USING|WITH|SELECT|FROM|WHERE|ORDER BY|LIMIT|UPDATE|SET LOCAL|SET|RETURNING|FOR UPDATE SKIP LOCKED|AND|ON|def|return|with|as|for|in|import|pip|install)\b/g, '<span class="k">$1</span>');
  function prose(it, view) {
    if (view === 'summary') return `<div class="prose"><p>${esc(it.summary || T('还没有简介。', 'No summary yet.'))}</p></div>`;
    if (view === 'original') return `<div class="note" style="margin-top:20px"><span>${it.url ? T('原文归档在后端。原型里可以直接打开原链接：', 'The archived original lives on the backend. In this prototype, open the source: ') + `<a class="linkish" href="${esc(it.url)}" target="_blank" rel="noopener noreferrer">${esc(it.url)}</a>` : T('这条内容没有原始链接。', 'This item has no source link.')}</span></div>`;
    if (!it.body || !it.body.length) return `<div class="prose"><p class="muted">${it.proc !== 'ready' ? T('正在整理，稍等。', 'Still being organized.') : it.type === 'note' ? '' : T('演示环境没有抓取正文。接入后端后，这里是清洗过的正文：代码块逐字符保留，可以复制。', 'This demo did not fetch the text. With a backend, the cleaned text appears here, code blocks preserved character for character.')}</p></div>`;
    let ci = 0, hi = 0;
    return `<div class="prose" style="font-size:${S().prefs.fontSize}px">${it.body.map((b) => (b.t === 'h2' ? `<h2 id="h-${hi++}">${esc(b.x)}</h2>` : b.t === 'code' ? `<div class="code"><div class="code__head"><span class="mono">${esc(b.lang || T('未知语言', 'unknown'))}</span><button class="btn btn--sm btn--ghost" data-act="code.copy" data-id="${it.id}" data-i="${ci++}">${T('复制', 'Copy')}</button></div><pre>${hlCode(b.x)}</pre></div>` : `<p>${(it.annotations || []).reduce((s, a) => s.replace(esc(a.quote), `<mark>${esc(a.quote)}</mark>`), esc(b.x))}</p>`)).join('')}</div>`;
  }
  function related(it) {
    const mine = new Set(it.tags.map((t) => t.t));
    return items((x) => live(x) && x.id !== it.id).map((x) => { const shared = x.tags.filter((t) => mine.has(t.t)).map((t) => t.t); const why = shared.length ? T(`同标签“${shared[0]}”`, `Same tag “${shared[0]}”`) : x.domain && x.domain === it.domain ? T(`同来源 ${x.domain}`, `Same source: ${x.domain}`) : (it.body || []).some((b) => b.x.includes(x.title)) || it.title === x.source ? T('这篇提到了它', 'Mentioned here') : ''; return { x, why, s: shared.length * 2 + (x.domain === it.domain ? 1 : 0) + (why ? 1 : 0) }; }).filter((y) => y.why).sort((a, b) => b.s - a.s).slice(0, 4);
  }
  W.views.item = (r) => {
    const it = byId(r.parts[1]);
    if (!it) return W.views.notfound(r);
    const k = kindOf(it), view = r.q.get('view') || 'clean', readerish = ['article', 'document'].includes(k);
    const laterBtn = !it.later ? `<button class="btn btn--sm" data-act="later.add" data-id="${it.id}">${T('放进待看', 'Add to Later')}</button>`
      : `<span class="inline later-state"><span class="muted">${T('待看', 'Later')}</span><div class="seg"><button aria-pressed="${!it.later.done}" data-act="later.undone" data-id="${it.id}">${T('未看', 'Unread')}</button><button aria-pressed="${!!it.later.done}" data-act="later.done" data-id="${it.id}">${T('已看', 'Read')}</button></div><button class="btn btn--sm btn--ghost" data-act="later.remove" data-id="${it.id}">${T('移出', 'Remove')}</button></span>`;
    const tools = (readerish ? segs([['clean', T('清洁正文', 'Clean')], ['original', T('原文', 'Original')], ['summary', T('简介', 'Summary')]], view, 'q.view') : '') + laterBtn;
    const rel = related(it);
    const side = `<aside class="aside"><div><h3>${T('隐私', 'Privacy')}</h3><select class="select" data-change="policy" data-id="${it.id}">${[['inherit', T(`跟随默认（${T(...POLICY[S().prefs.policy[it.type] || 'remote_allowed'])}）`, `Default (${T(...POLICY[S().prefs.policy[it.type] || 'remote_allowed'])})`)]].concat(Object.keys(POLICY).map((p) => [p, T(...POLICY[p])])).map(([v, l]) => `<option value="${v}"${(it.policy || 'inherit') === v ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select></div>` +
      `<div><h3>${T('批注', 'Notes')}</h3>${(it.annotations || []).map((a) => `<div class="mini"><span class="mark mark--sm mark--image">${T('注', 'N')}</span><div style="flex:1">${a.quote ? `“${esc(a.quote)}”` : ''}<small>${esc(a.text)}</small></div><button class="tag__x" data-act="anno.del" data-id="${it.id}" data-a="${a.id}" aria-label="${T('删除批注', 'Delete note')}">×</button></div>`).join('') || `<p class="faint" style="font-size:13px">${T('选中正文里的一句话，再点“加批注”。', 'Select a sentence in the text, then “Add note”.')}</p>`}<button class="btn btn--sm" style="margin-top:8px" data-act="anno.add" data-id="${it.id}">${T('加批注', 'Add note')}</button></div>` +
      `<div><h3>${T('相关的旧收藏', 'Related items you saved before')}</h3>${rel.map((y) => `<div class="mini" data-act="open" data-id="${y.x.id}">${mark(kindOf(y.x), true)}<div>${esc(y.x.title)}<small>${esc(y.why)}</small></div></div>`).join('') || `<p class="faint" style="font-size:13px">${T('暂时没有。', 'None yet.')}</p>`}</div>` +
      `<div class="inline"><button class="btn btn--sm" data-act="item.archive" data-id="${it.id}">${it.state === 'archived' ? T('取消归档', 'Unarchive') : T('归档', 'Archive')}</button><button class="btn btn--sm btn--danger" data-act="item.delete" data-id="${it.id}">${T('删除', 'Delete')}</button></div></aside>`;
    const meta = `<div class="article__meta">${mark(k, true)}<span>${kindName(k)}</span>${it.domain ? `<i class="sep"></i><a class="src" href="${esc(it.url)}" target="_blank" rel="noopener noreferrer">${esc(it.domain)}</a>` : ''}${it.published ? `<i class="sep"></i><span>${T(`${it.published} 发布`, `Published ${it.published}`)}</span>` : ''}<i class="sep"></i><span>${T('存入于', 'Saved')} ${U.ago(it.created)}</span>${it.minutes ? `<i class="sep"></i><span>${T(`${it.minutes} 分钟读完`, `${it.minutes} min read`)}</span>` : ''}</div>` +
      `<div class="inline" style="margin-top:12px">${tags(it.tags, it.id)}<button class="btn btn--sm btn--ghost" data-act="tag.add" data-id="${it.id}">${icon('plus')}${T('标签', 'Tag')}</button></div>`;
    const proj = k === 'project' ? `<section class="panel" style="margin-top:20px"><div class="panel__body"><dl class="kv"><dt>${T('星标', 'Stars')}</dt><dd class="num">${U.num(it.stars)}</dd><dt>${T('语言', 'Language')}</dt><dd>${esc(it.language || T('未知', 'Unknown'))}</dd><dt>${T('许可证', 'License')}</dt><dd>${esc(it.license || T('未知', 'Unknown'))}</dd><dt>${T('最近提交', 'Last push')}</dt><dd>${it.pushed ? U.ago(it.pushed) : T('未知', 'Unknown')}</dd><dt>${T('近 30 天', 'Last 30 days')}</dt><dd class="num">${it.trend == null ? T('数据不足', 'Not enough data') : (it.trend > 0 ? '+' : '') + it.trend}</dd></dl>` +
      `${it.samples && it.samples.length > 2 ? `<div class="bars" style="margin-top:14px">${it.samples.map((h) => `<i style="height:${h}%"></i>`).join('')}</div><p class="faint" style="font-size:12px;margin-top:6px">${T(`星标采样 ${it.samples.length} 次。数值来自 GitHub，不编造。`, `${it.samples.length} star samples. Numbers come from GitHub; none are made up.`)}</p>` : ''}</div></section>` : '';
    return { title: it.title, tools, html: `<div class="reader"><nav class="toc"><a href="#/library" data-act="back">${icon('back')} ${T('返回', 'Back')}</a>${view === 'clean' ? (it.body || []).filter((b) => b.t === 'h2').map((b, i) => `<a href="#h-${i}" data-act="toc" data-i="${i}">${esc(b.x)}</a>`).join('') : ''}</nav>` +
      `<article><h1 class="article__title${k === 'project' ? ' mono' : ''}" style="${k === 'memo' ? 'font-size:22px' : ''}">${esc(it.title)}</h1>${meta}` +
      `${it.summary && view !== 'summary' && it.type !== 'note' ? `<div class="article__summary"><b>${k === 'image' ? T('识别出的文字', 'Recognized text') : T('AI 简介', 'AI summary')}</b>　${esc(it.summary)}</div>` : ''}` +
      `<div class="article__note"><div class="spread"><b>${T('我的备注', 'My note')}</b><button class="linkish" data-act="note.edit" data-id="${it.id}">${it.note ? T('修改', 'Edit') : T('写备注', 'Add a note')}</button></div>${it.note ? `<p style="margin-top:6px;white-space:pre-wrap">${esc(it.note)}</p>` : ''}</div>${proj}${prose(it, view)}</article>${side}</div>` };
  };
  on('q.view', (el) => setQ('view', el.dataset.v === 'clean' ? '' : el.dataset.v));
  on('toc', (el) => { const h = document.getElementById('h-' + el.dataset.i); if (h) h.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' }); });
  on('back', () => history.length > 1 ? history.back() : go('/library'));
  const mut = (fn, msg) => (el) => { const it = byId(el.dataset.id); if (!it) return; fn(it, el); save(); render(); if (msg) toast(typeof msg === 'function' ? msg(it) : msg); };
  on('later.add', mut((it) => { it.later = { at: Date.now(), done: null }; }, () => T('已放进待看', 'Added to Later')));
  on('later.done', mut((it) => { it.later.done = Date.now(); }, () => T('已标为已看', 'Marked as read')));
  on('later.undone', mut((it) => { it.later.done = null; }, () => T('已移回未看', 'Marked unread')));
  on('later.remove', mut((it) => { it.later = null; }, () => T('已移出待看', 'Removed from Later')));
  on('item.archive', mut((it) => { it.state = it.state === 'archived' ? 'saved' : 'archived'; }, (it) => (it.state === 'archived' ? T('已归档', 'Archived') : T('已取消归档', 'Unarchived'))));
  on('item.delete', (el) => { const it = byId(el.dataset.id); it.state = 'deleted'; it.deletedAt = Date.now(); save(); go('/library'); toast(T('已移到回收站', 'Moved to Trash'), { undo: () => { it.state = 'saved'; save(); render(); } }); });
  on('tag.remove', mut((it, el) => { it.tags = it.tags.filter((t) => t.t !== el.dataset.tag); }));
  on('tag.add', async (el) => { const d = await dialog({ title: T('加标签', 'Add a tag'), body: field(T('标签', 'Tag'), 'tag', ''), actions: [{ label: T('取消', 'Cancel'), value: '' }, { label: T('加上', 'Add'), value: 'ok', kind: 'primary' }] }); const it = byId(el.dataset.id); if (d && d.tag.trim() && !it.tags.some((t) => t.t === d.tag.trim())) { it.tags.push({ t: d.tag.trim() }); save(); render(); } });
  on('note.edit', async (el) => { const it = byId(el.dataset.id); const d = await dialog({ title: T('我的备注', 'My note'), body: field(T('备注', 'Note'), 'note', it.note, { type: 'textarea', help: T('备注是你自己的话，AI 不会改动。', 'Your note is yours; AI never edits it.') }), actions: [{ label: T('取消', 'Cancel'), value: '' }, { label: T('保存', 'Save'), value: 'ok', kind: 'primary' }] }); if (d) { it.note = d.note.trim(); save(); render(); } });
  on('anno.add', async (el) => { const it = byId(el.dataset.id); const quote = String(window.getSelection()).trim().slice(0, 200); const d = await dialog({ title: T('加批注', 'Add a note'), body: (quote ? `<p class="muted">“${esc(quote)}”</p>` : '') + field(T('批注', 'Note'), 'text', '', { type: 'textarea', rows: 3 }), actions: [{ label: T('取消', 'Cancel'), value: '' }, { label: T('保存', 'Save'), value: 'ok', kind: 'primary' }], validate: (x) => (x.text.trim() ? '' : T('写点什么', 'Write something')) }); if (d) { it.annotations = it.annotations || []; it.annotations.push({ id: U.uid(), quote, text: d.text.trim(), at: Date.now() }); save(); render(); } });
  on('anno.del', mut((it, el) => { it.annotations = it.annotations.filter((a) => a.id !== el.dataset.a); }));
  on('code.copy', (el) => { const it = byId(el.dataset.id); U.copy(it.body.filter((b) => b.t === 'code')[+el.dataset.i].x); });
  document.addEventListener('change', (e) => { const el = e.target.closest('[data-change]'); if (!el) return; const h = W.changes[el.dataset.change]; if (h) h(el); });
  W.changes = { policy: (el) => { byId(el.dataset.id).policy = el.value; save(); toast(T('已更新隐私设置', 'Privacy updated')); } };

  // ---------------------------------------------------------------- 开源（/排行）
  W.views.projects = (r) => {
    const sort = r.q.get('sort') || 'stars', langF = r.q.get('lang') || '';
    const pool = items((x) => x.type === 'project' && x.state === 'saved');
    const langs = {}; pool.forEach((x) => { const l = x.language || T('未知', 'Unknown'); langs[l] = (langs[l] || 0) + 1; });
    const list = pool.filter((x) => !langF || (x.language || T('未知', 'Unknown')) === langF).sort({ stars: (a, b) => (b.stars || -1) - (a.stars || -1), trend: (a, b) => (b.trend == null ? -1e9 : b.trend) - (a.trend == null ? -1e9 : a.trend), pushed: (a, b) => (b.pushed || 0) - (a.pushed || 0), created: (a, b) => b.created - a.created }[sort]);
    const rows = list.map((x, i) => `<tr data-act="open" data-id="${x.id}" style="cursor:pointer"><td><span class="rank">${i + 1}</span></td><td><span class="mono">${esc(x.title)}</span><div class="muted">${esc(x.summary)}</div></td><td>${esc(x.language || T('未知', 'Unknown'))}</td><td class="r num">${U.num(x.stars)}</td><td class="r num${x.trend == null ? ' faint' : ''}">${x.trend == null ? T('数据不足', 'Not enough data') : (x.trend > 0 ? '+' : '') + x.trend}</td><td>${x.pushed ? U.ago(x.pushed) : T('未知', 'Unknown')}</td><td>${tags(x.tags)}</td></tr>`).join('');
    return { title: T('开源', 'Repos'), html: page(T('开源排行', 'Repos by stars'), T(`${pool.length} 个项目。星标数来自 GitHub；取不到的显示“未知”，采样不足不显示趋势。`, `${pool.length} repos. Stars come from GitHub; unknown values say so, and no trend is shown without enough samples.`),
      segs([['stars', T('星标', 'Stars')], ['trend', T('近 30 天', '30 days')], ['pushed', T('最近提交', 'Last push')], ['created', T('收藏时间', 'Saved')]], sort, 'q.sort') + `<button class="btn btn--sm" data-act="nav" data-to="/discover">${T('发现库', 'Discovered')} ${items((x) => x.state === 'discovered').length}</button>`,
      `<div class="filters">${chips([['', T('全部语言', 'All languages'), pool.length]].concat(Object.keys(langs).map((l) => [l, l, langs[l]])), langF, 'q.plang')}</div>` + (list.length ? `<section class="panel"><div class="table-wrap"><table class="table"><thead><tr><th></th><th>${T('项目', 'Repo')}</th><th>${T('语言', 'Language')}</th><th class="r">${T('星标', 'Stars')}</th><th class="r">${T('近 30 天', '30 days')}</th><th>${T('最近提交', 'Last push')}</th><th>${T('标签', 'Tags')}</th></tr></thead><tbody>${rows}</tbody></table></div></section>` : empty(T('还没有开源项目', 'No repos yet'), T('粘贴一个 GitHub 链接，或输入 /开源。', 'Paste a GitHub link, or type /repo.')))) };
  };
  on('q.plang', (el) => setQ('lang', el.dataset.v));

  // ---------------------------------------------------------------- 网址（/网址）
  W.views.links = (r) => {
    const q = r.q.get('q') || '', dom = r.q.get('domain') || '', all = r.q.get('all') === '1';
    let pool = items((x) => live(x) && x.url && (all || x.type === 'website'));
    if (q) pool = search(q, pool).map((x) => x.it);
    const doms = {}; pool.forEach((x) => { doms[x.domain] = (doms[x.domain] || 0) + 1; });
    const groups = Object.keys(doms).filter((d) => !dom || d === dom).sort((a, b) => doms[b] - doms[a]);
    const body = groups.map((d) => `<div class="day"><span class="mono">${esc(d)}</span>　<span class="faint num">${doms[d]}</span></div><div class="list">${pool.filter((x) => x.domain === d).map((x) => row(x, { hl: q ? hl(q) : null, actions: x.type === 'website' && x.subtype === 'bookmark' ? `<button class="btn btn--sm" data-act="link.fetch" data-id="${x.id}">${T('抓取正文', 'Fetch page')}</button>` : `<span>${kindName(kindOf(x))}</span>` })).join('')}</div>`).join('');
    return { title: T('网址', 'Links'), cmdValue: q ? '/' + T('网址', 'link') + ' ' + q : null, html: page(T('网址', 'Links'), q ? T(`在存过的链接里找“${esc(q)}”：${pool.length} 条。`, `${pool.length} links matching “${esc(q)}”.`) : T('只存了链接、标题、简介的书签。想在所有收藏的原始链接里找，打开右边的开关，或输入 /网址 加关键词。', 'Bookmarks: link, title and description only. To search the source links of everything you saved, flip the switch or type /link and a word.'),
      `<span class="inline"><span class="muted">${T('包含其他收藏的链接', 'Include links of other items')}</span><span class="switch${all ? ' is-on' : ''}" role="switch" aria-checked="${all}" tabindex="0" data-act="q" data-k="all" data-v="${all ? '' : '1'}"></span></span>`,
      `<div class="filters">${chips([['', T('全部域名', 'All sites'), pool.length]].concat(Object.keys(doms).sort((a, b) => doms[b] - doms[a]).slice(0, 8).map((d) => [d, d, doms[d]])), dom, 'q.domain')}</div>` + (body || empty(T('没有网址', 'No links'), T('粘贴一个网站首页的链接，或在扩展里点“收藏网址”。', 'Paste a site address, or use “Save link” in the extension.')))) };
  };
  on('q.domain', (el) => setQ('domain', el.dataset.v));
  on('link.fetch', mut((it) => { it.type = 'article'; delete it.subtype; simulate(it); }, () => T('开始抓取正文', 'Fetching the page')));

  // ---------------------------------------------------------------- 备忘（/备忘）
  W.views.memos = (r) => {
    const tab = r.q.get('tab') || 'memo';
    const pool = items((x) => live(x) && x.type === 'note' && (x.subtype || 'memo') === tab).sort((a, b) => b.created - a.created);
    let last = '';
    const body = pool.map((x) => { const d = U.dayLabel(x.created); const head = d !== last ? `${last ? '</div>' : ''}<div class="day">${d}</div><div class="list">` : ''; last = d; return head + `<div class="memo"><div class="memo__text">${esc(x.title)}${x.note ? '\n' + esc(x.note) : ''}</div><div class="memo__foot"><span>${U.hm(x.created)}</span>${tags(x.tags)}<span style="margin-left:auto" class="inline"><button class="linkish" data-act="memo.edit" data-id="${x.id}">${T('修改', 'Edit')}</button><button class="linkish" data-act="item.delete2" data-id="${x.id}">${T('删除', 'Delete')}</button></span></div></div>`; }).join('') + (last ? '</div>' : '');
    return { title: T('备忘', 'Memos'), idle: 'memo', html: page(T('备忘', 'Memos'), T('随手记的短内容，回车即存。成篇的文档在“笔记”；想被提醒用 /提醒。', 'Short things you jot down. Whole documents are Notes; for reminders use /remind.'), segs([['memo', T(`备忘 ${items((x) => live(x) && x.type === 'note' && (x.subtype || 'memo') === 'memo').length}`, 'Memos')], ['snippet', T(`片段 ${items((x) => live(x) && x.subtype === 'snippet').length}`, 'Snippets')]], tab, 'q.tab'),
      (tab === 'memo' ? `<form class="composer" data-submit="memo.new"><textarea class="input" name="text" rows="2" placeholder="${T('记点什么……', 'Jot something down…')}"></textarea><button class="btn btn--primary">${T('记下', 'Jot down')}</button></form>` : `<p class="muted">${T('片段是从别处复制来的一小段，在扩展里“收藏选中内容”，或把一段长文字直接丢进输入框。', 'Snippets are short passages copied from elsewhere: use “Save selection” in the extension, or drop a longer passage into the box.')}</p>`) +
      (body || empty(tab === 'memo' ? T('还没有备忘', 'No memos yet') : T('还没有片段', 'No snippets yet'))), 'page--narrow') };
  };
  on('q.tab', (el) => setQ('tab', el.dataset.v === 'memo' || el.dataset.v === 'todo' || el.dataset.v === 'unread' ? '' : el.dataset.v));
  document.addEventListener('submit', (e) => { const f = e.target.closest('[data-submit]'); if (!f) return; e.preventDefault(); const data = {}; $$('[name]', f).forEach((x) => { data[x.name] = x.type === 'checkbox' ? x.checked : x.value; }); const h = W.submits[f.dataset.submit]; if (h) h(data, f); });
  W.submits = { 'memo.new': (d) => { if (!d.text.trim()) return; W.addMemo(d.text); W.receipts.shift(); render(); toast(T('已记下', 'Jotted down')); } };
  on('memo.edit', async (el) => { const it = byId(el.dataset.id); const d = await dialog({ title: T('修改备忘', 'Edit memo'), body: field(T('内容', 'Text'), 'text', it.title + (it.note ? '\n' + it.note : ''), { type: 'textarea', rows: 6 }), actions: [{ label: T('取消', 'Cancel'), value: '' }, { label: T('保存', 'Save'), value: 'ok', kind: 'primary' }], validate: (x) => (x.text.trim() ? '' : T('内容不能为空', 'It cannot be empty')) }); if (d) { it.title = d.text.trim(); it.note = ''; it.updated = Date.now(); save(); render(); } });
  on('item.delete2', (el) => { const it = byId(el.dataset.id); it.state = 'deleted'; save(); render(); toast(T('已移到回收站', 'Moved to Trash'), { undo: () => { it.state = 'saved'; save(); render(); } }); });

  // ---------------------------------------------------------------- 待看（/待看）：只有未看、已看两个状态，不带提醒
  W.views.later = (r) => {
    const tab = r.q.get('tab') || 'unread';
    const all = items((x) => live(x) && x.later), un = all.filter((x) => !x.later.done), done = all.filter((x) => x.later.done);
    const list = (tab === 'unread' ? un.sort((a, b) => b.later.at - a.later.at) : done.sort((a, b) => b.later.done - a.later.done));
    const act = (x) => `<div class="inline">${tab === 'unread' ? `<button class="btn btn--sm" data-act="later.done" data-id="${x.id}">${T('标为已看', 'Mark read')}</button>` : `<button class="btn btn--sm" data-act="later.undone" data-id="${x.id}">${T('移回未看', 'Mark unread')}</button>`}<button class="btn btn--sm btn--ghost" data-act="later.remove" data-id="${x.id}">${T('移出', 'Remove')}</button></div>`;
    return { title: T('待看', 'Later'), html: page(T('待看', 'Later'), T('接下来准备看的东西，只有“未看”“已看”两个状态。输入 /待看 加链接放进来；想定时间提醒自己，用 /提醒。', 'Things you plan to read next: just “unread” and “read”. Type /later and a link to add one; to be reminded at a time, use /remind.'),
      segs([['unread', T(`未看 ${un.length}`, `Unread ${un.length}`)], ['done', T(`已看 ${done.length}`, `Read ${done.length}`)]], tab, 'q.tab'),
      list.length ? `<div class="list">${list.map((x) => row(x, { actions: act(x), noLater: true, extra: `<span>${tab === 'unread' ? T('放入于', 'Added') + ' ' + U.ago(x.later.at) : T('看完于', 'Read') + ' ' + U.ago(x.later.done)}</span>` })).join('')}</div>` : empty(tab === 'unread' ? T('没有待看的了', 'Nothing left to read') : T('还没有看完的', 'Nothing read yet'), tab === 'unread' ? T('在输入框里输入 /待看 加一个链接。', 'Type /later and a link in the box.') : ''), 'page--narrow') };
  };

  // ---------------------------------------------------------------- 提醒（/提醒）：一个时间加一段文字，独立于其他内容
  function addReminder(content, at, source) { const m = { id: U.uid(), content, at, state: 'scheduled', source: source || '' }; S().reminders.push(m); save(); return m; }
  W.addReminderFromText = (text, quiet) => {
    const p = U.getCore().parseReminder(text, U.isoLocal(Date.now()));
    if (p && p.content && !p.in_past) { const m = addReminder(p.content, new Date(p.remind_at).getTime(), text); receipt('memo', m.content, T(`将于 ${U.full(m.at)} 提醒`, `You will be reminded ${U.full(m.at)}`), 'ok', { reminder: true }); return m; }
    if (!quiet) reminderDialog({ content: p ? p.content : text, at: p && !p.in_past ? new Date(p.remind_at).getTime() : Date.now() + 3600e3, source: text }, p && p.in_past ? T('这个时间已经过去了，请改一个。', 'That time has passed. Pick another.') : p ? T('提醒什么？写上内容。', 'Remind you of what? Add the text.') : T('没看懂时间，请直接选一个。', 'Could not read the time. Pick one.'));
    return null;
  };
  async function reminderDialog(m, hint) {
    const d = await dialog({ title: m.id ? T('修改提醒', 'Edit reminder') : T('新建提醒', 'New reminder'), body: (hint ? `<p class="dialog__err">${esc(hint)}</p>` : '') + field(T('提醒内容', 'Remind me to'), 'content', m.content || '', { required: true }) + field(T('时间', 'When'), 'at', U.toInput(m.at || Date.now() + 3600e3), { type: 'datetime-local', required: true }),
      actions: [{ label: T('取消', 'Cancel'), value: '' }, { label: T('保存', 'Save'), value: 'ok', kind: 'primary' }], validate: (x) => (!x.content.trim() ? T('写上提醒内容', 'Add the text') : !x.at || new Date(x.at).getTime() <= Date.now() ? T('时间要在现在之后', 'The time must be in the future') : '') });
    if (!d) return;
    if (m.id) Object.assign(m, { content: d.content.trim(), at: new Date(d.at).getTime(), state: 'scheduled' }); else addReminder(d.content.trim(), new Date(d.at).getTime(), m.source);
    save(); render(); toast(T('提醒已保存', 'Reminder saved'));
  }
  W.views.reminders = (r) => {
    const tab = r.q.get('tab') || 'todo';
    const all = S().reminders, due = all.filter((m) => m.state === 'sent').sort((a, b) => a.at - b.at), sched = all.filter((m) => m.state === 'scheduled').sort((a, b) => a.at - b.at), done = all.filter((m) => m.state === 'done').sort((a, b) => b.at - a.at);
    const line = (m) => `<div class="row"><span class="time">${U.hm(m.at)}</span><div><div class="row__title${m.state === 'done' ? ' done-title' : ''}">${esc(m.content).replace(/(https?:\/\/[^\s]+)/g, '<a class="linkish" href="$1" target="_blank" rel="noopener noreferrer">$1</a>')}</div>${m.source && m.source !== m.content ? `<div class="row__foot"><span>${T('原话：', 'You typed: ')}“${esc(m.source)}”</span></div>` : ''}</div><div class="row__meta"><div class="inline">${m.state !== 'done' ? `<button class="btn btn--sm${m.state === 'sent' ? ' btn--primary' : ''}" data-act="rem.done" data-id="${m.id}">${T('完成', 'Done')}</button><button class="btn btn--sm" data-act="rem.edit" data-id="${m.id}">${m.state === 'sent' ? T('稍后提醒', 'Snooze') : T('改时间', 'Change')}</button>` : `<button class="btn btn--sm" data-act="rem.edit" data-id="${m.id}">${T('再提醒一次', 'Remind again')}</button>`}<button class="btn btn--sm btn--ghost" data-act="rem.del" data-id="${m.id}">${T('删除', 'Delete')}</button></div></div></div>`;
    const group = (list) => { let last = '', out = ''; list.forEach((m) => { const d = U.dayLabel(m.at); if (d !== last) { out += `${last ? '</div>' : ''}<div class="day">${d}</div><div class="list">`; last = d; } out += line(m); }); return out + (last ? '</div>' : ''); };
    const body = tab === 'todo' ? (due.length ? `<div class="day" style="color:var(--danger)">${T('到时间了，还没处理', 'Due and not handled')}</div><div class="list">${due.map(line).join('')}</div>` : '') + (group(sched) || (due.length ? '' : empty(T('没有提醒', 'No reminders'), T('在上面写一句，比如“明天下午三点 续域名”。', 'Write one above, like “tomorrow 3pm renew domain”.')))) : (group(done) || empty(T('还没有完成的提醒', 'No finished reminders')));
    return { title: T('提醒', 'Reminders'), idle: 'remind', html: page(T('提醒', 'Reminders'), T('一个时间加一段文字，到点通知你。提醒是独立的，不挂在收藏、备忘或待看上；通知通道在“设置 → 通知”。', 'A time and a line of text; you are notified when it is due. Reminders stand alone and are not attached to saved items, memos or Later. Channels are under Settings → Notifications.'),
      segs([['todo', T(`待提醒 ${sched.length + due.length}`, `Upcoming ${sched.length + due.length}`)], ['done', T(`已完成 ${done.length}`, `Done ${done.length}`)]], tab, 'q.tab'),
      `<form class="composer" data-submit="rem.new"><div style="flex:1"><input class="input" name="text" autocomplete="off" placeholder="${T('先写时间，再写内容：明天下午三点 续域名', 'Time first, then the text: tomorrow 3pm renew domain')}"><div class="composer__hint" id="rem-hint">${T('支持：明天、后天、周五、下周三、今晚、3点、30分钟后、12月1日 09:00、tomorrow 3pm、in 2 hours', 'Understands: tomorrow, fri, next monday, tonight, 3pm, in 2 hours, 2026-12-01 09:00')}</div></div><button class="btn btn--primary">${T('设提醒', 'Set reminder')}</button><button class="btn" type="button" data-act="rem.pick">${T('选时间', 'Pick a time')}</button></form>` + body, 'page--narrow'),
      after() { const input = $('[data-submit="rem.new"] [name=text]'), hint = $('#rem-hint'), base = hint.textContent; input.addEventListener('input', () => { const p = input.value.trim() && U.getCore().parseReminder(input.value, U.isoLocal(Date.now())); hint.innerHTML = p ? (p.in_past ? `<span style="color:var(--danger)">${T('这个时间已经过去了', 'That time has passed')}</span>` : `<span class="tok-time">${U.full(new Date(p.remind_at).getTime())}</span>　${esc(p.content || T('（还没写内容）', '(no text yet)'))}`) : input.value.trim() ? T('没看懂时间：先写时间再写内容，或点“选时间”。', 'Could not read a time: put the time first, or use “Pick a time”.') : base; }); } };
  };
  W.submits['rem.new'] = (d) => { if (!d.text.trim()) return; if (W.addReminderFromText(d.text)) { W.receipts.shift(); render(); toast(T('提醒已保存', 'Reminder saved')); } };
  on('rem.pick', () => reminderDialog({ content: ($('[data-submit="rem.new"] [name=text]') || {}).value || '' }));
  const rem = (id) => S().reminders.find((m) => m.id === id);
  on('rem.done', (el) => { rem(el.dataset.id).state = 'done'; save(); render(); });
  on('rem.edit', (el) => { const m = rem(el.dataset.id); reminderDialog(m.state === 'scheduled' ? m : Object.assign(m, { at: Date.now() + 3600e3 })); });
  on('rem.del', (el) => { const m = rem(el.dataset.id); S().reminders = S().reminders.filter((x) => x !== m); save(); render(); toast(T('提醒已删除', 'Reminder deleted'), { undo: () => { S().reminders.push(m); save(); render(); } }); });
  /** 到点检查：正式实现里由服务器的调度器完成，并发往邮件与 webhook；原型只发应用内通知。 */
  function tick() {
    const now = Date.now(); let fired = 0;
    S().reminders.forEach((m) => { if (m.state === 'scheduled' && m.at <= now) { m.state = 'sent'; S().notifications.unshift({ id: U.uid(), title: T('提醒：', 'Reminder: ') + m.content, body: U.full(m.at), at: now, read: false }); toast(T('提醒：', 'Reminder: ') + m.content, { kind: 'warn', ms: 9000 }); fired++; } });
    if (fired) { save(); if (!document.querySelector('.scrim-dialog')) render(); }
    if (W.vaultKey && now > W.vaultUntil) { W.vaultKey = null; if ((U.route().parts[0]) === 'vault') render(); }
  }
  setInterval(tick, 5000);
  W.tick = tick;

  // ---------------------------------------------------------------- 发现（/发现）与回顾（/回顾）：两个独立的视图
  W.views.discover = () => {
    const list = items((x) => x.state === 'discovered').sort((a, b) => b.created - a.created);
    return { title: T('发现', 'Discover'), html: page(T('发现', 'Discover'), T('文章里提到、订阅源里出现、但你还没收藏的项目。它们不会自动进资料库；想把一篇文章里的项目全部收藏，用 /开源 加文章链接。', 'Repos mentioned in articles or feeds that you have not saved. They never enter the library on their own; to save every repo in an article, use /repo with its link.'),
      list.length ? `<button class="btn btn--sm" data-act="disc.all">${T('全部收藏', 'Save all')}</button>` : '', list.length ? `<div class="list">${list.map((x) => row(x, { extra: x.source ? `<span>${T('出自：', 'From: ')}${esc(x.source)}</span>` : '', actions: `<div class="inline"><button class="btn btn--sm btn--primary" data-act="disc.save" data-id="${x.id}">${T('收藏', 'Save')}</button><button class="btn btn--sm btn--ghost" data-act="disc.ignore" data-id="${x.id}">${T('忽略', 'Ignore')}</button></div>` })).join('')}</div>` : empty(T('发现库是空的', 'Nothing discovered'), T('存几篇技术文章，里面提到的项目会出现在这里。', 'Save a few technical articles; repos they mention show up here.')), 'page--narrow') };
  };
  on('disc.save', mut((it) => { it.state = 'saved'; it.created = Date.now(); }, () => T('已收藏', 'Saved')));
  on('disc.ignore', (el) => { const it = byId(el.dataset.id); S().items = S().items.filter((x) => x !== it); save(); render(); toast(T('已忽略', 'Ignored'), { undo: () => { S().items.push(it); save(); render(); } }); });
  on('disc.all', () => { items((x) => x.state === 'discovered').forEach((x) => { x.state = 'saved'; x.created = Date.now(); }); save(); render(); toast(T('已全部收藏', 'All saved')); });
  W.views.review = (r) => {
    const off = +(r.q.get('w') || 0), DAY = 864e5, end = Date.now() - off * 7 * DAY, start = end - 7 * DAY;
    const week = items((x) => live(x) && x.created > start && x.created <= end);
    const by = {}; week.forEach((x) => { const k = kindOf(x); by[k] = (by[k] || 0) + 1; });
    const tc = {}; week.forEach((x) => x.tags.forEach((t) => { tc[t.t] = (tc[t.t] || 0) + 1; }));
    const un = items((x) => live(x) && x.later && !x.later.done).slice(0, 5);
    const wt = new Set(Object.keys(tc));
    const old = items((x) => live(x) && x.created < start - 23 * DAY && x.tags.some((t) => wt.has(t.t))).slice(0, 5);
    const mini = (x, why) => `<div class="mini" data-act="open" data-id="${x.id}">${mark(kindOf(x), true)}<div>${esc(x.title)}<small>${esc(why)}</small></div></div>`;
    const d = (ts) => { const x = new Date(ts); return T(`${x.getMonth() + 1} 月 ${x.getDate()} 日`, `${x.getMonth() + 1}/${x.getDate()}`); };
    return { title: T('回顾', 'Review'), html: page(T('每周回顾', 'Weekly review'), `${d(start + DAY)} — ${d(end)}`, segs([[0, T('本周', 'This week')], [1, T('上周', 'Last week')], [2, T('两周前', '2 weeks ago')]], off, 'q.week'),
      `<div class="cols-2"><div class="stack"><section class="panel"><div class="panel__head"><h2 class="panel__title">${T('这一周存了什么', 'What you saved')}</h2><span class="num">${week.length}</span></div><div class="panel__body">${week.length ? `<div class="inline">${Object.keys(by).map((k) => `<span class="pill">${kindName(k)} ${by[k]}</span>`).join('')}</div><div class="inline" style="margin-top:10px">${Object.keys(tc).sort((a, b) => tc[b] - tc[a]).slice(0, 8).map((t) => `<button class="chip" data-act="nav" data-to="/library?tag=${encodeURIComponent(t)}">${esc(t)} <span class="num">${tc[t]}</span></button>`).join('')}</div>` : `<p class="muted">${T('这一周没有存东西。', 'Nothing saved this week.')}</p>`}</div><div class="panel__foot">${T('正式环境里这里还有模型写的一段小结；没有模型时只显示数字。', 'In production a model also writes a short summary here; without one, only the numbers show.')}</div></section>` +
      `<section class="panel"><div class="panel__head"><h2 class="panel__title">${T('很久以前存的，这周又用得上', 'Saved long ago, relevant again')}</h2></div><div class="panel__body">${old.map((x) => mini(x, T('和本周的内容同标签，存于 ', 'Shares a tag with this week; saved ') + U.ago(x.created))).join('') || `<p class="muted">${T('暂时没有。', 'None right now.')}</p>`}</div></section></div>` +
      `<div class="stack"><section class="panel"><div class="panel__head"><h2 class="panel__title">${T('还没看的待看', 'Still unread in Later')}</h2><a class="faint" href="#/later">${T('全部', 'All')}</a></div><div class="panel__body">${un.map((x) => mini(x, T('放入于 ', 'Added ') + U.ago(x.later.at))).join('') || `<p class="muted">${T('都看完了。', 'All caught up.')}</p>`}</div></section>` +
      `<section class="panel"><div class="panel__head"><h2 class="panel__title">${T('这一周的条目', 'This week\'s items')}</h2></div><div class="list list--flush" style="border-top:0">${week.slice(0, 6).map((x) => row(x)).join('') || `<div class="panel__body muted">${T('没有。', 'None.')}</div>`}</div></section></div></div>`) };
  };
  on('q.week', (el) => setQ('w', el.dataset.v === '0' ? '' : el.dataset.v));
  W.views.notfound = () => ({ title: T('没有这个页面', 'Not found'), html: `<div class="page">${empty(T('没有找到这个页面', 'Page not found'), `<a class="linkish" href="#/home">${T('回首页', 'Back to home')}</a>`)}</div>` });
})();
