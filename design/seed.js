/* 原型的演示数据。全部是虚构的：人名、仓库、域名、数字都不对应真实对象。时间相对当前时刻生成。 */
(function (root) {
  'use strict';
  const H = 3600e3, D = 24 * H;
  const t = (ms) => Date.now() - ms;
  const tg = (user, ai) => (user || []).map((x) => ({ t: x })).concat((ai || []).map((x) => ({ t: x, ai: true })));
  let n = 0;
  const id = (p) => `${p}${String(++n).padStart(3, '0')}`;
  const item = (o) => Object.assign({ id: id('r'), state: 'saved', proc: 'ready', tags: [], note: '', summary: '', lang: 'zh', policy: 'inherit', later: null, annotations: [] }, o);

  const BODY_PG = [
    { t: 'h2', x: '一、为什么选 HNSW' }, { t: 'p', x: '向量索引主要有 HNSW 与 IVFFlat 两种。HNSW 查询快、召回高，代价是构建慢、占内存；IVFFlat 构建快，但要先有数据才能训练聚类中心。千万级以内优先用 HNSW。' },
    { t: 'h2', x: '二、建表与建索引' }, { t: 'p', x: '向量列的维度在建表时确定，之后不能改。本文用 1024 维。索引方面，m 取 16、ef_construction 取 64 是稳妥的起点；这两个值在建索引时写定，改动需要重建。' },
    { t: 'code', lang: 'sql', x: 'CREATE EXTENSION IF NOT EXISTS vector;\nCREATE TABLE items (\n  id bigserial PRIMARY KEY,\n  embedding vector(1024)\n);\n-- m 与 ef_construction 在建索引时确定\nCREATE INDEX ON items USING hnsw (embedding vector_cosine_ops)\n  WITH (m = 16, ef_construction = 64);' },
    { t: 'p', x: '注意 vector_cosine_ops 要和查询时用的距离运算符一致，否则计划器不会走索引。' },
    { t: 'h2', x: '三、查询' }, { t: 'p', x: '查询时的 ef_search 可以按事务设置，不影响其他会话：' },
    { t: 'code', lang: 'python', x: 'def search(conn, vec, k=5):\n    with conn.cursor() as cur:\n        cur.execute("SET LOCAL hnsw.ef_search = 100")\n        cur.execute("SELECT id FROM items ORDER BY embedding <=> %s LIMIT %s", (vec, k))\n        return [r[0] for r in cur.fetchall()]' },
    { t: 'h2', x: '四、调优记录' }, { t: 'p', x: '线上把 ef_search 从 40 调到 100 后，召回率从 0.91 升到 0.97，p95 延迟增加约 6 毫秒。索引建完记得 ANALYZE。' },
  ];
  const BODY_QUEUE = [
    { t: 'h2', x: 'Why a queue in the database' }, { t: 'p', x: 'For a small team, one fewer moving part matters more than raw throughput. A jobs table with SKIP LOCKED gives you transactional enqueue for free.' },
    { t: 'code', lang: 'sql', x: 'WITH next AS (\n  SELECT id FROM jobs\n  WHERE state = \'queued\' AND next_run_at <= now()\n  ORDER BY priority DESC, created_at\n  FOR UPDATE SKIP LOCKED\n  LIMIT 1\n)\nUPDATE jobs j SET state = \'running\', lease_token = gen_random_uuid()\nFROM next WHERE j.id = next.id\nRETURNING j.id;' },
    { t: 'p', x: 'Leases with a token make late writes from a crashed worker harmless: the update simply matches zero rows.' },
  ];

  function web() {
    n = 0;
    const items = [
      item({ type: 'project', title: 'kestrel-ai/agentkit', url: 'https://github.com/kestrel-ai/agentkit', domain: 'github.com', note: 'ai 编程', summary: '一个轻量的代理编排框架，用图描述工具调用流程。', tags: tg(['ai', '编程'], ['agent', 'python']), created: t(2 * 60e3), stars: 12480, language: 'Python', license: 'Apache-2.0', pushed: t(3 * H), trend: 312, samples: [38, 40, 43, 45, 48, 50, 55, 58, 63, 70, 74, 79, 86, 100], body: [{ t: 'h2', x: 'README' }, { t: 'p', x: 'agentkit 用一张有向图描述代理的工具调用流程：节点是工具，边是数据。运行时负责重试、超时与并发。' }, { t: 'code', lang: 'bash', x: 'pip install agentkit\nagentkit run examples/research.yaml' }, { t: 'p', x: '设计目标是“看得懂、改得动”：核心不到两千行，没有隐藏的全局状态。' }] }),
      item({ type: 'article', title: '用 pgvector 做语义检索：从建表到调优', url: 'https://blog.example.dev/pgvector-semantic-search', domain: 'blog.example.dev', summary: '作者比较了 HNSW 与 IVFFlat 两种索引，给出建表、建索引、查询的完整语句，并记录了把 ef_search 从 40 调到 100 的效果。结论：千万级以内优先用 HNSW。', tags: tg([], ['数据库', '向量检索']), created: t(5 * 60e3), published: '2026-03-14', minutes: 8, body: BODY_PG, later: { at: t(4 * 60e3), done: null }, annotations: [{ id: 'a1', quote: 'm 取 16、ef_construction 取 64 是稳妥的起点', text: '线上用的就是这组，够用。', at: t(3 * 60e3) }] }),
      item({ type: 'note', subtype: 'memo', title: '周会想到的：导入时先做去重，再排队抓取。不然重复的文章会抓两遍。', tags: tg(['想法']), created: t(1 * H), policy: 'local_only' }),
      item({ type: 'document', title: '2026 年度技术规划（初稿）.docx', summary: '共 14 页，已转成清洁正文。只由内网模型处理。', tags: tg([], ['规划']), created: t(1 * D), policy: 'local_only', body: [{ t: 'h2', x: '一、目标' }, { t: 'p', x: '明年把检索延迟压到 100 毫秒以内，并把导入链路改成可断点续传。' }, { t: 'h2', x: '二、里程碑' }, { t: 'p', x: '第一季度完成向量索引迁移；第二季度上线连接器；下半年做多语言检索评测。' }] }),
      item({ type: 'website', subtype: 'bookmark', title: 'Regex 测试器', url: 'https://regex.example.com', domain: 'regex.example.com', tags: tg(['工具']), created: t(1 * D + 2 * H), summary: '在线测试正则表达式。' }),
      item({ type: 'article', title: 'Designing Data-Intensive Workflows', url: 'https://eng.example.com/workflows', domain: 'eng.example.com', summary: 'A walkthrough of idempotent job queues built on SKIP LOCKED.', tags: tg(['队列'], ['postgres']), lang: 'en', created: t(1 * D + 5 * H), minutes: 12, body: BODY_QUEUE, later: { at: t(1 * D), done: null } }),
      item({ type: 'image', title: '架构白板照片', summary: '识别出的文字：入口网关、任务队列、嵌入服务、对象存储、出口代理。', tags: tg(['架构']), created: t(3 * D), policy: 'local_only' }),
      item({ type: 'website', subtype: 'video', title: 'PostgreSQL 18 新特性速览', url: 'https://video.example.com/watch/pg18', domain: 'video.example.com', summary: '只保存了链接、标题、简介。', tags: tg([], ['postgres']), created: t(4 * D), later: { at: t(4 * D), done: null } }),
      item({ type: 'note', subtype: 'snippet', title: 'SELECT … FOR UPDATE SKIP LOCKED 的领取语句', note: '来自 eng.example.com', tags: tg(['sql', '队列']), created: t(4 * D + H), policy: 'local_only' }),
      item({ type: 'project', title: 'lumen-db/lumen', url: 'https://github.com/lumen-db/lumen', domain: 'github.com', summary: '嵌入式向量数据库，单文件存储，支持 HNSW 与标量过滤。', tags: tg(['数据库'], ['rust']), created: t(5 * D), stars: 8932, language: 'Rust', license: 'MIT', pushed: t(1 * D), trend: 127, samples: [60, 62, 65, 70, 74, 80, 88, 100], later: { at: t(3 * D), done: null } }),
      item({ type: 'project', title: 'paperhouse/markdown-ast', url: 'https://github.com/paperhouse/markdown-ast', domain: 'github.com', summary: '把 Markdown 解析成稳定的语法树。', tags: tg(['前端'], ['typescript']), created: t(9 * D), stars: 6104, language: 'TypeScript', license: 'MIT', pushed: t(5 * D), trend: 18, samples: [90, 92, 95, 97, 100] }),
      item({ type: 'project', title: 'northwind/rag-starter', url: 'https://github.com/northwind/rag-starter', domain: 'github.com', summary: 'RAG 的最小可运行模板。', tags: tg(['ai'], ['rag']), created: t(12 * D), stars: 4377, language: 'Python', license: 'MIT', pushed: t(14 * D), trend: null, samples: [100] }),
      item({ type: 'project', title: 'example-user/tiny-agent', url: 'https://github.com/example-user/tiny-agent', domain: 'github.com', summary: '两百行实现的教学用代理。', tags: tg(['ai']), created: t(20 * D), stars: null, language: 'Python', license: null, pushed: null, trend: null, samples: [] }),
      item({ type: 'project', state: 'discovered', title: 'tidepool/queue-pg', url: 'https://github.com/tidepool/queue-pg', domain: 'github.com', summary: '基于 PostgreSQL 的任务队列。', created: t(1 * D + 5 * H), stars: 1206, language: 'Go', license: 'MIT', pushed: t(90 * D), trend: -3, samples: [100, 100, 99], source: 'Designing Data-Intensive Workflows' }),
      item({ type: 'project', state: 'discovered', title: 'example-org/ann-bench', url: 'https://github.com/example-org/ann-bench', domain: 'github.com', summary: '向量检索的基准测试。', created: t(5 * 60e3), stars: 2051, language: 'Go', license: 'Apache-2.0', pushed: t(30 * D), trend: 9, samples: [96, 98, 100], source: '用 pgvector 做语义检索：从建表到调优' }),
      item({ type: 'website', subtype: 'bookmark', title: 'PostgreSQL 文档：索引类型', url: 'https://docs.example.org/pg/indexes', domain: 'docs.example.org', tags: tg(['数据库']), created: t(6 * D) }),
      item({ type: 'website', subtype: 'bookmark', title: 'Compose 文件参考', url: 'https://docs.example.org/compose/file', domain: 'docs.example.org', tags: tg(['运维']), created: t(7 * D) }),
      item({ type: 'website', subtype: 'bookmark', title: 'JSON 格式化', url: 'https://tools.example.net/json', domain: 'tools.example.net', tags: tg(['工具']), created: t(8 * D) }),
      item({ type: 'document', title: 'pgvector 笔记.md', summary: '线上 ef_search 40 → 100，召回 0.91 → 0.97，p95 +6ms。', tags: tg(['数据库', '向量检索']), created: t(60 * D), policy: 'local_only', source: 'Obsidian', body: [{ t: 'p', x: '和 RAG 方案对比一起看。线上 ef_search 40 → 100，召回 0.91 → 0.97，p95 +6ms。' }, { t: 'code', lang: 'sql', x: 'SET LOCAL hnsw.ef_search = 100;' }] }),
      item({ type: 'article', title: '向量检索的召回率怎么测', url: 'https://blog.example.dev/recall', domain: 'blog.example.dev', summary: '用精确最近邻作基准，按查询集统计 recall@k。', tags: tg([], ['向量检索']), created: t(420 * D), minutes: 6, body: [{ t: 'p', x: '召回率的定义是：近似检索返回的前 k 个结果里，有多少在精确最近邻的前 k 个之中。' }], later: { at: t(30 * D), done: t(20 * D) } }),
      item({ type: 'note', subtype: 'memo', title: '给老张推荐 lumen 那个库。', created: t(1 * D + 3 * H), policy: 'local_only' }),
      item({ type: 'note', subtype: 'memo', title: '书：《数据密集型应用系统设计》第 7 章讲事务，回头重读。', tags: tg(['读书']), created: t(1 * D + 11 * H), policy: 'local_only' }),
      item({ type: 'note', subtype: 'memo', title: '买：Type-C 转接头、标签纸。', created: t(3 * D + 2 * H), policy: 'local_only' }),
      item({ type: 'article', state: 'archived', title: '2024 年前端框架回顾', url: 'https://weekly.example.io/2024-frontend', domain: 'weekly.example.io', summary: '已归档。', tags: tg(['前端']), created: t(300 * D), minutes: 9 }),
    ];
    const at = (days, h, m) => { const d = new Date(Date.now() + days * D); d.setHours(h, m, 0, 0); return d.getTime(); };
    return {
      v: 21, session: { user: 'lin', name: 'Lin' }, items,
      reminders: [
        { id: id('m'), content: '给域名续费', at: at(0, 23, 30), state: 'scheduled', source: '今晚 11点半 给域名续费' },
        { id: id('m'), content: '续域名', at: at(1, 9, 0), state: 'scheduled', source: '明天 续域名' },
        { id: id('m'), content: '和设计对一下首页', at: at(1, 15, 0), state: 'scheduled', source: '明天下午三点 和设计对一下首页' },
        { id: id('m'), content: '看这个项目 https://github.com/kestrel-ai/agentkit', at: at(4, 9, 0), state: 'scheduled', source: '周五 看这个项目 https://github.com/kestrel-ai/agentkit' },
        { id: id('m'), content: '备份笔记本', at: at(-1, 18, 0), state: 'sent', source: '昨天 18:00 备份笔记本' },
        { id: id('m'), content: '交报销单', at: at(-3, 10, 0), state: 'done', source: '10:00 交报销单' },
      ],
      notifications: [{ id: id('n'), title: '提醒：备份笔记本', body: '原定昨天 18:00', at: at(-1, 18, 0), read: false }, { id: id('n'), title: '导入完成：我的仓库', body: '1,243 个文件，成功 1,231，跳过 12', at: t(2 * D), read: true }],
      vault: { keys: null, items: [], seeded: false },
      vaultSeed: [['账号 zhangsan 密码 Qw7#pLz2 公司 VPN', true], ['github.com 的令牌 token: ghp_exampleExampleExample0000000000000', true], ['postgres://app:S3cure-pw@db.internal:5432/vectors 向量库测试环境', true], ['root Abc@12345 云主机 新加坡', true], ['路由器后台 admin 密码 home-router-88', false]],
      prefs: { theme: 'system', tz: 'Asia/Shanghai', shortEnter: 'search', weak: 'encrypt', fontSize: 17, density: 'comfortable', remoteOn: true, aiOn: true, budget: 2, spent: 0.42, spentUnknown: false, spentUnbounded: false, policy: { project: 'remote_allowed', article: 'remote_allowed', website: 'remote_allowed', document: 'local_only', note: 'local_only', image: 'local_only' } },
      providers: [{ id: 'p1', name: '本机嵌入', location: 'host', role: 'embedding', model: 'Qwen3-Embedding-0.6B', url: 'http://127.0.0.1:8081/v1', type: 'local_tei', enabled: true, ok: true }, { id: 'p2', name: '本机重排', location: 'host', role: 'rerank', model: 'bge-reranker-v2-m3', url: 'http://127.0.0.1:8082/v1', type: 'local_tei', enabled: true, ok: true }, { id: 'p3', name: '云端模型', location: 'remote', role: 'generation', model: 'example-large', url: 'https://api.example.com/v1', type: 'openai_compatible', enabled: true, ok: true, checked: t(2 * 3600e3), key: true, inPrice: 0.5, outPrice: 1.5 }, { id: 'p4', name: '家里的服务器', location: 'connector', role: 'generation', model: 'qwen2.5:14b', connector: 'c1', enabled: true, ok: true }, { id: 'p5', name: '旧的本机生成', location: 'host', role: 'generation', model: 'qwen2:1.5b', url: 'http://127.0.0.1:11434/v1', type: 'ollama', enabled: false, ok: null }],
      hostModels: [{ role: 'embedding', model: 'Qwen3-Embedding-0.6B', url: 'http://127.0.0.1:8081/v1', type: 'local_tei' }, { role: 'rerank', model: 'bge-reranker-v2-m3', url: 'http://127.0.0.1:8082/v1', type: 'local_tei' }, { role: 'generation', model: 'qwen2.5:3b', url: 'http://127.0.0.1:11434/v1', type: 'ollama' }],
      aiRev: 1,
      routing: { public: 'p3', private: 'p4', embedding: 'p1', rerank: 'p2' },
      connectors: [{ id: 'c1', name: '家里的服务器', online: true, model: 'qwen2.5:14b', seen: t(12e3), version: '2.1.0', state: 'active' }],
      channels: [{ id: 'ch1', kind: 'webhook', name: '飞书机器人', target: 'open.feishu.cn', enabled: true }, { id: 'ch2', kind: 'email', name: '邮箱', target: 'l***@example.com', enabled: false }],
      rules: [{ id: 'ru1', name: 'GitHub 自动加标签', cond: 'domain', value: 'github.com', action: 'add_tag', arg: '开源', enabled: true }],
      feeds: [{ id: 'f1', url: 'https://blog.example.dev/feed.xml', title: 'example.dev 博客', target: 'discovered', state: 'active', fetched: t(2 * H) }],
      tokens: [{ id: 'tk1', name: '浏览器扩展', scopes: ['ingest:write', 'search:read', 'resource:read', 'vault:write'], created: t(20 * D), expires: Date.now() + 40 * D }, { id: 'tk2', name: '命令行工具', scopes: ['import:write', 'ingest:write'], created: t(8 * D), expires: Date.now() + 300 * D }],
      sessions: [{ id: 's1', client: 'Chrome · macOS', current: true, seen: Date.now() }, { id: 's2', client: 'Firefox · Ubuntu', current: false, seen: t(2 * D) }, { id: 's3', client: 'Safari · iPhone', current: false, seen: t(6 * D) }],
      imports: [{ id: 'im1', label: '我的仓库', source: 'obsidian', state: 'completed', files: 1243, ok: 1231, skipped: 12, failed: 0, at: t(2 * D) }],
      usage: { resources_saved: [128, 5000], storage_bytes: [12.4 * 1073741824, 20 * 1073741824], ai_remote_tokens: [820000, 2000000], ai_local_tokens: [1460000, null], fetch_requests: [3112, 20000], ocr_pages: [96, 2000] },
    };
  }

  function admin() {
    n = 0;
    const GB = 1073741824;
    const ws = (name, owner, res, st, q, tok, tq, extra) => Object.assign({ id: id('w'), name, owner, resources: res, storage: st * GB, quota: { storage_bytes: q * GB, ai_remote_tokens: tq, fetch_requests: 20000, ocr_pages: 2000 }, tokens: tok, fetches: Math.round(res / 7), ocr: Math.round(res / 200), plan: 'invited', disabled: false, created: t(200 * D) }, extra || {});
    const job = (wsn, type, stage, state, attempt, max, err, ago) => ({ id: id('j'), short: Math.random().toString(16).slice(2, 6) + '…' + Math.random().toString(16).slice(2, 6), workspace: wsn, type, stage, state, attempt, max, error: err, updated: t(ago), created: t(ago + 5 * 60e3) });
    return {
      v: 21,
      users: [
        { id: id('u'), username: 'lin', email: 'l***@example.com', locale: 'zh-CN', admin: true, disabled: false, last: t(40 * 60e3), created: t(200 * D) },
        { id: id('u'), username: 'mira', email: 'm***@example.org', locale: 'en', admin: false, disabled: false, last: t(80 * 60e3), created: t(120 * D) },
        { id: id('u'), username: 'zhaowei', email: 'z***@example.com', locale: 'zh-CN', admin: false, disabled: false, last: t(1 * D), created: t(90 * D) },
        { id: id('u'), username: 'tester-02', email: null, locale: 'zh-CN', admin: false, disabled: true, last: t(52 * D), created: t(70 * D) },
        { id: id('u'), username: 'okabe', email: 'o***@example.net', locale: 'en', admin: false, disabled: false, last: null, created: t(4 * D) },
      ],
      invites: [
        { id: id('i'), email: 'friend@example.com', note: '老同事', state: 'pending', expires: Date.now() + 2 * D, created: t(12 * D) },
        { id: id('i'), email: null, note: 'okabe', state: 'used', usedBy: 'okabe', expires: Date.now() + 9 * D, created: t(5 * D) },
        { id: id('i'), email: null, note: '试用', state: 'expired', expires: t(13 * D), created: t(27 * D) },
        { id: id('i'), email: null, note: '发错了', state: 'revoked', expires: Date.now() + D, created: t(16 * D) },
      ],
      workspaces: [ws('lin 的工作区', 'lin', 21480, 12.4, 20, 820000, 2000000), ws('mira 的工作区', 'mira', 9112, 9.1, 10, 240000, 2000000), ws('zhaowei 的工作区', 'zhaowei', 14903, 14.8, 20, 2000000, 2000000), ws('tester-02 的工作区', 'tester-02', 2715, 0.1, 10, 0, 2000000, { disabled: true }), ws('okabe 的工作区', 'okabe', 0, 0, 10, 0, 2000000)],
      jobs: [
        job('lin', 'ingest', '清洗', 'running', 1, 5, null, 3e3), job('lin', 'embed', '嵌入', 'running', 1, 5, null, 8e3), job('zhaowei', 'embed', '嵌入', 'queued', 0, 5, null, 48e3), job('zhaowei', 'ingest', '抓取', 'queued', 0, 5, null, 40e3),
        job('mira', 'ai_generate', '整理', 'waiting_connector', 0, 3, 'connector_offline', 72 * 60e3), job('mira', 'ai_generate', '整理', 'waiting_connector', 0, 3, 'connector_offline', 70 * 60e3), job('zhaowei', 'ai_generate', '整理', 'waiting_connector', 0, 3, 'connector_offline', 3 * H),
        job('lin', 'fetch', '抓取', 'retry_wait', 2, 5, 'upstream_timeout', 4 * 60e3), job('mira', 'feed_poll', '抓取', 'retry_wait', 1, 5, 'upstream_5xx', 9 * 60e3), job('zhaowei', 'fetch', '抓取', 'failed', 5, 5, 'egress_blocked', 22 * 60e3),
        job('lin', 'reminder_dispatch', '发送', 'succeeded', 1, 3, null, 3 * H), job('mira', 'import_commit', '登记', 'succeeded', 1, 3, null, 5 * H), job('lin', 'ocr', '识别', 'succeeded', 1, 3, null, 6 * H), job('okabe', 'ingest', '抓取', 'cancelled', 1, 5, null, 2 * D),
      ],
      connectors: [
        { id: id('c'), name: '家里的服务器', workspace: 'lin', model: 'qwen2.5:14b', version: '2.1.0', online: true, queued: 0, seen: t(12e3) }, { id: id('c'), name: 'office-gpu', workspace: 'mira', model: 'llama3.3:70b', version: '2.1.0', online: false, queued: 2, seen: t(72 * 60e3) },
        { id: id('c'), name: 'mac-studio', workspace: 'zhaowei', model: 'qwen2.5:32b', version: '2.1.0', online: true, queued: 0, seen: t(4e3) }, { id: id('c'), name: 'nas', workspace: 'zhaowei', model: 'gemma3:12b', version: '2.0.0', online: false, queued: 1, seen: t(3 * H) },
        { id: id('c'), name: 'lab', workspace: 'okabe', model: 'qwen2.5:14b', version: '2.1.0', online: true, queued: 0, seen: t(20e3) },
      ],
      hostModels: [{ role: '嵌入', model: 'Qwen3-Embedding-0.6B', note: '1024 维', ok: true, load: '18,204 块', p95: '41 ms', checked: t(60e3) }, { role: '重排', model: 'bge-reranker-v2-m3', note: '', ok: true, load: '1,130 次', p95: '88 ms', checked: t(60e3) }, { role: '文字识别', model: '本机 OCR', note: '中英文', ok: true, load: '96 页', p95: '1.4 s', checked: t(60e3) }],
      audit: [
        ['workspace.quota.update', 'admin', '工作区 mira', null, '管理后台', 18 * 60e3], ['job.retry', 'admin', '任务', 'lin', '管理后台', 20 * 60e3], ['connector.token.rotate', 'lin', '连接器', 'lin', '网页', 62 * 60e3], ['vault.keys.rewrap', 'zhaowei', '保险箱密钥', 'zhaowei', '网页', 100 * 60e3],
        ['invite.create', 'admin', '邀请', null, '管理后台', 3 * H], ['token.create', 'mira', '访问令牌', 'mira', '网页', 5 * H], ['vault.item.create', 'lin', '密文', 'lin', '网页', 6 * H], ['auth.login', 'lin', '会话', 'lin', '网页', 7 * H], ['backup.completed', 'system', '备份', null, '系统', 13 * H], ['user.disable', 'admin', '用户 tester-02', null, '管理后台', 52 * D],
      ].map(([action, actor, target, wsn, via, ago]) => ({ id: id('a'), action, actor, target, workspace: wsn, via, at: t(ago) })),
      settings: { registration: 'invite_only', defaultLocale: 'auto', quota: { storage_gb: 10, ai_remote_tokens: 2000000, fetch_requests: 20000, ocr_pages: 2000 }, allowRemote: true, announceZh: '11 月 30 日 03:00 维护约 20 分钟。', announceEn: 'Maintenance on Nov 30, 03:00, about 20 minutes.', jobDays: 30, auditDays: 365, smtp: true },
      system: { version: '2.1.0', db: 'PostgreSQL 17', dbSize: 9.8 * GB, pgvector: '0.8', disk: 143 * GB, backup: t(13 * H), drill: t(8 * D), remoteTokensToday: 412300 },
      hourly: [12, 9, 7, 6, 5, 5, 8, 14, 22, 31, 38, 44, 52, 47, 41, 36, 58, 92, 87, 49, 33, 27, 21, 16],
    };
  }
  root.ZC_SEED = { web, admin };
})(window);
