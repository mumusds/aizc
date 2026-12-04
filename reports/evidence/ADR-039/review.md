# ADR-039 审核记录

审核者 Codex（只读）。改合同（`contracts/openapi.yaml`、`contracts/examples.json`、`contracts/requirements.json`、`contracts/i18n`），审核强度 xhigh，由人合并；规则见 `.claude/skills/codex-review/SKILL.md`。

分支 `agent/t015-adr`，从 `main`（`5537c79`）拉出。

## 验证

每轮修复后都跑以下检查，最后一次在 `cbccc6f` 上：

- `.venv-docs/bin/python scripts/verify.py` 的六档：docs（547 通过）、reference、design、db、prototype、manifest，全部 PASS；
- `scripts/gen_docs.py --check`，退出码 0；
- `scripts/check_contract_adr.py --base origin/main`：合同改动都有 ADR。

生成内容的九个反例逐条核对过：在内存里去掉其中一条规则，只有对应的那个反例变成合法。把允许的可选字段都写出来的正例也核对过：任何一个字段被禁止，它都会失败。

## 各轮

| 轮 | 审核的提交 | 高 | 中 | 原始结果（`reports/runtime/` 下）与 SHA-256 |
|---|---|---|---|---|
| 1 | `5537c79...98e287d` | 3 | 2 | `codex-review-20261203T202509Z-r1.461lp4`，`5212e870ab71c0852cb04a42cbc6acdb23f1134bf5f9ce508f8d2c181dd258fe` |
| 2 | `5537c79...73d4c5f` | 2 | 3 | `codex-review-20261203T203113Z-r2.Ezuafa`，`a9c30aa998bfac8c5922c0f0f142e6711423c6846b0b7328b028b1c56a2b6d00` |
| 3 | `5537c79...89f7e0a` | 2 | 2 | `codex-review-20261203T204418Z-r3.81MOLs`，`d10881e700b66368555ce556d0fc0b2255c438eaf67a864b16175ffb1a6de177` |
| 4 | `5537c79...d0cb634` | 1 | 2 | `codex-review-20261203T205644Z-r4.5VdGLS`，`4b8c45a7dffd8fca22d1a4d63a73fc495df37d8f0a83ae16904c199632ced439` |
| 5 | `5537c79...49a3804` | 1 | 2 | `codex-review-20261203T210815Z-r5.FeJfkh`，`60e25d6e5af8f796ed13749dd51647b30592016df5a3bb248c7bc5ddb3ad1df5` |
| 6 | `5537c79...d8dde9c` | 0 | 2 | `codex-review-20261203T212045Z-r6.JL87Fi`，`d96258a100b41cfb3ebcb82a9e014dc1e4b5d6c68f075929a79bc98607c76b77` |
| 7 | `5537c79...b16fd22` | 1 | 2 | `codex-review-20261203T213414Z-r7.rQ3yUA`，`2772622f9bd0c1c9e68e4eda2d1623d668dfd168f72461d8561694a23e5f9473` |
| 8 | `5537c79...e9b509e` | 1 | 2 | `codex-review-20261203T214544Z-r8.rwaFQE`，`5a98994c5eb47349ca8abbefbf8718f783dce561d4a1c48edf3eb2b1ffd1083b` |
| 收口复核 | `e9b509e...cbccc6f` | 0 | 0 | `codex-review-20261203T215737Z-rclosing.ZHzSIs`，`9c69eba7af7e96b0e9fd02cba3f184ef95468f5d712cf4be245b9c21d0bf81a7` |

高、中级条数依次是 5、5、4、3、3、2、3、3；第 8 轮是上限，收口复核 0，审核结束。各轮的处理见对应的提交信息（`73d4c5f`、`89f7e0a`、`d0cb634`、`49a3804`、`d8dde9c`、`b16fd22`、`e9b509e`、`cbccc6f`）。

## 收窄与写明的边界

- **策略**：第 1、2 轮的意见都在“派生文章不比来源宽”这一条上。比较策略值、比较显式与否、一次性比较，都能找到新的漏洞。最后收窄为：引用了资源的生成文章一律显式 `disabled`，由使用者自己放开。
- **写明的边界**：
  - `disabled` 仍在本机做嵌入与重排（docs/12，D15）；
  - 放开文章是使用者对这篇文章本身的授权，之后来源收紧不回头约束它。
- **其余各轮**：都是请求边界与验收的补全。包括并发重放、来源在 202 之后消失、明文密钥检查、只收藏网址等冲突选项、附件、U+0000、永久删除时清理载荷、补建正文版本的归属；每一条都写进了 OpenAPI 或验收，反例也逐条核对过。
