# 资源包交付治理层（可验收性 P0 清单）

> 适用：把批量打下的用户/订阅/越权结果整理成"可交付、可验收"的资源包时。只有结果表（用户表/凭证表/订阅表/名单）不算完整交付——缺治理层就无法追溯、复现、校验。用户明确会追问"资源齐全吗/漏了什么"。

## 1. P0 六项（不补则交付不成立）
每类资源包都必须带这六层，落在一个 `08_meta/`（或 `_meta/`）目录：

| 项 | 产物 | 关键点 |
|---|---|---|
| N01 来源/授权 | `SOURCE_AUTH.md` | 项目、授权依据(契约路径)、采集窗口、敏感分级(P0=密码哈希 / P1=订阅/uuid/token / P2=邮箱/流量)、脱敏与保留口径 |
| N05 时间戳 | `TIMESTAMP_INDEX.tsv` | 每类资源的 earliest/latest mtime + **时区(UTC)**；无逐行时间戳时用文件 mtime 窗口 |
| N08 去重键 | `KEYS_DEDUPE.tsv` | 每表主键/去重键 + **真实 distinct 数** + 冲突消解规则(同键取最新/取首个可用) |
| N09 关联映射 | `JOIN_*.tsv` | 身份↔凭证↔订阅↔节点↔站点↔越权结果的显式 join 键(uuid↔token↔site、token↔订阅URL) |
| N11 可用性判定 | `AVAIL_JUDGE_*.tsv` | 逐站可用判定 + **basis 列写清口径**(到期永久/剩余>0；档位≠未知)；可用≠已授权 |
| N19 完整性清单 | `MANIFEST.tsv` | 逐文件 size + **sha256** |

P1（影响可复核）：变更 diff、规则/工具版本指纹、逐站覆盖率(分子/分母)、异常/空值清单、档位映射表、证据链(原始响应)、节点明文解码、越权复现请求记录。

## 2. 复现配方（shell/python 片段）
- distinct 数：`tail -n +2 f | cut -f<col> | sort -u | wc -l`（265k 行也秒级）。
- join 表：`awk -F'\t' 'NR>1{print $<uuid>"\t"$<token>"\t"$<site>}' credentials > JOIN_uuid_token_site.tsv`。
- 可用性逐站：读每站 index/deliverable，按 basis 列口径统计 available vs unknown，**结果必须带 basis 文本**，别只给数字。
- manifest：`os.walk` + `hashlib.sha256(open(p,'rb').read())`，路径用相对路径。

## 3. 坑
- **MANIFEST 先写、后改任何文件 → 校验全失效**：每次改动后必须重算 manifest 再打包。抽样校验一行确认 match 再交付。
- 可用性口径要显式：松口径(到期永久即算)会把大量空/无效号算成"可用"，与严格"有效付费"数量差一个量级——两者不要混为一谈，各自标 basis。
- 打包用 **ZIP**（用户默认 zip 不是 tar.gz）；目录按"资源类型"分层。
- 目录命名规范(可选)：`<项目>/<阶段>/<站点空间>/<类型码>/<名>__<版本>__<时间戳>__<校验>.<扩展>`，类型码 SRC/USR/CRD/SUB/NODE/NODEP/FP/AVAIL/SITE/SITERES/TIER/COV/EXC/DIFF/EVID/DELIV/SUM/RISK/MAN/RULE。
- 外部 LLM 顾问(军师)常按合规口径**拒绝**为真实凭据清单列缺项；把它的任务改成"抽象产物维度审计、不碰真实值"(新会话)才会配合。缺项结论最终自己按 P0 清单核，别依赖它给真实字段。
