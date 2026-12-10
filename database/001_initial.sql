-- 知藏 · TechVault 初始迁移 2.0，2026-11-23。目标 PostgreSQL 17 + pgvector + pg_trgm。
-- 2.0 在制作环境中已在 PostgreSQL 16.15 + pgvector 0.8.7 上实际执行并做了隔离测试（见 docs/28_VERIFICATION_REPORT.md）；
-- 目标版本 PostgreSQL 17 上的执行与并发测试仍是 M0/G3 的任务，不能以此替代。
-- 2.1 勘误（docs/26_ADR.md 的 ADR-011）：通知去重、管理员元数据视图与任务操作函数、令牌权限、连接器令牌查找、
-- 检索块定位列、三个创建接口的幂等列。ADR-013：导入会话保存创建时的 options 与 hints。ADR-016：会话表加设备描述与最近使用时间。勘误后的脚本在 PostgreSQL 17.12 + pgvector 0.8.7 上通过 db 档验证。
-- 迁移角色与应用运行角色必须分离；运行角色不得是 owner、superuser 或 BYPASSRLS，见 database/roles.example.sql。
BEGIN;
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE TABLE schema_metadata (version text PRIMARY KEY, installed_at timestamptz NOT NULL DEFAULT now());
INSERT INTO schema_metadata(version) VALUES ('0001');

