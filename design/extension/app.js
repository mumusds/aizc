/* 知藏浏览器扩展原型：弹窗、页面上的命令栏、采集回执、选项页。
   为了能在普通网页里演示，这里画了一个假的浏览器窗口，里面是三个虚构的网页。
   收藏的内容写进与网页端原型相同的本机数据：在这里收藏之后，打开 ../web/ 就能看到。
   正式的扩展直接依赖 command-core、vault-crypto、ui 三个包，见 docs/15_FRONTEND_EXTENSION.md。 */
(function () {
  'use strict';
  const U = window.ZCUI, { $, $$, esc, T, icon, mark, pill, on, go, toast, dialog, confirmBox, field } = U;
  const db = U.store('zc-web-v21', window.ZC_SEED.web);
  const seedExt = () => ({ v: 21, connected: true, server: 'https://zhicang.example.com', user: 'lin', shortcutBar: 'Alt+Shift+K', shortcutSave: 'Alt+Shift+S', iconClick: 'popup', later: false, contextMenu: true, weak: 'encrypt', online: true, tab: 0, queue: [], receipts: [], locale: 'auto' });
  const ex = U.store('zc-ext-v21', seedExt), E = () => ex.state, D = () => db.load(), save = () => { ex.save(); };
  const X = window.EXT = { db, ex, popup: false, bar: false, picking: false, live: null, selection: '', menu: null };
  const WEB = '../web/index.html';
  const PAGES = [
    { kind: 'article', url: 'https://blog.example.dev/pgvector-semantic-search', site: 'example.dev', title: '用 pgvector 做语义检索：从建表到调优', titleEn: 'Semantic search with pgvector, from schema to tuning', desc: '比较 HNSW 与 IVFFlat，给出建表、建索引、查询的完整语句。',
      paras: ['向量索引主要有 HNSW 与 IVFFlat 两种。HNSW 查询快、召回高，代价是构建慢、占内存；IVFFlat 构建快，但要先有数据才能训练聚类中心。千万级以内优先用 HNSW。', '向量列的维度在建表时确定，之后不能改。索引方面，m 取 16、ef_construction 取 64 是稳妥的起点；这两个值在建索引时写定，改动需要重建。', '线上把 ef_search 从 40 调到 100 后，召回率从 0.91 升到 0.97，p95 延迟增加约 6 毫秒。'],
      images: [['img-hnsw', 'HNSW 分层示意图', 'HNSW layers'], ['img-recall', '召回率与 ef_search 的关系', 'Recall against ef_search']] },
    { kind: 'project', url: 'https://github.com/tidepool/queue-pg', site: 'github.com', title: 'tidepool/queue-pg', titleEn: 'tidepool/queue-pg', desc: '基于 PostgreSQL 的任务队列。',
      paras: ['queue-pg 把任务放在一张表里，用 SKIP LOCKED 领取，用租约防止重复执行。', '安装：go get github.com/tidepool/queue-pg。最小示例见 examples 目录。'], images: [] },
    { kind: 'article', url: 'https://members.example.com/post/8841', site: 'members.example.com', title: '会员专栏：把导入做成可以续传', titleEn: 'Members only: making imports resumable', desc: '登录后才能读的文章。', locked: true,
      paras: ['这是一篇登录后才看得到的文章。知藏的服务器没有你的登录状态，自己去抓只会拿到登录页；用扩展收藏时，交给服务器的是你此刻看到的页面内容。', '做法是给每个文件记一个内容哈希，提交前先比对；中断之后从没有登记过的那一个接着来。'], images: [['img-flow', '续传流程图', 'Resume flow']] },
  ];
  const page = () => PAGES[E().tab] || PAGES[0];
  const ptitle = (p) => (U.lang === 'en' ? p.titleEn : p.title);
  const anyItem = (url) => D().items.find((x) => x.url === url && x.state !== 'deleted');
  const savedItem = (url) => { const it = anyItem(url); return it && it.state !== 'discovered' ? it : null; };   // “发现”里的还不算收藏
  /** 收藏一条“发现”里已经有的项目：转成正式收藏。每次都重新读数据，别的标签页可能刚改过。 */
  const promote = (url) => { const it = anyItem(url); if (!it || it.state !== 'discovered') return null; Object.assign(it, { state: 'saved', created: Date.now(), via: 'extension', later: laterNow() }); db.save(); return it; };
  const keyText = (e) => [e.ctrlKey && 'Ctrl', e.metaKey && 'Cmd', e.altKey && 'Alt', e.shiftKey && 'Shift', /^[a-z0-9]$/i.test(e.key) ? e.key.toUpperCase() : /^Key[A-Z]$/.test(e.code) ? e.code.slice(3) : ''].filter(Boolean).join('+');

  // ---------------------------------------------------------------- 数据：写进与网页端相同的本机数据
  function addItem(o) { const s = D(); const it = Object.assign({ id: U.uid(), state: 'saved', proc: 'ready', tags: [], note: '', summary: '', lang: 'zh', policy: 'inherit', later: null, annotations: [], created: Date.now(), via: 'extension' }, o); s.items.unshift(it); db.save(); return it; }
  function receipt(o) { const r = Object.assign({ id: U.uid(), at: Date.now(), state: 'saving' }, o); E().receipts.unshift(r); E().receipts.length = Math.min(E().receipts.length, 8); save(); return r; }
  /** 一次提交：断网时进本地队列；联网时先显示“正在提交”，服务器确认后才显示“已存入”。 */
  function submit(kind, title, run) {
    if (!E().connected) { toast(T('还没有连接知藏，先去选项页连接', 'Not connected yet. Connect on the options page first'), { kind: 'warn' }); return go('/options'); }
    const r = receipt({ kind, title });
    if (!E().online) { r.state = 'queued'; E().queue.push({ id: r.id, kind, title, at: Date.now() }); X.pending[r.id] = run; save(); showCapture(); return r; }
    showCapture();
    setTimeout(() => { settle(r, run); }, 650);
    return r;
  }
  function settle(r, run) { try { const out = run() || {}; Object.assign(r, { state: out.dup ? 'dup' : 'ok', itemId: out.id || null, vault: !!out.vault, reminder: !!out.reminder, detail: out.detail || '' }); } catch (e) { r.state = 'fail'; r.detail = String(e.message || e); } save(); render(); }
  X.pending = {};
  function flush() { const q = E().queue.splice(0); q.forEach((j) => { const r = E().receipts.find((x) => x.id === j.id), run = X.pending[j.id]; if (r && run) { r.state = 'saving'; setTimeout(() => settle(r, run), 500); } else if (r) { r.state = 'fail'; r.detail = T('演示环境刷新后不保留排队的内容；正式的扩展会留在本地队列里续传', 'This demo drops queued content on reload; the real extension keeps it in its local queue and resumes'); } }); save(); render(); }
  const laterNow = () => (E().later ? { at: Date.now(), done: null } : null);
  function saveArticle(p) {
    submit(p.kind, ptitle(p), () => {
      const found = promote(p.url);
      if (found) return { id: found.id, detail: T('已存入。它原本在“发现”里', 'Saved. It was waiting in Discover') };
      const dup = savedItem(p.url);
      if (dup) { if (E().later && !dup.later) dup.later = laterNow(); dup.snapshot = Date.now(); db.save(); return { dup: true, id: dup.id, detail: T('已经收藏过，快照已更新', 'Already saved; snapshot updated') }; }
      const it = addItem({ type: p.kind === 'project' ? 'project' : 'article', title: p.title, url: p.url, domain: p.site, summary: p.desc, later: laterNow(), body: p.kind === 'project' ? undefined : p.paras.map((x) => ({ t: 'p', x })), stars: p.kind === 'project' ? 1206 : undefined, language: p.kind === 'project' ? 'Go' : undefined });
      return { id: it.id, detail: p.locked ? T('交给服务器的是你此刻看到的页面内容', 'The server received the page as you see it now') : T('已存入，正在后台整理', 'Saved; organizing in the background') };
    });
  }
  function saveLink(p) {
    submit('bookmark', ptitle(p), () => {
      const found = promote(p.url);
      if (found) return { id: found.id, detail: T('已存入。它原本在“发现”里', 'Saved. It was waiting in Discover') };
      const dup = savedItem(p.url);
      if (dup) return { dup: true, id: dup.id, detail: T('这个网址已经在知藏里', 'This link is already saved') };
      const it = addItem({ type: 'website', subtype: 'bookmark', title: p.title, url: p.url, domain: p.site, summary: p.desc, later: laterNow() });
      return { id: it.id, detail: T('只存了链接、标题、简介，不抓正文', 'Saved the link, title and description only') };
    });
  }
  function saveSelection(p, text) {
    if (!text) return toast(T('先在页面里选中一段文字', 'Select some text on the page first'), { kind: 'warn' });
    submit('snippet', text.slice(0, 60), () => { const it = addItem({ type: 'note', subtype: 'snippet', title: text.split('\n')[0].slice(0, 80), note: text.length > 80 ? text : '', url: p.url, domain: p.site, source: ptitle(p), policy: 'local_only' }); return { id: it.id, detail: T(`片段，出处 ${p.site}`, `Snippet from ${p.site}`) }; });
  }
  function saveImage(p, id) {
    const im = p.images.find((x) => x[0] === id); if (!im) return;
    submit('image', T(im[1], im[2]), () => { const it = addItem({ type: 'image', title: im[1], url: p.url, domain: p.site, source: ptitle(p), summary: T('演示环境不做文字识别。接入后这里是识别出的文字。', 'No OCR in this demo. With a backend, recognized text appears here.'), policy: 'local_only' }); return { id: it.id, detail: T(`图片，出处 ${p.site}`, `Image from ${p.site}`) }; });
  }
  // 保险箱：扩展只做“存入”方向的加密，只需要公钥。原型用 WebCrypto，与网页端原型同一格式。
  const subtle = window.crypto && window.crypto.subtle, b64 = (buf) => { const a = new Uint8Array(buf); let s = ''; for (let i = 0; i < a.length; i++) s += String.fromCharCode(a[i]); return btoa(s); }, unb64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
  async function seal(text) {
    const EC = { name: 'ECDH', namedCurve: 'P-256' }, AES = { name: 'AES-GCM', length: 256 };
    const pub = await subtle.importKey('spki', unb64(D().vault.keys.pub), EC, false, []), eph = await subtle.generateKey(EC, true, ['deriveKey']);
    const key = await subtle.deriveKey({ name: 'ECDH', public: pub }, eph.privateKey, AES, false, ['encrypt']), iv = crypto.getRandomValues(new Uint8Array(12));
    return { eph: b64(await subtle.exportKey('spki', eph.publicKey)), iv: b64(iv), ct: b64(await subtle.encrypt({ name: 'AES-GCM', iv }, key, new TextEncoder().encode(JSON.stringify({ v: 1, text })))) };
  }
  async function saveSecret(text, auto) {
    if (!D().vault.keys) { const v = await dialog({ title: T('保险箱还没有设置', 'The vault is not set up'), body: `<p class="muted">${T('先在知藏网页端设置主密码。之后扩展里存入密文不需要再输密码。这段内容没有保存。', 'Set a master password in the Zhicang web app first. After that, saving secrets from the extension needs no password. This text was not saved.')}</p>`, actions: [{ label: T('取消', 'Cancel'), value: '' }, { label: T('去设置', 'Open the vault'), value: 'go', kind: 'primary' }] }); if (v === 'go') location.href = WEB + '#/vault'; return; }
    const s = U.getCore().detectSecret(text), box = await seal(text);
    submit('secret', s.label || T('密文', 'Secret'), () => { D().vault.items.unshift(Object.assign(box, { id: U.uid(), label: s.label || T('密文', 'Secret'), kinds: s.kinds.length ? s.kinds : ['manual'], auto: !!auto, created: Date.now() })); db.save(); return { vault: true, detail: T('已在这台设备上加密，交给服务器的只有密文。查看要去网页端解锁', 'Encrypted on this device; the server gets ciphertext only. Unlock in the web app to view it') }; });
  }
  const URL_RE = /https?:\/\/[^\s<>"']+/g;
  function saveText(text, o) {
    const urls = Array.from(new Set((text.match(URL_RE) || []).map((u) => u.replace(/[。，；、,;)）】》>]+$/, '').replace(/\/$/, '')))), tags = Array.from(new Set((text.match(/(?<![\w/])#([^\s#]+)/g) || []).map((x) => x.slice(1)))).map((t) => ({ t }));
    const note = text.replace(URL_RE, ' ').replace(/(?<![\w/])#[^\s#]+/g, ' ').replace(/\s+/g, ' ').trim();
    if (!urls.length) return submit(o && o.memo ? 'memo' : 'snippet', text.slice(0, 60), () => { const it = addItem({ type: 'note', subtype: o && o.memo ? 'memo' : 'snippet', title: text.split('\n')[0].slice(0, 80), note: !(o && o.memo) && text.length > 80 ? text : '', tags, policy: 'local_only' }); return { id: it.id, detail: o && o.memo ? T('已记下', 'Jotted down') : T('已存为片段', 'Saved as a snippet') }; });
    urls.forEach((u) => { let h = '', pth = ''; try { const x = new URL(u); h = x.hostname.replace(/^www\./, ''); pth = x.pathname; } catch (e) { /* 留空 */ }
      const m = h === 'github.com' && /^\/([\w.-]+)\/([\w.-]+)/.exec(pth), type = m ? 'project' : pth === '' || pth === '/' ? 'website' : 'article', title = m ? `${m[1]}/${m[2]}` : u;
      submit(m ? 'project' : type === 'website' ? 'bookmark' : 'article', title, () => { const found = promote(u); if (found) return { id: found.id, detail: T('已存入。它原本在“发现”里', 'Saved. It was waiting in Discover') }; const dup = savedItem(u); if (dup) { if (note && !dup.note.includes(note)) dup.note = dup.note ? dup.note + '；' + note : note; db.save(); return { dup: true, id: dup.id, detail: T('已存在，已合并备注与标签', 'Already saved; note and tags merged') }; } const it = addItem({ type, subtype: type === 'website' ? 'bookmark' : undefined, title, url: u, domain: h, note, tags, later: o && o.later ? { at: Date.now(), done: null } : laterNow(), summary: T('演示环境没有后端，不会真的抓取。', 'This demo has no backend and does not fetch the page.') }); return { id: it.id, detail: o && o.later ? T('已存入，并放进待看', 'Saved and added to Later') : T('已存入，正在后台整理', 'Saved; organizing in the background') }; }); });
  }
  const textOf = (it) => [it.title, it.note, it.summary, (it.tags || []).map((x) => x.t).join(' '), it.url || ''].join(' ').toLowerCase();
  function search(q) { const terms = q.toLowerCase().split(/\s+/).filter(Boolean); return terms.length ? D().items.filter((it) => it.state === 'saved').map((it) => { const hay = textOf(it); return { it, score: terms.reduce((n, t) => n + (hay.includes(t) ? 1 + (it.title.toLowerCase().includes(t) ? 1 : 0) : 0), 0) }; }).filter((x) => x.score > 0).sort((a, b) => b.score - a.score || b.it.created - a.it.created).slice(0, 6).map((x) => x.it) : []; }
  /** 命令栏提交：与网页端同一套命令与自动识别。 */
  function command(p) {
    const c = p.command, rest = p.rest;
    if (c === 'search' || (!c && p.mode === 'search')) { X.live = { q: rest, list: search(rest) }; return render(); }
    if (c === 'ask' || (!c && p.mode === 'ask')) { location.href = WEB + '#/ask?q=' + encodeURIComponent(rest); return; }
    if (c === 'encrypt' || (!c && p.mode === 'secret')) { if (!rest) { location.href = WEB + '#/vault'; return; } return saveSecret(rest, !c); }
    if (c === 'remind') { if (!rest) { location.href = WEB + '#/reminders'; return; } const r = U.getCore().parseReminder(rest, U.isoLocal(Date.now())); if (!r || !r.content) return toast(r ? T('提醒要写内容：时间后面再写一句话', 'A reminder needs text after the time') : T('没看懂时间。先写时间，再写内容：明天下午三点 续域名', 'Could not read the time. Put it first: tomorrow 3pm renew domain'), { kind: 'warn' }); if (r.in_past) return toast(T('这个时间已经过去了', 'That time has already passed'), { kind: 'warn' }); return submit('reminder', r.content, () => { D().reminders.push({ id: U.uid(), content: r.content, at: new Date(r.remind_at).getTime(), state: 'scheduled', source: rest }); db.save(); return { reminder: true, detail: T('提醒时间 ', 'Reminder at ') + U.full(new Date(r.remind_at).getTime()) }; }); }
    if (c === 'memo') { if (!rest) { location.href = WEB + '#/memos'; return; } return saveText(rest, { memo: true }); }
    if (c === 'later') { if (!rest) { location.href = WEB + '#/later'; return; } return saveText(rest, { later: true }); }
    const NAV = { urls: '/links', top: '/projects', recent: '/library', discover: '/discover', review: '/review', import: '/import' };
    if (NAV[c]) { location.href = WEB + '#' + NAV[c]; return; }
    if (rest) saveText(rest); else toast(T('写点内容再回车', 'Type something first'));
  }

  // ---------------------------------------------------------------- 画面
  const sw = (onv, act, label) => `<span class="switch${onv ? ' is-on' : ''}" role="switch" aria-checked="${!!onv}" aria-label="${esc(label || '')}" tabindex="0" data-act="${act}"></span>`;
  const RS = { saving: ['正在提交', 'Sending', 'info'], ok: ['已存入', 'Saved', 'ok'], dup: ['已合并', 'Merged', ''], queued: ['已排队', 'Queued', 'warn'], fail: ['没有存入', 'Not saved', 'danger'] };
  const rcRow = (r) => `<div class="row">${r.kind === 'reminder' ? `<span class="mark mark--image">${T('提', 'R')}</span>` : mark(r.kind)}<div><div class="row__title">${esc(r.title)}</div><div class="row__sub">${esc(r.state === 'queued' ? T('现在连不上知藏。联网后自动提交，关掉弹窗也不会丢', 'Zhicang is unreachable. This is sent when you are back online, even if the popup is closed') : r.state === 'saving' ? T('等服务器确认', 'Waiting for the server to confirm') : r.detail || '')}</div></div><div class="row__meta">${pill(T(RS[r.state][0], RS[r.state][1]), RS[r.state][2], r.state === 'saving')}${r.itemId ? `<a class="linkish" href="${WEB}#/item/${r.itemId}">${T('打开', 'Open')}</a>` : r.vault ? `<a class="linkish" href="${WEB}#/vault">${T('保险箱', 'Vault')}</a>` : r.reminder ? `<a class="linkish" href="${WEB}#/reminders">${T('提醒', 'Reminders')}</a>` : ''}</div></div>`;
  function sitePage(p) {
    const fig = (im) => `<figure class="site__fig${X.picking ? ' is-pick' : ''}" data-act="pick" data-id="${im[0]}" tabindex="${X.picking ? 0 : -1}"><svg viewBox="0 0 320 120" role="img" aria-label="${esc(T(im[1], im[2]))}"><rect width="320" height="120" fill="none"/><path d="M20 96 C70 90 90 40 140 44 S230 78 300 22" fill="none" stroke="currentColor" stroke-width="2"/><g fill="currentColor"><circle cx="20" cy="96" r="3.5"/><circle cx="140" cy="44" r="3.5"/><circle cx="300" cy="22" r="3.5"/></g><path d="M20 108h280" stroke="currentColor" stroke-opacity=".3"/></svg><figcaption>${esc(T(im[1], im[2]))}</figcaption></figure>`;
    return `<article class="site" id="site"><div class="site__nav"><b>${esc(p.site)}</b>${p.locked ? `<span>${T('已登录：lin', 'Signed in as lin')}</span>` : `<span>${T('首页　归档　关于', 'Home　Archive　About')}</span>`}</div><h1>${esc(ptitle(p))}</h1>${p.kind === 'project' ? `<p class="site__meta">★ 1,206　Go　MIT</p>` : `<p class="site__meta">${T('2026 年 3 月 14 日　约 8 分钟', 'March 14, 2026　8 min read')}</p>`}` +
      p.paras.map((x, i) => `<p>${esc(x)}</p>${p.images[i] ? fig(p.images[i]) : ''}`).join('') + '</article>';
  }
  function popupHTML(p) {
    if (!E().connected) return `<div class="ext" id="popup" role="dialog" aria-label="${T('知藏扩展', 'Zhicang extension')}"><div class="ext__head"><span class="brand">藏</span><b>${T('知藏', 'Zhicang')}</b></div><div class="ext__body"><b>${T('先连接你的知藏', 'Connect your Zhicang first')}</b><p class="muted">${T('填上服务器地址与一枚访问令牌，之后才能收藏。', 'Enter your server address and an access token to start saving.')}</p><button class="btn btn--primary" data-act="nav" data-to="/options">${T('去连接', 'Connect')}</button></div></div>`;
    const it = savedItem(p.url), sel = X.selection;
    const A = [['article', p.kind === 'project' ? T('收藏项目', 'Save repo') : T('收藏文章', 'Save article'), p.kind === 'project' ? T('按开源项目处理', 'Handled as a repo') : T('正文、代码块、图片', 'Text, code blocks, images'), true], ['link', T('收藏网址', 'Save link'), T('只存链接与标题', 'Link and title only'), true], ['image', T('收藏图片', 'Save image'), p.images.length ? T(`这一页有 ${p.images.length} 张，点选一张`, `${p.images.length} on this page; pick one`) : T('这一页没有图片', 'No images on this page'), p.images.length > 0], ['selection', T('收藏选中内容', 'Save selection'), sel ? T(`已选中 ${sel.length} 个字`, `${sel.length} characters selected`) : T('先在页面里选中文字', 'Select text on the page first'), !!sel]];
    return `<div class="ext" id="popup" role="dialog" aria-label="${T('知藏扩展', 'Zhicang extension')}"><div class="ext__head"><span class="brand">藏</span><b>${T('知藏', 'Zhicang')}</b><span style="margin-left:auto" class="inline">${E().online ? pill(T('已连接', 'Connected'), 'ok') : pill(T('连不上，先排队', 'Offline, queueing'), 'warn')}<button class="btn btn--ghost btn--sm" data-act="nav" data-to="/options" aria-label="${T('选项', 'Options')}">${icon('gear')}</button></span></div>` +
      `<div class="ext__body"><div><div class="row__title">${esc(ptitle(p))}</div><div class="src" style="word-break:break-all">${esc(p.url)}</div><div class="row__foot" style="margin-top:6px">${it ? pill(T('已收藏', 'Saved'), 'ok') + `<span>${U.ago(it.created)}</span><a class="linkish" href="${WEB}#/item/${it.id}">${T('在知藏里打开', 'Open in Zhicang')}</a>` : `<span class="muted">${T('还没有收藏', 'Not saved yet')}</span>`}</div></div>` +
      `<div class="actions">${A.map(([k, l, s, okk]) => `<button class="action" data-act="act.${k}"${okk ? '' : ' aria-disabled="true"'}><b>${l}</b><small>${s}</small></button>`).join('')}</div>` +
      `<div class="setrow" style="padding:0;border:0"><div>${T('收藏时放进待看', 'Add to Later when saving')}</div><div>${sw(E().later, 'later.toggle', T('放进待看', 'Add to Later'))}</div></div>` +
      U.cmdbarHTML({ placeholder: T('粘贴片段，或输入 / 命令', 'Paste a snippet, or type /') }) + liveHTML() + '</div>' +
      `<div class="ext__foot"><span><kbd class="kbd">${esc(E().shortcutBar)}</kbd> ${T('在页面上打开命令栏', 'opens the command bar on the page')}</span>${E().queue.length ? `<button class="linkish" data-act="nav" data-to="/capture">${T(`${E().queue.length} 项排队`, `${E().queue.length} queued`)}</button>` : `<a class="linkish" href="${WEB}">${T('打开知藏', 'Open Zhicang')}</a>`}</div></div>`;
  }
  const liveHTML = () => (X.live ? `<div class="list" id="live">${X.live.list.map((it) => `<a class="row" href="${WEB}#/item/${it.id}">${mark(U.kindOf(it))}<div><div class="row__title">${it.type === 'project' ? `<span class="mono">${esc(it.title)}</span>` : esc(it.title)}</div>${it.summary ? `<div class="row__sub">${esc(it.summary)}</div>` : ''}</div></a>`).join('') || `<div class="row"><div class="muted">${T(`没有找到“${X.live.q}”。`, `Nothing found for “${X.live.q}”.`)}</div></div>`}<div class="row"><a class="linkish" href="${WEB}#/search?q=${encodeURIComponent(X.live.q)}">${T('在知藏里看全部结果', 'See all results in Zhicang')}</a></div></div>` : '<div id="live"></div>');
  const overlayHTML = () => `<div class="scrim" data-act="bar.close"><div class="overlay" data-stop><div class="stack">${U.cmdbarHTML({ hero: true })}${liveHTML()}<div class="spread overlay__foot"><span>${T('与网页端是同一个命令栏：存、搜、问、备忘、加密、提醒都可以', 'The same command bar as the web app: save, search, ask, memo, encrypt, remind')}</span><span><kbd class="kbd">Esc</kbd> ${T('关闭', 'close')}</span></div></div></div></div>`;
  const captureHTML = () => (E().receipts.length ? `<aside class="capture" aria-live="polite"><div class="capture__head"><b>${T('知藏', 'Zhicang')}</b><span class="inline">${E().queue.length ? `<button class="linkish" data-act="queue.flush">${T('立即重试', 'Retry now')}</button>` : ''}<button class="btn btn--ghost btn--sm" data-act="capture.clear" aria-label="${T('收起', 'Dismiss')}">${icon('x')}</button></span></div><div class="list">${E().receipts.slice(0, 4).map(rcRow).join('')}</div></aside>` : '');
  function browserHTML(open) {
    const p = page(), it = savedItem(p.url);
    return `<div class="browser"><div class="browser__tabs">${PAGES.map((x, i) => `<button class="browser__tab${i === E().tab ? ' is-on' : ''}" data-act="tab" data-i="${i}">${esc(ptitle(x))}</button>`).join('')}</div><div class="browser__bar"><span class="browser__dots"><i></i><i></i><i></i></span><span class="browser__url">${esc(p.url)}</span><button class="browser__ext${X.popup ? ' is-on' : ''}" data-act="popup.toggle" aria-label="${T('知藏扩展', 'Zhicang extension')}" aria-expanded="${X.popup}">藏${it ? '<i class="dot dot--ok"></i>' : ''}</button></div>` +
      `<div class="browser__page">${X.picking ? `<div class="banner"><span>${T('点一张图片收藏', 'Click an image to save it')}</span><span class="faint"><kbd class="kbd">Esc</kbd> ${T('取消', 'cancel')}</span></div>` : ''}<div class="browser__scroll">${sitePage(p)}</div>${X.popup ? popupHTML(p) : ''}${X.bar ? overlayHTML() : ''}${open === 'capture' || X.showCapture ? captureHTML() : ''}${X.menu ? ctxHTML() : ''}</div></div>`;
  }
  const ctxHTML = () => { const m = X.menu, rows = [['act.article', T('收藏这一页的文章', 'Save this page as an article')], ['act.link', T('收藏这个网址', 'Save this link')]].concat(m.sel ? [['act.selection', T('收藏选中的内容', 'Save the selection')]] : []).concat(m.img ? [['ctx.image', T('收藏这张图片', 'Save this image')]] : []); return `<div class="ctx" style="left:${m.x}px;top:${m.y}px" role="menu"><div class="ctx__head"><span class="brand">藏</span>${T('知藏', 'Zhicang')}</div>${rows.map(([a, l]) => `<button role="menuitem" data-act="${a}"${m.img ? ` data-id="${m.img}"` : ''}>${l}</button>`).join('')}</div>`; };
  const stage = (cur, inner, cap) => `<div class="stage-tabs"><div class="seg">${[['/popup', T('弹窗', 'Popup')], ['/overlay', T('页面上的命令栏', 'Command bar on the page')], ['/capture', T('采集回执', 'Capture receipts')], ['/options', T('选项', 'Options')]].map(([to, l]) => `<button aria-pressed="${to === cur}" data-act="nav" data-to="${to}">${l}</button>`).join('')}</div></div><div class="stage"><div class="stage__col">${inner}<div class="stage__cap">${cap}</div><div class="inline stage__cap"><span>${T('演示：断网', 'Demo: go offline')}</span>${sw(!E().online, 'online.toggle', T('断网', 'Offline'))}<span class="sep"></span><a class="linkish" href="${WEB}">${T('打开网页端', 'Open the web app')}</a><button class="linkish" data-act="lang">${U.lang === 'en' ? '中文' : 'English'}</button><button class="linkish" data-act="theme">${T('切换主题', 'Theme')}</button><button class="linkish" data-act="ext.reset">${T('重置演示', 'Reset demo')}</button></div></div></div>`;

  const views = {
    popup: () => ({ title: T('弹窗', 'Popup'), html: stage('/popup', browserHTML(), T('点工具栏右边的“藏”开关弹窗；在页面里选中文字、点右键，也能收藏。', 'Click 藏 in the toolbar to toggle the popup. Selecting text or right-clicking on the page also works.')) }),
    overlay: () => ({ title: T('页面上的命令栏', 'Command bar on the page'), html: stage('/overlay', browserHTML(), T(`在任意网页按 ${E().shortcutBar} 打开，Esc 关闭。它画在扩展自己的隔离容器里，网页的脚本读不到。`, `Press ${E().shortcutBar} on any page to open it and Esc to close. It renders in the extension's own isolated container, out of reach of the page's scripts.`)) }),
    capture: () => ({ title: T('采集回执', 'Capture receipts'), html: stage('/capture', browserHTML('capture'), T('每次收藏都在页面右下角给一条回执：服务器确认之后才写“已存入”；断网时先排队。', 'Each save leaves a receipt in the corner: “Saved” appears only after the server confirms; offline saves queue first.')) }),
    options: () => ({ title: T('选项', 'Options'), html: stage('/options', optionsHTML(), T('扩展的设置存在浏览器的扩展存储区里。', 'Extension settings live in the browser\'s extension storage.')) }),
  };
  function optionsHTML() {
    const e = E(), PERM = [['activeTab', T('只在你点击动作或按快捷键之后，读取当前这一个标签页', 'Reads the current tab only after you click an action or press the shortcut')], ['contextMenus', T('右键菜单里的四个收藏动作', 'The four save actions in the context menu')], ['storage', T('保存服务器地址、令牌、这些选项', 'Stores the server address, token and these options')], ['scripting', T('在你触发之后，向当前页面放入采集脚本与命令栏', 'Injects the capture script and command bar after you trigger it')]];
    const rec = (k) => (X.recording === k ? `<span class="pill pill--info">${T('按下新的组合键，Esc 取消', 'Press the new shortcut; Esc cancels')}</span>` : `<kbd class="kbd">${esc(e[k])}</kbd><button class="btn btn--sm" data-act="rec" data-k="${k}">${T('修改', 'Change')}</button>`);
    return `<div class="options stack"><section class="panel"><div class="panel__head"><h2 class="panel__title">${T('连接', 'Connection')}</h2>${e.connected ? pill(T('已连接', 'Connected'), 'ok') : pill(T('未连接', 'Not connected'))}</div><div class="panel__body">` +
      (e.connected ? `<dl class="kv"><dt>${T('服务器', 'Server')}</dt><dd class="mono">${esc(e.server)}</dd><dt>${T('账号', 'Account')}</dt><dd>${esc(e.user)}</dd><dt>${T('令牌权限', 'Token scopes')}</dt><dd>${['ingest:write', 'search:read', 'resource:read', 'vault:write'].map((s) => `<span class="tag mono">${s}</span>`).join(' ')}</dd></dl><div class="inline" style="margin-top:12px"><button class="btn btn--danger" data-act="disconnect">${T('断开连接', 'Disconnect')}</button><a class="linkish" href="${WEB}#/settings/tokens">${T('在知藏里管理令牌', 'Manage tokens in Zhicang')}</a></div>` :
        `<form class="stack" data-submit="connect">${field(T('服务器地址', 'Server address'), 'server', e.server, { mono: true, placeholder: 'https://zhicang.example.com' })}${field(T('访问令牌', 'Access token'), 'token', '', { type: 'password', help: T('在知藏的“设置 → 令牌与会话”里新建一枚，名字写“浏览器扩展”。', 'Create one in Zhicang under Settings → Tokens and sessions.') })}<div class="dialog__err" id="c-err"></div><div class="inline"><button class="btn btn--primary">${T('连接', 'Connect')}</button><button class="linkish" type="button" data-act="connect.demo">${T('填入演示令牌', 'Fill in a demo token')}</button></div></form>`) +
      `</div><div class="panel__foot">${T('令牌存在浏览器的扩展存储区里。那不是保险箱：别把这台浏览器借给不信任的人，丢了设备就去知藏里吊销令牌。', 'The token is kept in the browser\'s extension storage. That is not a vault: do not lend this browser to people you do not trust, and revoke the token in Zhicang if the device is lost.')}</div></section>` +
      `<section class="panel"><div class="panel__head"><h2 class="panel__title">${T('快捷键', 'Shortcuts')}</h2></div><div class="panel__body"><div class="setrow"><div><b>${T('在页面上打开命令栏', 'Open the command bar on the page')}</b></div><div class="inline">${rec('shortcutBar')}</div></div><div class="setrow"><div><b>${T('收藏当前页面', 'Save the current page')}</b></div><div class="inline">${rec('shortcutSave')}</div></div></div></section>` +
      `<section class="panel"><div class="panel__head"><h2 class="panel__title">${T('收藏', 'Saving')}</h2></div><div class="panel__body"><div class="setrow"><div><b>${T('点工具栏图标时', 'When the toolbar icon is clicked')}</b></div><div class="seg">${[['popup', T('打开弹窗', 'Open the popup')], ['save', T('直接收藏文章', 'Save the article at once')]].map(([v, l]) => `<button aria-pressed="${e.iconClick === v}" data-act="opt" data-k="iconClick" data-v="${v}">${l}</button>`).join('')}</div></div>` +
      `<div class="setrow"><div><b>${T('收藏时放进待看', 'Add to Later when saving')}</b><small>${T('只是打上“待看”。想定时间提醒自己，用 /提醒。', 'Only marks it To read. To be reminded at a set time, use /remind.')}</small></div><div>${sw(e.later, 'later.toggle')}</div></div><div class="setrow"><div><b>${T('右键菜单', 'Context menu')}</b></div><div>${sw(e.contextMenu, 'ctx.toggle')}</div></div>` +
      `<div class="setrow"><div><b>${T('像密码但拿不准的内容', 'Text that might be a password')}</b><small>${T('明显的密钥、连接串总是加密。', 'Obvious keys and connection strings are always encrypted.')}</small></div><div class="seg">${[['encrypt', T('直接加密', 'Encrypt')], ['ask', T('先问我', 'Ask me')]].map(([v, l]) => `<button aria-pressed="${e.weak === v}" data-act="opt" data-k="weak" data-v="${v}">${l}</button>`).join('')}</div></div>` +
      `<div class="setrow"><div><b>${T('语言', 'Language')}</b></div><div class="seg">${[['zh', '中文'], ['en', 'English']].map(([v, l]) => `<button aria-pressed="${U.lang === v}" data-act="setlang" data-v="${v}">${l}</button>`).join('')}</div></div></div></section>` +
      `<section class="panel"><div class="panel__head"><h2 class="panel__title">${T('权限', 'Permissions')}</h2></div><div class="table-wrap"><table class="table"><tbody>${PERM.map(([k, d]) => `<tr><td class="mono">${k}</td><td>${d}</td></tr>`).join('')}<tr><td class="mono">${esc(e.connected ? e.server.replace(/^https?:\/\//, '') : T('知藏服务器', 'Zhicang server'))}</td><td>${T('只与你填写的这个地址通信', 'Talks only to the address you entered')}</td></tr></tbody></table></div><div class="panel__foot">${T('不申请“读取所有网站”“浏览历史”“Cookie”。不上传 Cookie、表单里填的内容、其他标签页。', 'It never asks for “all sites”, history or cookies, and never uploads cookies, form values or other tabs.')}</div></section>` +
      `<section class="panel"><div class="panel__head"><h2 class="panel__title">${T('本地队列', 'Local queue')}</h2><span class="num muted">${e.queue.length}</span></div><div class="panel__body">${e.queue.length ? `<div class="list">${e.queue.map((j) => `<div class="row">${mark(j.kind === 'reminder' ? 'memo' : j.kind)}<div><div class="row__title">${esc(j.title)}</div><div class="row__sub">${U.ago(j.at)}</div></div></div>`).join('')}</div><div class="inline" style="margin-top:12px"><button class="btn" data-act="queue.flush">${T('立即重试', 'Retry now')}</button><button class="btn btn--danger" data-act="queue.clear">${T('清空队列', 'Clear the queue')}</button></div>` : `<span class="muted">${T('没有等待提交的内容。断网时收藏的东西会先放在这里。', 'Nothing is waiting. Things saved while offline wait here.')}</span>`}</div></section></div>`;
  }

  function render() {
    const r = U.route(), name = views[r.parts[0]] ? r.parts[0] : 'popup', out = views[name]();
    document.title = `${out.title} · ${T('知藏浏览器扩展', 'Zhicang extension')}`;
    const keep = $('.cmd__input'), val = keep ? keep.value : '', focused = keep && document.activeElement === keep;
    document.body.innerHTML = out.html;
    const bar = $('.cmd');
    if (bar) { const m = U.mountCmd(bar, { idle: 'search', weak: () => E().weak, value: val, onSubmit: command, onLive: (q) => { const had = !!X.live; X.live = q ? { q, list: search(q) } : null; if (X.live || had) { const box = $('#live'); if (box) box.outerHTML = liveHTML(); } }, onEscape: () => { if (X.bar) { X.bar = false; X.live = null; render(); } } }); if (X.bar || focused) m.focus(); }
  }
  X.render = render;
  function showCapture() { X.showCapture = true; render(); clearTimeout(X.capTimer); X.capTimer = setTimeout(() => { if (U.route().parts[0] !== 'capture') { X.showCapture = false; if (!$('.scrim-dialog')) render(); } }, 6000); }
  function enter() { const n = U.route().parts[0] || 'popup'; X.popup = n === 'popup'; X.bar = n === 'overlay'; X.picking = false; X.menu = null; X.live = null; X.recording = null; if (n === 'capture' && !E().receipts.length) demoReceipts(); render(); }
  function demoReceipts() { const s = D(), a = s.items.find((x) => x.type === 'article'), now = Date.now(); E().receipts = [{ id: U.uid(), kind: 'article', title: a ? a.title : 'article', state: 'ok', itemId: a && a.id, detail: T('已存入，正在后台整理', 'Saved; organizing in the background'), at: now - 4e3 }, { id: U.uid(), kind: 'project', title: 'kestrel-ai/agentkit', state: 'dup', itemId: (s.items.find((x) => x.title === 'kestrel-ai/agentkit') || {}).id, detail: T('已存在，已合并备注与标签', 'Already saved; note and tags merged'), at: now - 60e3 }, { id: U.uid(), kind: 'secret', title: T('公司 VPN', 'Office VPN'), state: 'ok', vault: true, detail: T('已在这台设备上加密，交给服务器的只有密文', 'Encrypted on this device; the server gets ciphertext only'), at: now - 5 * 60e3 }]; save(); }
  window.addEventListener('hashchange', enter);

  // ---------------------------------------------------------------- 交互
  on('nav', (el) => go(el.dataset.to));
  on('lang', () => { U.setLang(U.lang === 'en' ? 'zh' : 'en'); render(); });
  on('setlang', (el) => { U.setLang(el.dataset.v); render(); });
  on('tab', (el) => { E().tab = +el.dataset.i; X.selection = ''; X.live = null; save(); render(); });
  on('popup.toggle', () => { if (E().iconClick === 'save' && E().connected && !X.popup) return saveArticle(page()); X.popup = !X.popup; X.bar = false; render(); });
  on('bar.close', (el, e) => { if (e && e.target.closest('[data-stop]')) return; X.bar = false; X.live = null; render(); });
  on('later.toggle', () => { E().later = !E().later; save(); render(); });
  on('ctx.toggle', () => { E().contextMenu = !E().contextMenu; save(); render(); });
  on('opt', (el) => { E()[el.dataset.k] = el.dataset.v; save(); render(); });
  on('online.toggle', () => { E().online = !E().online; save(); if (E().online && E().queue.length) { toast(T('网络恢复，正在提交排队的内容', 'Back online; sending queued items')); showCapture(); flush(); } else render(); });
  on('act.article', () => { X.menu = null; saveArticle(page()); });
  on('act.link', () => { X.menu = null; saveLink(page()); });
  on('act.selection', () => { const t = (X.menu && X.menu.sel) || X.selection; X.menu = null; saveSelection(page(), t); });
  on('act.image', () => { if (!page().images.length) return toast(T('这一页没有图片', 'No images on this page'), { kind: 'warn' }); X.picking = true; X.popup = false; render(); });
  on('pick', (el) => { if (!X.picking) return; X.picking = false; saveImage(page(), el.dataset.id); });
  on('ctx.image', (el) => { X.menu = null; saveImage(page(), el.dataset.id); });
  on('capture.clear', () => { E().receipts = []; X.showCapture = false; save(); render(); });
  on('queue.flush', () => { if (!E().online) return toast(T('现在还连不上知藏，联网后会自动提交', 'Still offline; these are sent automatically once you are back'), { kind: 'warn' }); flush(); });
  on('queue.clear', async () => { if (!(await confirmBox(T('清空队列', 'Clear the queue'), T('排队的内容还没有交给知藏，清空后就没有了。', 'Queued items have not reached Zhicang yet; clearing discards them.'), T('清空', 'Clear'), true))) return; const ids = new Set(E().queue.map((j) => j.id)); E().queue = []; E().receipts = E().receipts.filter((r) => !ids.has(r.id)); save(); render(); });
  on('rec', (el) => { X.recording = el.dataset.k; render(); });
  on('disconnect', async () => { if (!(await confirmBox(T('断开连接', 'Disconnect'), T('会删除这台浏览器里保存的令牌。知藏里的内容不受影响。', 'This deletes the token stored in this browser. Nothing in Zhicang changes.'), T('断开', 'Disconnect'), true))) return; E().connected = false; save(); render(); });
  on('connect.demo', () => { const f = $('[data-submit=connect]'); f.token.value = 'zct_' + Array.from(crypto.getRandomValues(new Uint8Array(20)), (b) => b.toString(16).padStart(2, '0')).join(''); });
  on('ext.reset', () => { ex.reset(); X.showCapture = false; toast(T('扩展的演示数据已重置', 'Extension demo data reset')); enter(); });
  document.addEventListener('submit', (e) => { const f = e.target.closest('[data-submit=connect]'); if (!f) return; e.preventDefault(); const server = f.server.value.trim().replace(/\/$/, ''), token = f.token.value.trim(), err = $('#c-err');
    if (!/^https:\/\/[^\s/]+(\.[^\s/]+)+(:\d+)?$/.test(server)) { err.textContent = T('地址要以 https:// 开头，只写到域名', 'Use an https:// address, up to the domain'); return; }
    if (!/^zct_[A-Za-z0-9]{20,}$/.test(token)) { err.textContent = T('这不像知藏的访问令牌（以 zct_ 开头）', 'That does not look like a Zhicang token (it starts with zct_)'); return; }
    Object.assign(E(), { server, connected: true }); save(); render(); toast(T('已连接', 'Connected')); });
  document.addEventListener('selectionchange', () => { const s = window.getSelection(), site = $('#site'); const t = s && site && s.rangeCount && site.contains(s.anchorNode) ? String(s).trim() : null; if (t !== null && t !== X.selection) { X.selection = t; const b = $('[data-act="act.selection"]'); if (b) { b.toggleAttribute('aria-disabled', !t); b.querySelector('small').textContent = t ? T(`已选中 ${t.length} 个字`, `${t.length} characters selected`) : T('先在页面里选中文字', 'Select text on the page first'); } } });
  document.addEventListener('contextmenu', (e) => { const site = e.target.closest('#site'); if (!site || !E().contextMenu || !E().connected) return; e.preventDefault(); const box = $('.browser__page').getBoundingClientRect(), fig = e.target.closest('.site__fig'); X.menu = { x: Math.min(e.clientX - box.left, box.width - 240), y: e.clientY - box.top, sel: X.selection, img: fig ? fig.dataset.id : null }; X.popup = false; render(); });
  document.addEventListener('click', (e) => { if (X.menu && !e.target.closest('.ctx')) { X.menu = null; render(); } }, true);
  document.addEventListener('keydown', (e) => {
    if (X.recording) { e.preventDefault(); if (e.key === 'Escape') { X.recording = null; return render(); } const k = keyText(e); if (!/\+[A-Z0-9]$/.test(k)) return; const other = X.recording === 'shortcutBar' ? 'shortcutSave' : 'shortcutBar'; if (E()[other] === k) { toast(T('这个组合键已经用在另一个动作上', 'That shortcut is already used by the other action'), { kind: 'warn' }); return; } E()[X.recording] = k; X.recording = null; save(); render(); return toast(T('快捷键已修改', 'Shortcut changed')); }
    if (e.key === 'Escape') { if (X.picking) { X.picking = false; return render(); } if (X.menu) { X.menu = null; return render(); } if (X.popup && U.route().parts[0] !== 'popup' && !$('.scrim-dialog')) { X.popup = false; return render(); } return; }
    if (U.route().parts[0] === 'options' || $('.scrim-dialog')) return;
    const k = keyText(e);
    if (k === E().shortcutBar) { e.preventDefault(); X.bar = !X.bar; X.popup = false; X.live = null; return render(); }
    if (k === E().shortcutSave) { e.preventDefault(); saveArticle(page()); }
  });
  window.addEventListener('storage', (e) => { if (e.key === 'zc-web-v21' && !$('.scrim-dialog') && document.activeElement.tagName !== 'TEXTAREA') render(); });

  if (!location.hash) location.replace('#/popup'); else enter();
  window.ZC_READY = true;
})();
