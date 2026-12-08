#!/usr/bin/env bash
# 用 Codex（只读、新会话）审核 BASE...HEAD 的改动，结果是符合 schema.json 的 JSON。
#
#   review.sh <base> <round> [contract] [focus]
#     base      比较基点，如 origin/main；收口复核时是第 4 轮受审的提交
#     round     第几轮（1–8），或 closing（最后一轮之后的收口复核，只审 base..HEAD 的修复差异，不算一轮），
#               或 whole（不算一轮的整体再复核：受审以后有非干净的合并，或按新 ADR 复核；base 用 origin/main，整个范围的高、中级问题都阻塞）
#     contract  这次改动要满足的合同，如“T032 的验收：……”；默认读 .ai/state.json 的 current_task 在任务表里的 acceptance
#     focus     本轮重点，如“上一轮之后的修复提交：abc123..def456”
#
# 结果写到 reports/runtime/codex-review-<时间>-r<轮>.<随机后缀>/：review.json（结论）、prompt.md（发出的提示词）、codex.log（过程）。
# 审核在只含入库文件的临时工作树里进行（不含 .claude/settings.local.json、.venv、reports/runtime），
# Codex 进程去掉 GH_TOKEN，它执行的命令只继承最基本的环境变量，沙箱只读。
# 审核力度默认 xhigh；只动界面与文案的改动可以设 ZC_REVIEW_EFFORT=high（见 SKILL.md 规则 7）。
set -euo pipefail

base=${1:?用法：review.sh <base> <round> [contract] [focus]}
round=${2:?需要轮次}
repo=$(git rev-parse --show-toplevel)
skill="$repo/.claude/skills/codex-review"
head=$(git -C "$repo" rev-parse HEAD)
base_sha=$(git -C "$repo" rev-parse "$base")

contract=${3:-}
if [[ -z "$contract" ]]; then
  contract=$(python3 -I - "$repo" <<'PY'
import json, sys
from pathlib import Path
repo = Path(sys.argv[1])
task = json.loads((repo / '.ai/state.json').read_text(encoding='utf-8')).get('current_task')
tasks = {t['id']: t for t in json.loads((repo / 'tasks/BACKLOG.json').read_text(encoding='utf-8'))}
print(f"{task} {tasks[task]['title']}：{tasks[task]['acceptance']}" if task in tasks else '见提交信息与 PR 描述')
PY
)
fi
if [[ "$round" == closing ]]; then
  round_text="This is the closing check after the last review round, not a new round. Review only the repair diff (the target range): are these repairs correct, and do they introduce any new high or medium defect in the code they touch?"
  focus=${4:-'Report only defects in this diff or regressions it causes. Anything else you notice goes to follow_ups.'}
elif [[ "$round" == whole ]]; then
  round_text="This is a re-check of the whole change set (the target range), not a new round: a merge after the last review brought changes in, or a stopped review is checked against a new ADR. Review the whole target range, not only recent repairs. Every high or medium defect anywhere in it blocks the merge."
  focus=${4:-'Review the whole change set.'}
elif [[ "$round" =~ ^[1-8]$ ]]; then
  round_text="Review round $round of at most 8."
  focus=${4:-'Review the whole change set.'}
else
  echo "round 只能是 1–8、closing 或 whole" >&2
  exit 2
fi
effort=${ZC_REVIEW_EFFORT:-xhigh}
case "$effort" in high|xhigh) ;; *) echo "ZC_REVIEW_EFFORT 只能是 high 或 xhigh" >&2; exit 2 ;; esac

stamp=$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "$repo/reports/runtime"
# 每次调用一个独有的目录：并行跑两份独立审核时不会互相覆盖（R6-06）
out=$(mktemp -d "$repo/reports/runtime/codex-review-$stamp-r$round.XXXXXX")
work=$(mktemp -d "${TMPDIR:-/tmp}/codex-review.XXXXXX")
cleanup() {
  git -C "$repo" worktree remove --force "${work:?}/tree" >/dev/null 2>&1 || true
  rm -rf "${work:?}"
}
trap cleanup EXIT
git -C "$repo" worktree add --detach -q "$work/tree" "$head"

python3 -I - "$skill/prompt.md" "$out/prompt.md" "$base_sha" "$head" "$round_text" "$focus" "$contract" <<'PY'
import sys
src, dst, base, head, round_text, focus, contract = sys.argv[1:8]
text = open(src, encoding='utf-8').read()
for key, value in {'BASE': base, 'HEAD': head, 'ROUND_TEXT': round_text, 'FOCUS': focus, 'CONTRACT': contract}.items():
    text = text.replace('{{' + key + '}}', value)
open(dst, 'w', encoding='utf-8').write(text)
PY

status=0
env -u GH_TOKEN timeout 3600 codex exec \
  -C "$work/tree" -s read-only --ephemeral \
  -c "model_reasoning_effort=\"$effort\"" \
  -c 'shell_environment_policy.inherit="core"' \
  --output-schema "$skill/schema.json" \
  -o "$out/review.json" - <"$out/prompt.md" >"$out/codex.log" 2>&1 || status=$?

{
  echo "base=$base_sha"
  echo "head=$head"
  echo "round=$round"
  echo "effort=$effort"
  echo "exit=$status"
  grep -m1 -E '^model:' "$out/codex.log" || true
} >"$out/meta.txt"

if [[ $status -ne 0 || ! -s "$out/review.json" ]]; then
  echo "Codex 审核没有完成（退出码 $status），见 $out/codex.log" >&2
  exit 1
fi
python3 -I - "$out/review.json" <<'PY'
import json, sys
r = json.load(open(sys.argv[1], encoding='utf-8'))
counts = {s: sum(f['severity'] == s for f in r['findings']) for s in ('high', 'medium', 'low')}
print(f"verdict={r['verdict']} high={counts['high']} medium={counts['medium']} low={counts['low']} follow_ups={len(r.get('follow_ups', []))}")
PY
echo "$out/review.json"