CREATE TABLE workspaces (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
name text NOT NULL, plan text NOT NULL DEFAULT 'personal' CHECK(plan IN ('personal','invited')),
quota jsonb NOT NULL DEFAULT '{}'::jsonb CHECK(jsonb_typeof(quota)='object'),
disabled_at timestamptz, created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE users (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
username text NOT NULL UNIQUE, password_hash text NOT NULL, email text, display_name text,
locale text NOT NULL DEFAULT 'zh-CN' CHECK(locale IN ('zh-CN','en')),
is_admin boolean NOT NULL DEFAULT false, last_login_at timestamptz,
created_at timestamptz NOT NULL DEFAULT now(), disabled_at timestamptz
);
CREATE UNIQUE INDEX users_email_unique ON users(lower(email)) WHERE email IS NOT NULL;

CREATE TABLE memberships (
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
user_id uuid NOT NULL REFERENCES users(id), role text NOT NULL CHECK (role IN ('owner','member')), PRIMARY KEY(workspace_id,user_id)
);

-- 实例级：邀请与系统设置。不属于任何工作区，只有实例管理员路径可读写。
CREATE TABLE invites (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
code_hash char(64) NOT NULL UNIQUE CHECK(code_hash ~ '^[0-9a-f]{64}$'), email text, note text NOT NULL DEFAULT '',
expires_at timestamptz NOT NULL, used_at timestamptz, used_by uuid REFERENCES users(id),
revoked_at timestamptz, created_by uuid NOT NULL REFERENCES users(id), created_at timestamptz NOT NULL DEFAULT now(),
CHECK((used_at IS NULL) = (used_by IS NULL))
);

CREATE TABLE instance_settings (
key text PRIMARY KEY CHECK(key ~ '^[a-z][a-z0-9_.]{1,80}$'), value jsonb NOT NULL,
updated_by uuid REFERENCES users(id), updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE sessions (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
user_id uuid NOT NULL, secret_hash char(64) NOT NULL UNIQUE, expires_at timestamptz NOT NULL,
revoked_at timestamptz, created_at timestamptz NOT NULL DEFAULT now(),
client text NOT NULL DEFAULT '' CHECK(char_length(client) <= 100), last_seen_at timestamptz NOT NULL DEFAULT now(), -- ADR-016：设备列表
FOREIGN KEY(workspace_id,user_id) REFERENCES memberships(workspace_id,user_id)
);

CREATE TABLE api_tokens (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
user_id uuid NOT NULL, name text NOT NULL, token_hash char(64) NOT NULL UNIQUE,
scopes text[] NOT NULL CHECK (scopes <@ ARRAY['ingest:write','resource:read','resource:write','resource:delete','search:read','jobs:read','export:write','settings:admin','vault:read','vault:write','reminder:read','reminder:write','import:write','usage:read','instance:admin']::text[]),
CHECK(NOT ('instance:admin' = ANY(scopes))), -- instance:admin 只来自管理员的浏览器会话，不能授予令牌
expires_at timestamptz NOT NULL, revoked_at timestamptz, created_at timestamptz NOT NULL DEFAULT now(),
FOREIGN KEY(workspace_id,user_id) REFERENCES memberships(workspace_id,user_id), UNIQUE(workspace_id,id)
);

CREATE TABLE artifacts (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
object_key text NOT NULL, media_type text NOT NULL, sha256 char(64) NOT NULL CHECK(sha256 ~ '^[0-9a-f]{64}$'),
size_bytes bigint NOT NULL CHECK(size_bytes>=0), state text NOT NULL CHECK(state IN ('staged','available','quarantined','deleted')),
original_filename text, created_at timestamptz NOT NULL DEFAULT now(), deleted_at timestamptz,
UNIQUE(workspace_id,id), UNIQUE(workspace_id,object_key)
);

CREATE TABLE resources (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
type text NOT NULL CHECK(type IN ('project','article','website','document','note','image','secret')),
subtype text CHECK(subtype IN ('memo','snippet','bookmark','video')),
title text NOT NULL CHECK(length(title)>0 AND length(title)<=500),
source_kind text NOT NULL CHECK(source_kind IN ('manual','extension','api','import','ai_generated','discovered','feed')),
library_state text NOT NULL DEFAULT 'saved' CHECK(library_state IN ('saved','discovered','archived','deleted')),
processing_state text NOT NULL DEFAULT 'queued' CHECK(processing_state IN ('queued','processing','ready','partial','needs_action','failed')),
read_state text NOT NULL DEFAULT 'unread' CHECK(read_state IN ('unread','reading','read')),
is_favorite boolean NOT NULL DEFAULT false, user_note text NOT NULL DEFAULT '', ai_summary text,
ai_policy text NOT NULL DEFAULT 'inherit' CHECK(ai_policy IN ('inherit','disabled','local_only','remote_allowed')),
original_url text, source_artifact_id uuid, current_version_id uuid, content_language text,
read_later_at timestamptz, read_later_done_at timestamptz,
revision bigint NOT NULL DEFAULT 1 CHECK(revision>0), user_revision bigint NOT NULL DEFAULT 1 CHECK(user_revision>0),
created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(), deleted_at timestamptz,
page_description text CHECK(page_description IS NULL OR (length(page_description)>0 AND length(page_description)<=1000)),
UNIQUE(workspace_id,id), FOREIGN KEY(workspace_id,source_artifact_id) REFERENCES artifacts(workspace_id,id),
CHECK(subtype IS NULL OR (subtype IN ('memo','snippet') AND type='note') OR (subtype IN ('bookmark','video') AND type='website')),
CHECK(type<>'secret' OR (ai_policy='disabled' AND current_version_id IS NULL AND ai_summary IS NULL)),
CHECK(read_later_done_at IS NULL OR read_later_at IS NOT NULL)
);

CREATE TABLE resource_aliases (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
resource_id uuid NOT NULL, normalized_url text NOT NULL, url_hash char(64) NOT NULL CHECK(url_hash ~ '^[0-9a-f]{64}$'),
kind text NOT NULL CHECK(kind IN ('canonical','redirect','historical','source')),
created_at timestamptz NOT NULL DEFAULT now(),
UNIQUE(workspace_id,id), UNIQUE(workspace_id,url_hash),
FOREIGN KEY(workspace_id,resource_id) REFERENCES resources(workspace_id,id) ON DELETE CASCADE
);

CREATE TABLE ingestions (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
idempotency_key varchar(128) NOT NULL CHECK(length(idempotency_key)>0), payload_hash char(64) NOT NULL,
raw_payload jsonb NOT NULL CHECK(jsonb_typeof(raw_payload)='object'),
state text NOT NULL DEFAULT 'accepted' CHECK(state IN ('accepted','processing','completed','partial','failed','cancelled')),
created_by uuid NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
UNIQUE(workspace_id,id), UNIQUE(workspace_id,idempotency_key),
FOREIGN KEY(workspace_id,created_by) REFERENCES memberships(workspace_id,user_id)
);

CREATE TABLE ingestion_items (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
ingestion_id uuid NOT NULL, ordinal integer NOT NULL CHECK(ordinal>=0),
resource_id uuid, asset_id uuid, input_url text,
state text NOT NULL DEFAULT 'queued' CHECK(state IN ('queued','processing','succeeded','duplicate','needs_action','failed','cancelled')),
error_code text, warnings jsonb NOT NULL DEFAULT '[]'::jsonb, created_at timestamptz NOT NULL DEFAULT now(),
UNIQUE(workspace_id,id), UNIQUE(workspace_id,ingestion_id,id), UNIQUE(workspace_id,ingestion_id,ordinal),
FOREIGN KEY(workspace_id,ingestion_id) REFERENCES ingestions(workspace_id,id) ON DELETE CASCADE,
FOREIGN KEY(workspace_id,resource_id) REFERENCES resources(workspace_id,id),
FOREIGN KEY(workspace_id,asset_id) REFERENCES artifacts(workspace_id,id)
);

CREATE TABLE resource_sources (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
resource_id uuid NOT NULL, ingestion_id uuid, source_url text, capture_method text NOT NULL,
raw_input text NOT NULL DEFAULT '', capture_note text NOT NULL DEFAULT '',
captured_at timestamptz NOT NULL DEFAULT now(), UNIQUE(workspace_id,id),
FOREIGN KEY(workspace_id,resource_id) REFERENCES resources(workspace_id,id) ON DELETE CASCADE,
FOREIGN KEY(workspace_id,ingestion_id) REFERENCES ingestions(workspace_id,id)
);

CREATE TABLE content_versions (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
resource_id uuid NOT NULL, raw_artifact_id uuid, canonical_ast jsonb NOT NULL CHECK(jsonb_typeof(canonical_ast)='object'),
content_hash char(64) NOT NULL CHECK(content_hash ~ '^[0-9a-f]{64}$'), source_hash char(64) NOT NULL,
parser_version text NOT NULL, pipeline_version text NOT NULL,
fidelity_report jsonb NOT NULL DEFAULT '{}'::jsonb, cleaning_report jsonb NOT NULL DEFAULT '{}'::jsonb,
status text NOT NULL CHECK(status IN ('candidate','validated','rejected')), author_kind text NOT NULL CHECK(author_kind IN ('parser','user','ai')),
created_at timestamptz NOT NULL DEFAULT now(),
UNIQUE(workspace_id,id), UNIQUE(workspace_id,resource_id,id), UNIQUE(workspace_id,resource_id,source_hash,parser_version,pipeline_version),
FOREIGN KEY(workspace_id,resource_id) REFERENCES resources(workspace_id,id) ON DELETE CASCADE,
FOREIGN KEY(workspace_id,raw_artifact_id) REFERENCES artifacts(workspace_id,id)
);

ALTER TABLE resources ADD CONSTRAINT resource_current_version_owner
FOREIGN KEY(workspace_id,id,current_version_id)
REFERENCES content_versions(workspace_id,resource_id,id) DEFERRABLE INITIALLY DEFERRED;

CREATE TABLE version_artifacts (
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
version_id uuid NOT NULL, artifact_id uuid NOT NULL, role text NOT NULL CHECK(role IN ('source','image','attachment')),
PRIMARY KEY(workspace_id,version_id,artifact_id,role),
FOREIGN KEY(workspace_id,version_id) REFERENCES content_versions(workspace_id,id) ON DELETE CASCADE,
FOREIGN KEY(workspace_id,artifact_id) REFERENCES artifacts(workspace_id,id)
);

CREATE TABLE github_repositories (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
resource_id uuid NOT NULL, repository_id bigint NOT NULL CHECK(repository_id>0),
full_name text NOT NULL, stars bigint CHECK(stars>=0), forks bigint CHECK(forks>=0), primary_language text,
license_spdx text, github_archived boolean, pushed_at timestamptz, github_updated_at timestamptz,
latest_release text, released_at timestamptz, metadata_fetched_at timestamptz NOT NULL DEFAULT now(),
etag text, metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
UNIQUE(workspace_id,id), UNIQUE(workspace_id,resource_id), UNIQUE(workspace_id,repository_id),
FOREIGN KEY(workspace_id,resource_id) REFERENCES resources(workspace_id,id) ON DELETE CASCADE
);

CREATE TABLE github_snapshots (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
repository_record_id uuid NOT NULL, stars bigint NOT NULL CHECK(stars>=0), observed_at timestamptz NOT NULL,
UNIQUE(workspace_id,id), UNIQUE(workspace_id,repository_record_id,observed_at),
FOREIGN KEY(workspace_id,repository_record_id) REFERENCES github_repositories(workspace_id,id) ON DELETE CASCADE
);

CREATE TABLE tags (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
name varchar(80) NOT NULL, normalized_name varchar(100) NOT NULL, aliases text[] NOT NULL DEFAULT '{}',
created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(workspace_id,id), UNIQUE(workspace_id,normalized_name)
);

CREATE TABLE resource_tags (
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
resource_id uuid NOT NULL, tag_id uuid NOT NULL, assignment_source text NOT NULL CHECK(assignment_source IN ('user','ai','rule')),
locked boolean NOT NULL DEFAULT false, confidence numeric CHECK(confidence>=0 AND confidence<=1),
PRIMARY KEY(workspace_id,resource_id,tag_id,assignment_source),
FOREIGN KEY(workspace_id,resource_id) REFERENCES resources(workspace_id,id) ON DELETE CASCADE,
FOREIGN KEY(workspace_id,tag_id) REFERENCES tags(workspace_id,id) ON DELETE CASCADE
);

CREATE TABLE categories (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
name varchar(80) NOT NULL, normalized_name varchar(100) NOT NULL, parent_id uuid,
UNIQUE(workspace_id,id), UNIQUE NULLS NOT DISTINCT(workspace_id,parent_id,normalized_name),
CHECK(parent_id IS NULL OR parent_id<>id), FOREIGN KEY(workspace_id,parent_id) REFERENCES categories(workspace_id,id)
);

CREATE TABLE resource_categories (
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
resource_id uuid NOT NULL, category_id uuid NOT NULL, assignment_source text NOT NULL CHECK(assignment_source IN ('user','ai','rule')),
locked boolean NOT NULL DEFAULT false, PRIMARY KEY(workspace_id,resource_id,category_id,assignment_source),
FOREIGN KEY(workspace_id,resource_id) REFERENCES resources(workspace_id,id) ON DELETE CASCADE,
FOREIGN KEY(workspace_id,category_id) REFERENCES categories(workspace_id,id) ON DELETE CASCADE
);

CREATE TABLE relations (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
source_resource_id uuid NOT NULL, target_resource_id uuid NOT NULL,
relation_type text NOT NULL CHECK(relation_type IN ('mentions','references','derived_from','related_to')),
source_version_id uuid, source_block_id text, evidence_href text, created_at timestamptz NOT NULL DEFAULT now(),
CHECK(source_resource_id<>target_resource_id), UNIQUE(workspace_id,id),
UNIQUE NULLS NOT DISTINCT(workspace_id,source_resource_id,target_resource_id,relation_type,source_version_id,source_block_id),
FOREIGN KEY(workspace_id,source_resource_id) REFERENCES resources(workspace_id,id) ON DELETE CASCADE,
FOREIGN KEY(workspace_id,target_resource_id) REFERENCES resources(workspace_id,id) ON DELETE CASCADE,
FOREIGN KEY(workspace_id,source_resource_id,source_version_id) REFERENCES content_versions(workspace_id,resource_id,id)
);

CREATE TABLE annotations (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
resource_id uuid NOT NULL, version_id uuid NOT NULL, block_id text NOT NULL, quote text NOT NULL,
prefix text NOT NULL DEFAULT '', suffix text NOT NULL DEFAULT '', note text NOT NULL DEFAULT '', color text NOT NULL DEFAULT 'yellow',
anchor_state text NOT NULL DEFAULT 'exact' CHECK(anchor_state IN ('exact','relocated','needs_action')),
revision bigint NOT NULL DEFAULT 1 CHECK(revision>0), created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
UNIQUE(workspace_id,id),
FOREIGN KEY(workspace_id,resource_id,version_id) REFERENCES content_versions(workspace_id,resource_id,id) ON DELETE CASCADE
);

CREATE TABLE model_connectors (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
name text NOT NULL CHECK(length(name) BETWEEN 1 AND 100),
token_hash char(64) NOT NULL UNIQUE CHECK(token_hash ~ '^[0-9a-f]{64}$'),
capabilities jsonb NOT NULL DEFAULT '{}'::jsonb, client_version text,
state text NOT NULL DEFAULT 'active' CHECK(state IN ('active','revoked')),
last_seen_at timestamptz, created_by uuid NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), revoked_at timestamptz,
UNIQUE(workspace_id,id), UNIQUE(workspace_id,name),
FOREIGN KEY(workspace_id,created_by) REFERENCES memberships(workspace_id,user_id),
CHECK((state='revoked') = (revoked_at IS NOT NULL))
);

CREATE TABLE provider_configs (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
name text NOT NULL, provider_type text NOT NULL, base_url text NOT NULL, secret_ciphertext bytea,
location text NOT NULL DEFAULT 'remote' CHECK(location IN ('remote','host','connector')),
role text NOT NULL DEFAULT 'generation' CHECK(role IN ('generation','embedding','rerank')),
connector_id uuid, model_name text NOT NULL DEFAULT '',
capabilities jsonb NOT NULL DEFAULT '{}'::jsonb, enabled boolean NOT NULL DEFAULT false,
remote_policy text NOT NULL DEFAULT 'disabled' CHECK(remote_policy IN ('disabled','public_only','explicit_per_resource')),
daily_budget numeric CHECK(daily_budget>=0), created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(workspace_id,id),
CHECK((location='connector') = (connector_id IS NOT NULL)),
CHECK(location<>'connector' OR role='generation'),
CHECK(location='remote' OR remote_policy='disabled'),
FOREIGN KEY(workspace_id,connector_id) REFERENCES model_connectors(workspace_id,id)
);

-- ADR-028：工作区的 AI 设置（AISettings 里模型条目以外的部分），每个工作区至多一行；没有这一行时按默认值。
CREATE TABLE ai_settings (
workspace_id uuid PRIMARY KEY REFERENCES workspaces(id) ON DELETE RESTRICT,
enabled boolean NOT NULL DEFAULT false,
remote_content_policy text NOT NULL DEFAULT 'disabled' CHECK(remote_content_policy IN ('disabled','public_only','explicit_per_resource')),
daily_budget numeric CHECK(daily_budget>=0 AND daily_budget<=1000000 AND daily_budget=round(daily_budget,2)), output_locale text CHECK(output_locale IN ('zh-CN','en')),
routing_generation_public uuid, routing_generation_private uuid, routing_embedding uuid, routing_rerank uuid,
updated_at timestamptz NOT NULL DEFAULT now(),
FOREIGN KEY(workspace_id,routing_generation_public) REFERENCES provider_configs(workspace_id,id),
FOREIGN KEY(workspace_id,routing_generation_private) REFERENCES provider_configs(workspace_id,id),
FOREIGN KEY(workspace_id,routing_embedding) REFERENCES provider_configs(workspace_id,id),
FOREIGN KEY(workspace_id,routing_rerank) REFERENCES provider_configs(workspace_id,id)
);

CREATE TABLE embedding_profiles (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
provider_config_id uuid NOT NULL, model_name text NOT NULL, model_version text NOT NULL,
dimension integer NOT NULL DEFAULT 1024 CHECK(dimension=1024), normalization text NOT NULL,
status text NOT NULL CHECK(status IN ('building','active','retired')), created_at timestamptz NOT NULL DEFAULT now(),
UNIQUE(workspace_id,id), UNIQUE(workspace_id,provider_config_id,model_name,model_version,dimension,normalization),
FOREIGN KEY(workspace_id,provider_config_id) REFERENCES provider_configs(workspace_id,id)
);

CREATE TABLE search_chunks (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
resource_id uuid NOT NULL, version_id uuid, chunk_key text NOT NULL, block_ids text[] NOT NULL DEFAULT '{}',
text_content text NOT NULL, lexical_text text NOT NULL,
search_vector tsvector GENERATED ALWAYS AS (to_tsvector('simple'::regconfig,lexical_text)) STORED,
heading_path text[] NOT NULL DEFAULT '{}', parent_block_id text, -- parent_block_id：超长代码块或表格被切开时指向原块
spans jsonb NOT NULL DEFAULT '[]'::jsonb CHECK(jsonb_typeof(spans)='array'), -- 每项 {block_id,start,end}，代码块另带 line_start、line_end
chunker_version text NOT NULL, -- 复合版本：分块器、tokenizer、词法分词 pipeline，任一变化都要重建
created_at timestamptz NOT NULL DEFAULT now(),
UNIQUE(workspace_id,id), UNIQUE(workspace_id,resource_id,chunk_key),
FOREIGN KEY(workspace_id,resource_id) REFERENCES resources(workspace_id,id) ON DELETE CASCADE,
FOREIGN KEY(workspace_id,resource_id,version_id) REFERENCES content_versions(workspace_id,resource_id,id) ON DELETE CASCADE
);

CREATE TABLE chunk_embeddings (
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
chunk_id uuid NOT NULL, profile_id uuid NOT NULL, embedding vector(1024) NOT NULL,
created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(workspace_id,chunk_id,profile_id),
FOREIGN KEY(workspace_id,chunk_id) REFERENCES search_chunks(workspace_id,id) ON DELETE CASCADE,
FOREIGN KEY(workspace_id,profile_id) REFERENCES embedding_profiles(workspace_id,id)
);

CREATE TABLE jobs (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
ingestion_id uuid, item_id uuid, type text NOT NULL, payload jsonb NOT NULL,
dedupe_key text NOT NULL, state text NOT NULL DEFAULT 'queued' CHECK(state IN ('queued','running','retry_wait','succeeded','failed','cancelled','blocked')),
priority integer NOT NULL DEFAULT 0, attempt integer NOT NULL DEFAULT 0 CHECK(attempt>=0), max_attempts integer NOT NULL DEFAULT 3 CHECK(max_attempts>0),
next_run_at timestamptz NOT NULL DEFAULT now(), lease_token uuid, lease_expires_at timestamptz,
error_code text, created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
UNIQUE(workspace_id,id), UNIQUE(workspace_id,dedupe_key),
CHECK(state<>'running' OR (lease_token IS NOT NULL AND lease_expires_at IS NOT NULL)),
FOREIGN KEY(workspace_id,ingestion_id) REFERENCES ingestions(workspace_id,id),
CHECK(item_id IS NULL OR ingestion_id IS NOT NULL),
FOREIGN KEY(workspace_id,ingestion_id,item_id) REFERENCES ingestion_items(workspace_id,ingestion_id,id)
);

CREATE TABLE ai_runs (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
resource_id uuid, job_id uuid, provider_config_id uuid, purpose text NOT NULL,
input_hash char(64) NOT NULL, prompt_version text NOT NULL, model_version text NOT NULL, user_revision bigint,
state text NOT NULL CHECK(state IN ('reserved','running','succeeded','failed','unknown')),
reserved_cost numeric NOT NULL DEFAULT 0 CHECK(reserved_cost>=0), actual_cost numeric CHECK(actual_cost>=0),
input_tokens bigint CHECK(input_tokens>=0), output_tokens bigint CHECK(output_tokens>=0),
result jsonb, created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(workspace_id,id),
FOREIGN KEY(workspace_id,resource_id) REFERENCES resources(workspace_id,id),
FOREIGN KEY(workspace_id,job_id) REFERENCES jobs(workspace_id,id),
FOREIGN KEY(workspace_id,provider_config_id) REFERENCES provider_configs(workspace_id,id) ON DELETE SET NULL (provider_config_id)
);

CREATE TABLE audit_events (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid REFERENCES workspaces(id) ON DELETE RESTRICT, -- NULL = 实例级事件
actor_id uuid, action text NOT NULL, target_type text NOT NULL, target_id uuid,
safe_metadata jsonb NOT NULL DEFAULT '{}'::jsonb, created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE exports (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
job_id uuid NOT NULL, artifact_id uuid, format text NOT NULL CHECK(format IN ('json','markdown','csv')),
expires_at timestamptz NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(workspace_id,id),
FOREIGN KEY(workspace_id,job_id) REFERENCES jobs(workspace_id,id),
FOREIGN KEY(workspace_id,artifact_id) REFERENCES artifacts(workspace_id,id)
);


-- ===================== 2.0 新增 =====================

CREATE TABLE user_settings (
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
user_id uuid NOT NULL,
auto_encrypt_weak text NOT NULL DEFAULT 'encrypt' CHECK(auto_encrypt_weak IN ('encrypt','prompt')),
short_text_enter text NOT NULL DEFAULT 'search' CHECK(short_text_enter IN ('search','memo')),
live_search_guard boolean NOT NULL DEFAULT true,
ai_output_locale text CHECK(ai_output_locale IN ('zh-CN','en')),
default_ai_policy jsonb NOT NULL DEFAULT '{}'::jsonb CHECK(jsonb_typeof(default_ai_policy)='object'),
appearance jsonb NOT NULL DEFAULT '{}'::jsonb CHECK(jsonb_typeof(appearance)='object'),
timezone text NOT NULL DEFAULT 'UTC', updated_at timestamptz NOT NULL DEFAULT now(),
PRIMARY KEY(workspace_id,user_id),
FOREIGN KEY(workspace_id,user_id) REFERENCES memberships(workspace_id,user_id) ON DELETE CASCADE
);

-- 保险箱：服务器只保存密文与公钥。私钥被主密码派生的密钥包裹后存放。
CREATE TABLE user_keys (
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
owner_user_id uuid NOT NULL, key_version integer NOT NULL CHECK(key_version>0),
public_key bytea NOT NULL CHECK(octet_length(public_key)=32),
wrapped_private_key bytea NOT NULL, recovery_wrapped_private_key bytea NOT NULL,
kdf jsonb NOT NULL CHECK(kdf ? 'alg' AND kdf ? 'salt' AND kdf ? 'opslimit' AND kdf ? 'memlimit'),
state text NOT NULL DEFAULT 'active' CHECK(state IN ('active','retired')),
created_at timestamptz NOT NULL DEFAULT now(), retired_at timestamptz,
PRIMARY KEY(workspace_id,owner_user_id,key_version),
FOREIGN KEY(workspace_id,owner_user_id) REFERENCES memberships(workspace_id,user_id)
);
CREATE UNIQUE INDEX user_keys_one_active ON user_keys(workspace_id,owner_user_id) WHERE state='active';

CREATE TABLE vault_items (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
resource_id uuid NOT NULL, owner_user_id uuid NOT NULL, key_version integer NOT NULL,
envelope_version smallint NOT NULL DEFAULT 1 CHECK(envelope_version=1),
ciphertext bytea NOT NULL CHECK(octet_length(ciphertext) BETWEEN 17 AND 1048576),
nonce bytea NOT NULL CHECK(octet_length(nonce)=12),
sealed_dek bytea NOT NULL CHECK(octet_length(sealed_dek)=80),
detected_kinds text[] NOT NULL DEFAULT '{}' CHECK(detected_kinds <@ ARRAY['api_key','private_key','credential','connection','ip','email']::text[]),
label_fallback_kind text, auto_encrypted boolean NOT NULL DEFAULT false,
idempotency_key varchar(128) CHECK(length(idempotency_key)>0), payload_hash char(64), -- 创建接口的 Idempotency-Key 与规范化请求体哈希
CHECK((idempotency_key IS NULL) = (payload_hash IS NULL)),
created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
UNIQUE(workspace_id,id), UNIQUE(workspace_id,resource_id), UNIQUE(workspace_id,owner_user_id,idempotency_key),
FOREIGN KEY(workspace_id,resource_id) REFERENCES resources(workspace_id,id) ON DELETE CASCADE,
FOREIGN KEY(workspace_id,owner_user_id,key_version) REFERENCES user_keys(workspace_id,owner_user_id,key_version)
);

CREATE TABLE reminders (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
user_id uuid NOT NULL,
content text NOT NULL CHECK(length(btrim(content)) BETWEEN 1 AND 2000),
remind_at timestamptz NOT NULL, timezone text NOT NULL,
source_text text NOT NULL DEFAULT '', parse_method text NOT NULL CHECK(parse_method IN ('explicit','rule','model')),
state text NOT NULL DEFAULT 'scheduled' CHECK(state IN ('scheduled','sent','dismissed','cancelled','failed')),
sent_at timestamptz, revision bigint NOT NULL DEFAULT 1 CHECK(revision>0), -- 每次修改（包括稍后提醒）加一
idempotency_key varchar(128) CHECK(length(idempotency_key)>0), payload_hash char(64), -- 创建接口的 Idempotency-Key 与规范化请求体哈希
CHECK((idempotency_key IS NULL) = (payload_hash IS NULL)),
created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
UNIQUE(workspace_id,id), UNIQUE(workspace_id,idempotency_key),
FOREIGN KEY(workspace_id,user_id) REFERENCES memberships(workspace_id,user_id)
);

CREATE TABLE notification_channels (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
user_id uuid NOT NULL, kind text NOT NULL CHECK(kind IN ('in_app','email','webhook')),
name text NOT NULL CHECK(length(name) BETWEEN 1 AND 100), config_ciphertext bytea,
enabled boolean NOT NULL DEFAULT true, verified_at timestamptz, created_at timestamptz NOT NULL DEFAULT now(),
UNIQUE(workspace_id,id), CHECK(kind='in_app' OR config_ciphertext IS NOT NULL),
FOREIGN KEY(workspace_id,user_id) REFERENCES memberships(workspace_id,user_id) ON DELETE CASCADE
);

CREATE TABLE notifications (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
user_id uuid NOT NULL, reminder_id uuid, reminder_revision bigint CHECK(reminder_revision>0), channel_id uuid, -- channel_id 为空表示应用内通知
source_type text NOT NULL CHECK(source_type IN ('reminder','import','system')),
title text NOT NULL CHECK(length(title) BETWEEN 1 AND 300), body text NOT NULL DEFAULT '',
delivery_state text NOT NULL DEFAULT 'pending' CHECK(delivery_state IN ('pending','delivered','failed')),
attempt integer NOT NULL DEFAULT 0 CHECK(attempt>=0), error_code text,
read_at timestamptz, created_at timestamptz NOT NULL DEFAULT now(),
UNIQUE(workspace_id,id), CHECK((reminder_id IS NULL) = (reminder_revision IS NULL)),
FOREIGN KEY(workspace_id,user_id) REFERENCES memberships(workspace_id,user_id) ON DELETE CASCADE,
FOREIGN KEY(workspace_id,reminder_id) REFERENCES reminders(workspace_id,id) ON DELETE CASCADE,
FOREIGN KEY(workspace_id,channel_id) REFERENCES notification_channels(workspace_id,id) ON DELETE CASCADE
);

-- 发给内网连接器的模型请求。request 含正文片段：succeeded、expired、cancelled 时由下面的 CHECK 强制为空；failed 的暂留，由 retention 任务清理。
CREATE TABLE connector_requests (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
connector_id uuid, ai_run_id uuid,
capability text NOT NULL CHECK(capability IN ('chat')),
request jsonb, result jsonb, interactive boolean NOT NULL DEFAULT false,
state text NOT NULL DEFAULT 'queued' CHECK(state IN ('queued','leased','succeeded','failed','expired','cancelled')),
attempt integer NOT NULL DEFAULT 0 CHECK(attempt>=0), max_attempts integer NOT NULL DEFAULT 3 CHECK(max_attempts>0),
lease_token uuid, lease_expires_at timestamptz, error_code text,
expires_at timestamptz NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
UNIQUE(workspace_id,id),
CHECK(state<>'leased' OR (lease_token IS NOT NULL AND lease_expires_at IS NOT NULL AND connector_id IS NOT NULL)),
CHECK(state IN ('queued','leased') OR request IS NULL OR state='failed'),
FOREIGN KEY(workspace_id,connector_id) REFERENCES model_connectors(workspace_id,id),
FOREIGN KEY(workspace_id,ai_run_id) REFERENCES ai_runs(workspace_id,id)
);

CREATE TABLE rules (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
name text NOT NULL CHECK(length(name) BETWEEN 1 AND 100), enabled boolean NOT NULL DEFAULT true,
priority integer NOT NULL DEFAULT 0,
condition jsonb NOT NULL CHECK(jsonb_typeof(condition)='object'),
actions jsonb NOT NULL CHECK(jsonb_typeof(actions)='array' AND jsonb_array_length(actions) BETWEEN 1 AND 10),
revision bigint NOT NULL DEFAULT 1 CHECK(revision>0),
created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
UNIQUE(workspace_id,id), UNIQUE(workspace_id,name)
);

CREATE TABLE feeds (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
url text NOT NULL, url_hash char(64) NOT NULL CHECK(url_hash ~ '^[0-9a-f]{64}$'), title text NOT NULL DEFAULT '',
target_state text NOT NULL DEFAULT 'discovered' CHECK(target_state IN ('discovered','saved')),
state text NOT NULL DEFAULT 'active' CHECK(state IN ('active','paused','error')),
etag text, last_fetched_at timestamptz, error_code text, created_at timestamptz NOT NULL DEFAULT now(),
UNIQUE(workspace_id,id), UNIQUE(workspace_id,url_hash)
);

CREATE TABLE usage_counters (
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
period date NOT NULL CHECK(extract(day FROM period)=1),
metric text NOT NULL CHECK(metric IN ('resources_saved','storage_bytes','ai_remote_tokens','ai_local_tokens','embedding_chunks','fetch_requests','ocr_pages')),
value numeric NOT NULL DEFAULT 0 CHECK(value>=0), updated_at timestamptz NOT NULL DEFAULT now(),
PRIMARY KEY(workspace_id,period,metric)
);

CREATE TABLE import_sessions (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
source_type text NOT NULL CHECK(source_type IN ('folder','obsidian','evernote_enex','evernote_html','bookmarks_html','link_list')),
state text NOT NULL DEFAULT 'created' CHECK(state IN ('created','uploading','committed','processing','completed','partial','failed','cancelled')),
root_label text NOT NULL DEFAULT '', file_count integer NOT NULL DEFAULT 0 CHECK(file_count>=0),
report jsonb NOT NULL DEFAULT '{}'::jsonb, created_by uuid NOT NULL,
options jsonb NOT NULL DEFAULT '{}'::jsonb CHECK(jsonb_typeof(options)='object'), -- ImportCreate.options：创建时保存，提交时生效（ADR-013）
hints jsonb NOT NULL DEFAULT '{}'::jsonb CHECK(jsonb_typeof(hints)='object'),
idempotency_key varchar(128) CHECK(length(idempotency_key)>0), payload_hash char(64), -- 创建接口的 Idempotency-Key 与规范化请求体哈希
CHECK((idempotency_key IS NULL) = (payload_hash IS NULL)),
created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
UNIQUE(workspace_id,id), UNIQUE(workspace_id,idempotency_key),
FOREIGN KEY(workspace_id,created_by) REFERENCES memberships(workspace_id,user_id)
);

CREATE TABLE import_files (
id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE RESTRICT,
import_session_id uuid NOT NULL, rel_path text NOT NULL CHECK(length(rel_path) BETWEEN 1 AND 2000 AND rel_path !~ '(^|/)\.\.(/|$)' AND rel_path !~ '^/'),
sha256 char(64) NOT NULL CHECK(sha256 ~ '^[0-9a-f]{64}$'), size_bytes bigint NOT NULL CHECK(size_bytes>=0),
role text NOT NULL DEFAULT 'document' CHECK(role IN ('document','attachment')),
state text NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','uploaded','skipped_duplicate','unsupported','ingested','failed')),
artifact_id uuid, resource_id uuid, error_code text, created_at timestamptz NOT NULL DEFAULT now(),
UNIQUE(workspace_id,id), UNIQUE(workspace_id,import_session_id,rel_path),
FOREIGN KEY(workspace_id,import_session_id) REFERENCES import_sessions(workspace_id,id) ON DELETE CASCADE,
FOREIGN KEY(workspace_id,artifact_id) REFERENCES artifacts(workspace_id,id),
FOREIGN KEY(workspace_id,resource_id) REFERENCES resources(workspace_id,id) ON DELETE SET NULL (resource_id)
);

CREATE INDEX resources_library ON resources(workspace_id,library_state,created_at DESC,id);
CREATE INDEX resources_title_trgm ON resources USING gin(title gin_trgm_ops);
CREATE INDEX github_stars ON github_repositories(workspace_id,stars DESC,resource_id);
CREATE INDEX chunks_search ON search_chunks USING gin(search_vector);
CREATE INDEX chunks_text_trgm ON search_chunks USING gin(lexical_text gin_trgm_ops);
CREATE INDEX chunks_version ON search_chunks(workspace_id,resource_id,version_id);
CREATE INDEX jobs_claim ON jobs(workspace_id,priority DESC,created_at,id)
  WHERE state IN ('queued','retry_wait');
CREATE INDEX jobs_lease ON jobs(lease_expires_at) WHERE state='running';
CREATE UNIQUE INDEX embedding_one_active ON embedding_profiles(workspace_id) WHERE status='active';

CREATE INDEX resources_read_later ON resources(workspace_id,read_later_at DESC,id)
  WHERE read_later_at IS NOT NULL AND read_later_done_at IS NULL AND library_state='saved';
CREATE INDEX resources_type ON resources(workspace_id,type,created_at DESC,id) WHERE library_state='saved';
CREATE INDEX resources_url_trgm ON resources USING gin(original_url gin_trgm_ops) WHERE original_url IS NOT NULL;
CREATE INDEX resource_tags_by_tag ON resource_tags(workspace_id,tag_id,resource_id);
CREATE INDEX relations_target ON relations(workspace_id,target_resource_id);
CREATE INDEX content_versions_resource ON content_versions(workspace_id,resource_id,created_at DESC);
CREATE INDEX ai_runs_recent ON ai_runs(workspace_id,created_at DESC);
-- ADR-041：一个任务的运行（探测的每次尝试前按任务汇总，持着设置行与任务行），不扫工作区的全部历史。
CREATE INDEX ai_runs_job ON ai_runs(workspace_id,job_id) WHERE job_id IS NOT NULL;
CREATE INDEX audit_recent ON audit_events(workspace_id,created_at DESC);
CREATE INDEX reminders_due ON reminders(remind_at) WHERE state='scheduled';
CREATE INDEX reminders_user ON reminders(workspace_id,user_id,remind_at) WHERE state='scheduled';
CREATE INDEX notifications_inbox ON notifications(workspace_id,user_id,created_at DESC) WHERE read_at IS NULL;
CREATE INDEX connector_requests_claim ON connector_requests(workspace_id,interactive DESC,created_at,id) WHERE state='queued';
CREATE INDEX connector_requests_lease ON connector_requests(lease_expires_at) WHERE state='leased';
CREATE INDEX import_files_pending ON import_files(workspace_id,import_session_id,state);
-- 同一提醒的同一轮（revision）在同一通道只发一次；稍后提醒让 revision 加一，开始新的一轮。
CREATE UNIQUE INDEX notifications_dispatch_once ON notifications(workspace_id,reminder_id,reminder_revision,channel_id)
  NULLS NOT DISTINCT WHERE reminder_id IS NOT NULL;

-- 身份与实例表（schema_metadata、workspaces、users、memberships、invites、instance_settings、sessions、api_tokens）不启用工作区 RLS：只经由最小权限的认证路径与实例管理员路径访问。
-- 其余所有表默认拒绝：没有设置 app.workspace_id 的连接读不到任何行。


ALTER TABLE artifacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE artifacts FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON artifacts
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE resources ENABLE ROW LEVEL SECURITY;
ALTER TABLE resources FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON resources
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE resource_aliases ENABLE ROW LEVEL SECURITY;
ALTER TABLE resource_aliases FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON resource_aliases
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE ingestions ENABLE ROW LEVEL SECURITY;
ALTER TABLE ingestions FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON ingestions
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE ingestion_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE ingestion_items FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON ingestion_items
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE resource_sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE resource_sources FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON resource_sources
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE content_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE content_versions FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON content_versions
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE version_artifacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE version_artifacts FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON version_artifacts
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE github_repositories ENABLE ROW LEVEL SECURITY;
ALTER TABLE github_repositories FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON github_repositories
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE github_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE github_snapshots FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON github_snapshots
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE tags ENABLE ROW LEVEL SECURITY;
ALTER TABLE tags FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON tags
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE resource_tags ENABLE ROW LEVEL SECURITY;
ALTER TABLE resource_tags FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON resource_tags
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE categories ENABLE ROW LEVEL SECURITY;
ALTER TABLE categories FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON categories
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE resource_categories ENABLE ROW LEVEL SECURITY;
ALTER TABLE resource_categories FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON resource_categories
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE relations ENABLE ROW LEVEL SECURITY;
ALTER TABLE relations FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON relations
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE annotations ENABLE ROW LEVEL SECURITY;
ALTER TABLE annotations FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON annotations
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE model_connectors ENABLE ROW LEVEL SECURITY;
ALTER TABLE model_connectors FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON model_connectors
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE provider_configs ENABLE ROW LEVEL SECURITY;
ALTER TABLE provider_configs FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON provider_configs
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE ai_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE ai_settings FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON ai_settings
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE embedding_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE embedding_profiles FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON embedding_profiles
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE search_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE search_chunks FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON search_chunks
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE chunk_embeddings ENABLE ROW LEVEL SECURITY;
ALTER TABLE chunk_embeddings FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON chunk_embeddings
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE jobs FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON jobs
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE ai_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE ai_runs FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON ai_runs
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_events FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON audit_events
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE exports ENABLE ROW LEVEL SECURITY;
ALTER TABLE exports FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON exports
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE user_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_settings FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON user_settings
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE user_keys ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_keys FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON user_keys
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid AND owner_user_id = NULLIF(current_setting('app.user_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid AND owner_user_id = NULLIF(current_setting('app.user_id',true),'')::uuid);


ALTER TABLE vault_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE vault_items FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON vault_items
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid AND owner_user_id = NULLIF(current_setting('app.user_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid AND owner_user_id = NULLIF(current_setting('app.user_id',true),'')::uuid);


ALTER TABLE reminders ENABLE ROW LEVEL SECURITY;
ALTER TABLE reminders FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON reminders
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE notification_channels ENABLE ROW LEVEL SECURITY;
ALTER TABLE notification_channels FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON notification_channels
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE notifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE notifications FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON notifications
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE connector_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE connector_requests FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON connector_requests
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE rules ENABLE ROW LEVEL SECURITY;
ALTER TABLE rules FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON rules
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE feeds ENABLE ROW LEVEL SECURITY;
ALTER TABLE feeds FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON feeds
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE usage_counters ENABLE ROW LEVEL SECURITY;
ALTER TABLE usage_counters FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON usage_counters
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE import_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE import_sessions FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON import_sessions
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


ALTER TABLE import_files ENABLE ROW LEVEL SECURITY;
ALTER TABLE import_files FORCE ROW LEVEL SECURITY;
CREATE POLICY workspace_isolation ON import_files
USING (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid)
WITH CHECK (workspace_id = NULLIF(current_setting('app.workspace_id',true),'')::uuid);


-- 实例管理员只读：仅限八张运行元数据表，而且只能经由下面的 admin_* 视图读，视图里只有元数据列（ADR-011）。
-- 这八条策略只对执行本脚本的迁移角色（表与视图的 owner）生效：应用角色即使设置了 app.instance_admin，直接查表也是零行；
-- 视图以 owner 身份读表，列的边界由视图定义保证，不靠接口代码自觉。正文、备注、检索块、保险箱等内容表没有这条策略。
-- app.instance_admin 只能由认证中间件在已验证的管理员会话、且请求落在 /api/v1/admin/ 路由时设置。

CREATE POLICY instance_admin_read ON jobs FOR SELECT TO CURRENT_USER
USING (current_setting('app.instance_admin',true) = 'on');

CREATE POLICY instance_admin_read ON ai_runs FOR SELECT TO CURRENT_USER
USING (current_setting('app.instance_admin',true) = 'on');

CREATE POLICY instance_admin_read ON usage_counters FOR SELECT TO CURRENT_USER
USING (current_setting('app.instance_admin',true) = 'on');

CREATE POLICY instance_admin_read ON audit_events FOR SELECT TO CURRENT_USER
USING (current_setting('app.instance_admin',true) = 'on');

CREATE POLICY instance_admin_read ON model_connectors FOR SELECT TO CURRENT_USER
USING (current_setting('app.instance_admin',true) = 'on');

CREATE POLICY instance_admin_read ON connector_requests FOR SELECT TO CURRENT_USER
USING (current_setting('app.instance_admin',true) = 'on');

CREATE POLICY instance_admin_read ON import_sessions FOR SELECT TO CURRENT_USER
USING (current_setting('app.instance_admin',true) = 'on');

CREATE POLICY instance_admin_read ON ingestions FOR SELECT TO CURRENT_USER
USING (current_setting('app.instance_admin',true) = 'on');

CREATE POLICY instance_admin_audit_write ON audit_events FOR INSERT
WITH CHECK (current_setting('app.instance_admin',true) = 'on' AND workspace_id IS NULL);

-- 管理员视图：只列运行元数据；security_barrier 防止调用方的谓词先于视图条件看到行。
CREATE VIEW admin_jobs WITH (security_barrier) AS
SELECT id, workspace_id, type, COALESCE(payload->>'stage', type) AS stage, state, priority, attempt, max_attempts,
       next_run_at, lease_expires_at, error_code, created_at, updated_at
FROM jobs WHERE current_setting('app.instance_admin',true) = 'on';

CREATE VIEW admin_ai_runs WITH (security_barrier) AS
SELECT id, workspace_id, job_id, provider_config_id, purpose, prompt_version, model_version, state,
       reserved_cost, actual_cost, input_tokens, output_tokens, created_at
FROM ai_runs WHERE current_setting('app.instance_admin',true) = 'on';

CREATE VIEW admin_usage_counters WITH (security_barrier) AS
SELECT workspace_id, period, metric, value, updated_at
FROM usage_counters WHERE current_setting('app.instance_admin',true) = 'on';

CREATE VIEW admin_audit_events WITH (security_barrier) AS
SELECT id, workspace_id, actor_id, action, target_type, target_id, safe_metadata, created_at
FROM audit_events WHERE current_setting('app.instance_admin',true) = 'on';

CREATE VIEW admin_model_connectors WITH (security_barrier) AS
SELECT id, workspace_id, name, state, capabilities, client_version, last_seen_at, created_at, revoked_at
FROM model_connectors WHERE current_setting('app.instance_admin',true) = 'on';

CREATE VIEW admin_connector_requests WITH (security_barrier) AS
SELECT id, workspace_id, connector_id, capability, interactive, state, attempt, max_attempts,
       lease_expires_at, error_code, expires_at, created_at, updated_at
FROM connector_requests WHERE current_setting('app.instance_admin',true) = 'on';

CREATE VIEW admin_import_sessions WITH (security_barrier) AS
SELECT id, workspace_id, source_type, state, file_count, created_at, updated_at
FROM import_sessions WHERE current_setting('app.instance_admin',true) = 'on';

CREATE VIEW admin_ingestions WITH (security_barrier) AS
SELECT id, workspace_id, state, created_at, updated_at
FROM ingestions WHERE current_setting('app.instance_admin',true) = 'on';

-- 管理员视图只读：不管部署时把表权限授得多宽，经视图写入都会被拒绝。
CREATE FUNCTION admin_views_read_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION '% is read-only', TG_TABLE_NAME USING ERRCODE = '42501';
END
$$;
CREATE TRIGGER read_only INSTEAD OF INSERT OR UPDATE OR DELETE ON admin_jobs FOR EACH ROW EXECUTE FUNCTION admin_views_read_only();
CREATE TRIGGER read_only INSTEAD OF INSERT OR UPDATE OR DELETE ON admin_ai_runs FOR EACH ROW EXECUTE FUNCTION admin_views_read_only();
CREATE TRIGGER read_only INSTEAD OF INSERT OR UPDATE OR DELETE ON admin_usage_counters FOR EACH ROW EXECUTE FUNCTION admin_views_read_only();
CREATE TRIGGER read_only INSTEAD OF INSERT OR UPDATE OR DELETE ON admin_audit_events FOR EACH ROW EXECUTE FUNCTION admin_views_read_only();
CREATE TRIGGER read_only INSTEAD OF INSERT OR UPDATE OR DELETE ON admin_model_connectors FOR EACH ROW EXECUTE FUNCTION admin_views_read_only();
CREATE TRIGGER read_only INSTEAD OF INSERT OR UPDATE OR DELETE ON admin_connector_requests FOR EACH ROW EXECUTE FUNCTION admin_views_read_only();
CREATE TRIGGER read_only INSTEAD OF INSERT OR UPDATE OR DELETE ON admin_import_sessions FOR EACH ROW EXECUTE FUNCTION admin_views_read_only();
CREATE TRIGGER read_only INSTEAD OF INSERT OR UPDATE OR DELETE ON admin_ingestions FOR EACH ROW EXECUTE FUNCTION admin_views_read_only();

-- 管理员对任务只有两个写操作（adminRetryJob、adminCancelJob），只能经由这个函数：
-- 只改状态、次数、下次运行时间、租约与错误码，不碰 payload；只允许 failed → queued（重试）与
-- queued/retry_wait/running/blocked → cancelled（取消）。找不到任务返回空集（接口回 404），状态不允许时报 55000（接口回 409）。
CREATE FUNCTION admin_job_action(p_job_id uuid, p_action text) RETURNS SETOF admin_jobs
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE
  v_ws uuid;
  v_state text;
  v_prev text := current_setting('app.workspace_id', true);
BEGIN
  IF current_setting('app.instance_admin', true) IS DISTINCT FROM 'on' THEN
    RAISE EXCEPTION 'admin_job_action requires an instance admin session' USING ERRCODE = '42501';
  END IF;
  IF p_action IS NULL OR p_action NOT IN ('retry', 'cancel') THEN
    RAISE EXCEPTION 'unknown admin job action: %', p_action USING ERRCODE = '22023';
  END IF;
  SELECT j.workspace_id INTO v_ws FROM jobs j WHERE j.id = p_job_id;
  IF NOT FOUND THEN
    RETURN;
  END IF;
  PERFORM set_config('app.workspace_id', v_ws::text, true);
  SELECT j.state INTO v_state FROM jobs j WHERE j.id = p_job_id FOR UPDATE;
  IF (p_action = 'retry' AND v_state <> 'failed')
     OR (p_action = 'cancel' AND v_state NOT IN ('queued', 'retry_wait', 'running', 'blocked')) THEN
    RAISE EXCEPTION 'job in state % cannot be %', v_state, p_action USING ERRCODE = '55000';
  END IF;
  IF p_action = 'retry' THEN
    UPDATE jobs SET state = 'queued', attempt = 0, next_run_at = now(), lease_token = NULL, lease_expires_at = NULL,
                    error_code = NULL, updated_at = now()
    WHERE id = p_job_id;
  ELSE
    UPDATE jobs SET state = 'cancelled', lease_token = NULL, lease_expires_at = NULL, updated_at = now()
    WHERE id = p_job_id;
  END IF;
  PERFORM set_config('app.workspace_id', COALESCE(v_prev, ''), true);
  RETURN QUERY SELECT * FROM admin_jobs WHERE id = p_job_id;
END
$$;
REVOKE ALL ON FUNCTION admin_job_action(uuid, text) FROM PUBLIC;

-- 连接器协议请求没有工作区上下文：认证中间件把连接器令牌的 SHA-256（小写十六进制）写进 app.connector_token_hash，
-- 只能查到令牌对应的那一个连接器；拿到 workspace_id 后再按常规设置 app.workspace_id（ADR-011）。
CREATE POLICY connector_token_lookup ON model_connectors FOR SELECT
USING (token_hash = NULLIF(current_setting('app.connector_token_hash',true),''));

COMMIT;
