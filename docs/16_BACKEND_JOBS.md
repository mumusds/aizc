# 后端、事务作业与可靠性实现

> 知藏 · TechVault｜开发规格 2.1｜2026-11-24｜文档状态：实施基线，不是已上线的产品。

## 1. 服务与进程

API 只执行短请求；worker 独立运行并通过持久 jobs 表领取。无需先引入复杂 broker，但必须实现事务入队、租约、fencing、重试、取消、死信与幂等。调度器可以是 worker 的单独命令/角色，不另起多个互相抢的定时脚本。

## 2. 领取事务示例

```sql
WITH candidate AS (
  SELECT id FROM jobs
  WHERE workspace_id = :workspace_id
    AND state IN ('queued', 'retry_wait')
    AND next_run_at <= now()
    AND attempt < max_attempts
  ORDER BY priority DESC, created_at ASC, id ASC
  FOR UPDATE SKIP LOCKED LIMIT 1
)
UPDATE jobs j
SET state='running', attempt=attempt+1,
    lease_token=:new_lease_token, lease_expires_at=now()+interval '90 seconds',
    updated_at=now()
FROM candidate c WHERE j.id=c.id
RETURNING j.*;
```

外部网络在事务提交后执行。心跳 UPDATE 必须匹配 lease_token/state；完成写回事务也必须匹配租约且未到期。不允许旧 worker 的产物覆盖新 worker。租约时间与单步超时独立；长任务靠心跳续约，不靠超长不可恢复锁。

## 3. 崩溃点

领取后崩溃：到期重排；对象写完 DB 未提交：延迟回收孤儿；DB 提交成功 HTTP 回包丢失：同幂等键重读结果；AI 请求超时但已收费：记 unknown 并保留预算；用户取消后旧结果到达：fencing+取消检查拒绝激活。

数据修改与下一阶段 job 写入同事务。重复阶段检测 input_hash + pipeline_version，必要时生成新版本而非跳过应重跑步骤。禁止仅靠 `try/except: continue` 吞错。

## 4. 任务调度策略

交互收藏优先于全库刷新，刷新优先于批量推荐；每工作区公平配额。GitHub 先处理主动收藏/用户打开的项目，再处理发现候选。维护任务支持暂停；系统启动时不立即同时刷新所有资源。

元数据默认主动项目 24h、发现项目 7d，用户打开可按缓存 freshness 提前刷新；这些是产品默认，不保证上游允许的吞吐。读取 GitHub rate-limit/retry-after，持久化限流窗口，指数退避。[S07](30_SOURCES.md#s07)

## 5. 数据访问

SQLAlchemy 事务单元与领域用例边界一致；Alembic 管迁移。字段赋值白名单，防 mass assignment 修改 stars/owner/scopes。列表 keyset 分页；`limit` 默认 30、最大 100。例外以 OpenAPI 为准：adminUsage 默认 100、最大 500；adminListAudit 默认 50、最大 200；listRelatedResources 默认 8、最大 30，不分页；搜索请求体里的 limit 默认 10、最大 100。错误转中文安全提示，日志保留 trace_id。

测试必须使用 PostgreSQL，而不是 SQLite 模拟 RLS、pgvector、SKIP LOCKED、复合 FK。本文 SQL 在本包中只有静态审查；真实并发验证是 release gate。

## 6. 健康检查

`/health/live` 仅表示进程能响应；`/health/ready` 检查数据库与 schema 版本、对象存储访问，不要求远程模型在线。worker 心跳和队列积压有独立指标。模型不可用不让 API readiness 失败，引发无意义容器重启。

## 7. 可取消的解析

PDF/DOCX/HTML 解析在有资源限制的子进程，禁止网络，超时终止自己的进程组；不能 `pkill python` 杀到其他服务。上传 MIME、压缩展开字节、内存/CPU、解析时间都有上限；文件名只作为显示名，不参与路径拼接。

<!-- 2.0 增补 -->

## 2.0 增补

队列仍然是数据库里的 jobs 表（决定 D03），没有引入其他中间件。领取语句与租约行为在 `validation/test_database_live.py` 里有真实数据库上的用例。

新增的任务类型：

| 类型 | 触发 | 要点 |
|---|---|---|
| reminder_dispatch | 调度器每分钟扫描到期的提醒 | （提醒、revision、通道）唯一索引保证同一轮不重发 |
| notification_send | 每条通知一个 | 邮件与 webhook 发送，退避重试 |
| ai_generate（等待连接器） | local_only 内容需要生成时 | 写 connector_requests 后任务进入等待；连接器回传后继续 |
| intent | 输入文字是短输入（原文也不超过 300 个字符）、没有敏感信号也没有带凭据的链接的存入，每一项都建好或合并好资源时（生成的内容不排） | 经 `generate.step` 一次点名这次存入的全部资源，模型补充建议标签，存为 AI 标签；输出不合 `intent.schema.json` 再请一次，仍不合就丢弃，任务以 `invalid_output` 失败，每次调用的校验结果记在 `ai_runs.result`；模型没有回应时重试（ADR-044 第 3 条） |
| import_commit | 导入会话提交 | 逐个文件生成存入项 |
| ocr | 图片入库 | 本机识别 |
| feed_poll | 定时 | 条件请求与退避 |
| usage_rollup、retention | 定时 | 用量汇总、清理过期的任务记录与连接器请求（捕获的抽取任务与它们的存入、项不清理，见 ADR-084 第 4 条） |

连接器请求有自己的小队列（connector_requests），同样用租约与令牌：迟到的结果因令牌不符被拒。

## 管理员的重试与取消（ADR-011）

管理接口没有工作区上下文，也不直接改 `jobs`。`adminRetryJob`、`adminCancelJob` 调用数据库函数 `admin_job_action(job_id, action)`：重试只接受 failed 的任务，改回 queued、次数清零、立即可领；取消接受 queued、retry_wait、running、blocked，清空租约。找不到任务返回空（接口回 404），状态不允许时报错（接口回 409）。正在运行的任务被取消后，旧 worker 的心跳与写回因租约令牌不符而失败。

worker 入队时在 `payload.stage` 写管线阶段名，管理后台的任务列表只读这一个键（`admin_jobs.stage`，没有时用任务类型）。

## 使用者的重试与撤销（ADR-040）

使用者的两个操作都走接口，不经 `admin_job_action`：

- `cancelIngestion`（撤销一次还在进行的存入）：一个事务里先锁存入记录、再锁它的全部任务（与 worker 写回的顺序相同），存入记录与还没有结束的任务改为 `cancelled`（任务清空租约），还有工作要做的项改为 `cancelled`；已经提交的逐项结果保留。正在运行的任务的写回因租约令牌不符整体回滚。M1 里存入的写入与任务结束是一个事务，没有已提交的新产物要回退；分阶段提交以后，调用方有 `resource:delete` 时才把本次存入新建、没有其他来源指向、使用者也没有动过的产物移到回收站，其余保留。
- `retryJob`：只接受状态为 `failed` 的存入任务，改回 `queued`、立即可领；`attempt` 不清零，`max_attempts` 改为 `attempt + 3` 与 12 中较小的一个，一个任务一共最多做 12 次。存入记录与因任务失败的项在 worker 重新领到任务时改回处理中。
