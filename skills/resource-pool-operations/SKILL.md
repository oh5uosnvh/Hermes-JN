
---
name: resource-pool-operations
description: 通用资源池运营与验证骨架 —— 把「一堆凭据 / 账号 / 邮箱 / 设备」当可运营的池来管：先盘点存量，再按三层可用性判活，用生命周期状态机落池，用额度与并发纪律保命，用证据与隐私门禁收工。覆盖 AI API 凭据、邮箱/测试账号池、矿机设备队列三类资源，同一套骨架可平移到任何资源集合。适用于自有、明确授权或完全合成的资源。
whenToUse: 资源池,池运营,挖矿,矿机,养号,账号池,邮箱池,扫key | 验活,批量验活,额度,额度查询,池,批次,脏数据,存量盘点,复查,入池,退役 | API key,模型清单,假阳性,分级,判据,门禁,落盘,复查周期,并发限流,证据分级
role: ops
enabled: true
---

# 通用资源池运营

> 一句话：**池的价值不在「有多少条」，在「有几条能直接用」**——判活的全部功夫都在「把假阳性从分子里剔出去」。
> 本技能的判据、阈值与血案与平台无关：路径一律写 `[TOOLS_DIR]` / `[RUNS_DIR]` / `$WORKSPACE`，命令写跨平台形式，确有平台差异处并排两行；凭据一律占位 `[API_KEY]` / `[ACCOUNT]` / `[MAILBOX]` / `[TOKEN]`。
> 全篇占位符：`RUN_ID`、`RESOURCE_TYPE`、`POOL_OR_TENANT_ID`、`INPUT_REF`、`RESULT_DIR`、`ITEM_ID`、`EVIDENCE_FILE`、`ENDPOINT`、`API_KEY`、`ACCOUNT`、`MAILBOX`、`TOKEN`、`SECRET_REF`、`REVIVE_AFTER`、`N`。
> 说明文字与报告用简体中文；字段名、枚举值和代码标识保持稳定。

## 目标与适用边界

以可重复、可审计的生命周期流程维护三类资源：AI API 凭据、邮箱/测试账号、矿机设备。只接纳自有或明确授权的资源、沙箱租户、官方接口和合成 fixture。对来源不清的项目先隔离（`lifecycle_status=QUARANTINED`、`entry_flag=SOURCE_UNVERIFIED`），不尝试登录或消费。

本 Skill 不承载具体密钥、账号、邮箱、地址、钱包、矿池、目标主机、用户标识、历史产量/余额或个人信息。外发前只保留占位符、Schema、合成测试样本和可迁移的方法。

边界之外的事交给别的技能：**池怎么找出来** → `recon-grammar`；**拿到 key 之后怎么分级与证明可达** → `credential-pool-ops`；**数据值不值得收、算不算成果** → `scoring-and-evidence`；**长流程怎么不把自己搞死** → `ops-discipline`。

## 流程方法

端到端六段 + 一段跨平台注意。**每段的产物是下一段的输入**，上一段给不出产物就不要往下走。

### 0.1 核心原则

1. **先盘点已持有的资源，再决定是否引入新资源。** 按已有库存、有效状态、复查期限和成本排序，避免重复采集与重复测试。
2. **功能证据优先于表面状态。** HTTP 200、可见模型目录、设备进程存在、账号记录存在，都不是最终可用性结论；使用对应资源的最小、授权、低副作用验证。
3. **区分永久失效与暂态/可恢复状态。** 余额不足、限流、模型不匹配、网络故障、设备维护都不能混记为凭据无效或资源报废。
4. **结果须有来源、时间、证据和下一步。** 成功后入库，失败写明原因与重试条件；无证据不标记完成。
5. **秘密最小暴露。** 明文仅在受控秘密管理器内，日志、CSV、聊天和报告只记录 `secret_ref` 与不可逆的带盐指纹。
6. **机械门禁优先于口头收尾。** `remaining` 为空、计数守恒、证据覆盖达标、隐私扫描通过、预算核销完成后，才可标记完成。

### 0.2 输入契约

每次运行需提供（下方 YAML 为**示意模板**，使用时须把 `A | B` 式候选替换为单一业务值；本仓库未内置 YAML 解析器）：

```yaml
run_id: RUN_ID
resource_type: ai_key | mailbox | test_account | miner
scope_ref: POOL_OR_TENANT_ID
input_ref: FILE_OR_VAULT_REF
result_dir: RESULT_DIR
mode: inventory | verify | reconcile | operate | report
max_items: N
max_parallel: N
timeout_seconds: N
retry_budget: N
redaction_profile: strict
```

缺少必填项时将**运行级** `run_status` 设为 `BLOCKED_INPUT`，写明缺失字段；不创建虚构资源记录、不推测秘密或扩大范围。将结果写入任务专属 `RESULT_DIR`（开工先把它显式指向工作区根下的子目录，例如 `$WORKSPACE/runs/<任务名>/`，**不要依赖系统默认临时目录**）。

### 1. 初始化与盘点

- 生成 `RUN_ID`，记录开始时间、工具版本、数据来源、批准范围、预算与输出目录。
- 读取既有库存、历史结果、隔离清单与待复查队列；先复核到期项目，再处理新输入。
- 为每条资源保留稳定 `item_id` 和来源谱系；重复项合并，不覆盖历史观测。

### 2. 规范化与秘密隔离

- 解析输入到统一记录 Schema；原始秘密不复制到普通工作文件。
- 生成 `secret_ref` 和带盐 HMAC 指纹；盐单独保管。低熵密码不使用裸哈希。
- 格式错误、字段冲突进入 `lifecycle_status=ERROR`、`result_code=ERROR`、`reason_code=PARSE_ERROR`、`entry_flag=PARSE_ERROR`；来源缺失或授权依据待核进入 `lifecycle_status=QUARANTINED`、`health_classification=UNKNOWN`、`reason_code=SOURCE_UNVERIFIED`、`entry_flag=SOURCE_UNVERIFIED`（授权依据待核时 `entry_flag=OWNER_UNVERIFIED`）。隔离项不进入验证或资源池；补齐来源证据后从 `QUARANTINED` 转 `NORMALIZED` 并清空 `entry_flag`，否则保持隔离或经记录后 `RETIRED`。不得静默丢弃。

### 3. 分层验证

**可用性必须分三层验，三层不可互相代替：**

```text
能连   L1  TCP/握手成功、端点可达、账号记录存在            ← 只证明对端在侦听
能用   L2  完成一次真实业务请求，响应含该类资源的真实业务字段   ← 唯一算「可用」的层
高质量 L3  不触发风控、可连续复用、计量落点明确（额度/权限/scope） ← 区分「能用」与「够用」
```

只按 L1/L2 判「可用」的**实测假阳性率 67%**：HTTP 200、账号信息类接口 200 全落在假阳性里；**欠费账号在只读的模型清单接口照样返 200**（出处：`credential-pool-ops` 四层验活与假阳性治理）。**验活必须固定走直连口径**——同一条无效凭据在不同通道报不同错误码（中转侧与直连侧是两套错误码体系），换通道等于换判据，跨通道对比得出的结论不成立。

按风险从低到高：离线格式检查 → 合成 fixture → 官方只读状态接口 → 必要时最小功能验证。功能验证须有预算、明确目标、最少请求和可停止条件。

#### AI API 凭据

- 记录 `provider_guess`、`endpoint_ref`、`model_compatibility`、`auth_state`、`quota_state`、最近验证时间与证据引用。
- 模型目录只说明可见能力，不证明额度或生成能力。功能测试应使用低成本、无敏感内容的短请求，记录返回结构及实际用量。
- **「剩余次数 = -1」不代表无限。** 实测存在显示 `-1`、但第一次查询就报额度耗尽的账号（该字段对高等级账号恒返 `-1`，属「不适用」信号，不是「不限量」）。额度只能靠**真发一次最小业务请求**来判，不能靠读字段。
- `health_classification` 可记 `PAID_OK`、`FREE_ONLY`、`NO_FUNDS`、`DEAD`、`RATE_LIMITED`、`MODEL_MISSING`、`ENDPOINT_UNAVAILABLE`、`UNKNOWN`；对应的生命周期、健康档位和原因码按下方映射分别落入 `lifecycle_status`、`health_classification`、`reason_code`。
- `NO_FUNDS` 是可恢复状态（`lifecycle_status=DEFERRED`、`reason_code=QUOTA_EXHAUSTED`）；`RATE_LIMITED` 按服务端重试时间退避；模型不存在时更换已公布的兼容模型再判；只有可重复的确定性认证拒绝才归 `health_classification=DEAD`，并记录 `lifecycle_status=INVALID`、`result_code=INVALID`、`reason_code=AUTH_INVALID`。
- 厂商识别按最具体格式优先，宽泛前缀作为最后兜底；未知类型进入人工复核。

#### 邮箱与测试账号

- 记录所有者/授权依据、用途、创建来源、验证方式、恢复流程、到期时间和撤销方法。缺少授权依据时隔离。
- 仅对自有测试邮箱发送专用测试信，验证一次认证、收件与恢复路径；不得读取或保存无关个人邮件、验证码正文或他人数据。
- 需要验证邮件可达性时，检查预期文件夹（如 Inbox、Junk/Spam），仅记录消息到达状态与时间，不保留正文或验证码。
- 连接异常与限流分别分类；降低并发并遵循退避，不因暂态错误更换或淘汰账号。
- `health_classification` 档位（邮箱）：`CONSENT_PENDING` → `OWNER_VERIFIED` → `ACTIVE` / `DEGRADED` → `DISABLED` / `EXPIRED`；`lifecycle_status` 独立记录（如 `VERIFIED` / `DEFERRED` / `INVALID`），两者不得互相顶替。只在授权测试邮箱投递并核对指定测试消息；只记录到达状态与时间，不读取其他邮件、验证码正文。refresh token 只以 `secret_ref` 形式引用，不读取其内容、不复制明文。授权撤销后停止任务并按保留策略删除副本。

#### 矿机设备与运维

- 只纳入自有或明确授权的设备、矿池账户和钱包；钱包私钥仅存在秘密管理器。
- 先静态校验配置与固件，再读取只读遥测，随后单设备短时健康测试，最后按批次扩容。
- 记录在线率、有效算力、拒绝率、温度、功耗、风扇/供电告警、网络稳定性、固件版本、维护事件及测量窗口。
- **本节为通用矿机运维设计建议，当前没有矿机项目专属日志、收益账本或设备实测证据支撑文中任何具体阈值**；设备参数、温度/拒绝率/收益阈值均须由部署方按厂商资料与本地观测自行标定。
- 收益与成本必须逐项拆分记录，不得合并成单一「收益」字段：

```text
realized_revenue     已实现收入（矿池已结算到账，绑定结算窗口）
estimated_revenue    估算收入（未结算，按当前难度/算力折算）
pool_fee             矿池手续费
energy_cost          电力成本
hosting_cost         托管/场地成本
depreciation         设备折旧
net_realized   = realized_revenue  - (pool_fee + energy_cost + hosting_cost + depreciation)
net_estimated  = estimated_revenue - (pool_fee + energy_cost + hosting_cost + depreciation)
```

- 上述每个字段都必须绑定同一套口径，缺任一项不得合并计算：① 同一计量窗口；② 计价币种；③ 汇率来源与取值时间点；④ 难度/算力测量窗口；⑤ 折旧周期；⑥ 估算误差（区间或置信度说明）。估算值不得标为已实现；窗口或币种不一致时不合并计算。
- 由部署方显式配置温度、拒绝率、离线窗口与最低收益阈值；触发阈值时停止扩容并隔离异常设备，人工复核后恢复。

### 4. 分类、入库与复查（状态机）

状态之间只能按下列**条件转换表**迁移，禁止跳步或使用未列出的箭头：

| 当前状态 | 允许迁移到 | 触发条件 |
|---|---|---|
| `NEW` | `NORMALIZED` | 已完成解析与去重、字段规范、拿到稳定 `item_id` |
| `NEW` | `ERROR` | 解析即失败（`reason_code=PARSE_ERROR`、`entry_flag=PARSE_ERROR`） |
| `NORMALIZED` | `VERIFYING` | 进入验证队列 |
| `NORMALIZED` | `QUARANTINED` | `entry_flag=SOURCE_UNVERIFIED` 或 `OWNER_UNVERIFIED`（来源/授权依据待核） |
| `NORMALIZED` | `ERROR` | 解析后仍字段冲突（`reason_code=PARSE_ERROR`、`entry_flag=PARSE_ERROR`） |
| `NORMALIZED` | `RETIRED` | 输入被治理否决且无需保留（记录原因与操作者） |
| `VERIFYING` | `VERIFIED` / `PARTIAL` / `DEFERRED` / `INVALID` / `ERROR` | 验证结束，按结果落对应状态（见下方落位规则） |
| `VERIFIED` | `POOLED` / `RETIRED` | 入池，或复核后退役 |
| `PARTIAL` | `POOLED` / `DEFERRED` / `RETIRED` | 部分可用：补验成功可入池，暂态则延期，否则退役 |
| `DEFERRED` | `VERIFYING` / `RETIRED` | 到达 `next_check_at` 且重试预算未耗尽 → 复验；预算耗尽或不再需要 → 退役 |
| `INVALID` | `VERIFYING` / `RETIRED` | **仅在有新证据或来源变化时**重新复核；否则退役 |
| `ERROR` | `VERIFYING` / `RETIRED` | 修正解析/网络问题后复验；否则退役 |
| `QUARANTINED` | `NORMALIZED` / `RETIRED` | 补齐来源/授权证据并清空 `entry_flag`；或确认不可信后退役 |
| `POOLED` | `RETIRED` | 资源离开在用池（到期/耗尽/人工下架） |
| `RETIRED` | `VERIFYING` | 新批次复核时**生成新的验证事件**，不覆盖历史事件 |

落位规则（`VERIFYING` 结束时的分派）：

```text
功能验证通过且档位达标           -> VERIFIED   （reason_code=FUNCTIONAL_PROBE_PASS）
部分可用 / 缺部分兼容模型         -> PARTIAL    （reason_code=MODEL_MISSING 等）
暂态失败（限流/欠费/网络/待授权） -> DEFERRED   （带 next_check_at 与 retry_budget）
确定性认证拒绝                   -> INVALID    （reason_code=AUTH_INVALID）
解析/响应异常无法判定             -> ERROR      （reason_code=PARSE_ERROR / EMPTY_OR_MALFORMED_RESPONSE）
```

硬约束：

1. **`INVALID` 不得直接进入 `POOLED`。** 唯一出口是 `VERIFYING`（有新证据/来源变化时复核）或 `RETIRED`；任何入池都必须先经 `VERIFYING` 得到 `VERIFIED`/`PARTIAL`。
2. **`DEFERRED` 必须带 `next_check_at`（ISO8601）与有限重试预算 `retry_budget`**；预算用尽仍不可判定则转 `RETIRED`，禁止无限重试。
3. **`RETIRED` 是保留，不是删除。** 退役项保留全部历史事件与 `item_id`；重新复核时**生成新的验证事件（新 `event_id`）**，旧事件不可改写。
4. **`POOLED` 是「已入池处置结果」，不是健康档位。** 它只出现在 `lifecycle_status`，不得与 `health_classification`（`PAID_OK`、`FREE_ONLY`、`ONLINE` 等）混用。
5. **入池资格**：只有 `VERIFIED` 与 `PARTIAL` 可转 `POOLED`；`DEFERRED` 只能延期（带 `next_check_at`），不得入池；`INVALID`、`ERROR` 只能复验或退役，不得入池。
6. 每次迁移都必须落一条**追加式事件**：`lifecycle_status`、观测时间、来源、证据、判定代码（`reason_code`/`result_code`）、下一步 `next_action`。移除/淘汰需有原因、操作者与可恢复期限。
7. 对需要复查的资源设置提醒；复查只重跑对应最小验证，不无差别重测全池。

### 5. 失败分类与重试

下表「`reason_code`」列即第三层原因码取值；`NO_FUNDS` 与 `QUOTA_EXHAUSTED` 同属余额/额度不足，写入时择一记录，并在 `health_classification` 标 `NO_FUNDS`。

| `reason_code` | 含义 | 后续动作 |
|---|---|---|
| `AUTH_INVALID` | 确定性认证失败 | 留错误类别，不留秘密原文；复核来源后归档 |
| `NO_FUNDS` / `QUOTA_EXHAUSTED` | 凭据有效但余额/额度不足 | 保留为可恢复项，按计划复查 |
| `RATE_LIMITED` | 请求频率受限 | 遵循 `Retry-After`，指数退避，重试预算用尽则延期 |
| `MODEL_OR_FEATURE_UNAVAILABLE` | 资源/功能不兼容 | 查官方兼容清单或 fixture，不判身份凭据失效 |
| `NETWORK_OR_PROVIDER_ERROR` | 网络、DNS、TLS 或上游异常 | 记录阶段与出口类别；有限复测或延期 |
| `EMPTY_OR_MALFORMED_RESPONSE` | 空响应、截断或解析失败 | 检查编码、Content-Type、版本和样本，再离线重解析 |
| `MAILBOX_CONNECTION_LIMIT` | 邮件服务连接限制 | 降并发、退避；不更换凭据来规避限制 |
| `MINER_DEGRADED` | 设备指标越过阈值 | 停止扩容、隔离设备、检查散热/供电/网络/固件 |

禁止无限重试，禁止以轮换账号、代理或身份绕过服务限制。

### 6. 进度文件与完成门禁

每轮维护 `progress.json`：

```json
{
  "run_id": "RUN_ID",
  "round": 1,
  "total_items": 10,
  "processed": 7,
  "verified": 3,
  "partial": 1,
  "deferred": 1,
  "invalid": 1,
  "error": 1,
  "skipped": 1,
  "pending_count": 2,
  "remaining": ["ITEM_ID_008", "ITEM_ID_009"],
  "remaining_stages": {"ITEM_ID_008": "VERIFYING", "ITEM_ID_009": "NEW"},
  "pooled": 4,
  "evidence_coverage_numerator": 6,
  "evidence_coverage_denominator": 7,
  "privacy_scan": "PENDING",
  "budget": {"planned": "BUDGET", "actual": "BUDGET"},
  "gate": "FAIL"
}
```

计数公式（结果桶互斥，必须整除）：

```text
total_items    = processed + skipped + pending_count
processed      = verified + partial + deferred + invalid + error
pending_count  = len(remaining)
```

- `pooled` 是 `processed` 中**已入池处置**的**子集**（`pooled ⊆ VERIFIED ∪ PARTIAL`），因此**不参与**上面两条求和，否则重复计数。
- `remaining` **只放 `item_id`**；阶段信息放 `remaining_stages`（`item_id → lifecycle_status`）或条目的 `next_action`，不得与 `item_id` 混放在同一数组。
- `evidence_coverage_numerator` = 已处理项中**证据可读且可与 `item_id` 匹配**的条数；`evidence_coverage_denominator` = 需要证据的已处理项数。分母为 0 时两者写作 `null`（或 `"N/A"`），**不得用 `0/0` 表示通过**。

整数算例（自洽）：

```text
total_items = 10
verified=3, partial=1, deferred=1, invalid=1, error=1  ->  processed = 7
skipped = 1, pending_count = 2                          ->  10 = 7 + 1 + 2   ✓
                                                            7  = 3+1+1+1+1     ✓
pooled = 4    （processed 中已入池处置的子集：3 个 verified + 1 个 partial）
evidence_coverage_numerator/denominator = 6/7
```

#### 完成门禁（gate）

**当前未提供实现脚本** —— 本节只给规则表与伪代码，任何报告不得声称 gate 脚本已执行。`gate` 只取 `PASS | FAIL`；`privacy_scan` 只取 `PASS | FAIL | PENDING`。

gate 必填字段（缺任一即 `FAIL`）：

| 字段 | 含义 |
|---|---|
| `item_id` | 稳定条目 ID |
| `lifecycle_status` | 生命周期状态（单一枚举值） |
| `reason_code` | 判定代码（本次原因） |
| `observed_at` | 观测时间（ISO8601） |
| `source_ref` | 来源引用 |
| `evidence_ref` | 证据引用（须可读、可匹配 `item_id`） |
| `next_action` | 下一步：`NONE` \| `RECHECK_AT:<ISO8601>` \| `RETIRED` |

gate 判定规则（全部通过才 `PASS`）：

1. `pending_count == len(remaining)`；
2. `total_items == processed + skipped + pending_count` 且 `processed == verified + partial + deferred + invalid + error`（计数守恒）；
3. `evidence_coverage_denominator > 0`；为 `0` 时须写 `null`/`N/A`，且**不得判为通过**；
4. 每个需要证据的已处理项都有可读、能与 `item_id` 匹配的 `evidence_ref`；
5. `privacy_scan == PASS`（`PENDING` 视为未通过）；
6. `remaining` 为空；
7. 已完成项（`VERIFIED`/`PARTIAL`/`INVALID`/`ERROR`/`RETIRED`）的 `next_action` 为 `NONE` / `RECHECK_AT:<ISO8601>` / `RETIRED` 三种之一，**不得重新计入 `pending_count`**。

任一条件不满足则 gate 为 `FAIL`，并列出具体失败项。

伪代码（示意，**尚未实现**）：

```text
function gate(progress, items):
    fail = []
    if progress.pending_count != len(progress.remaining): fail += "pending_count mismatch"
    if progress.total_items != progress.processed + progress.skipped + progress.pending_count: fail += "total_items not conserved"
    if progress.processed != progress.verified + progress.partial + progress.deferred + progress.invalid + progress.error: fail += "processed not conserved"
    if progress.evidence_coverage_denominator in (None, 0): fail += "coverage denominator invalid"
    for it in items where it.needs_evidence and it.processed:
        if not readable(it.evidence_ref) or not matches(it.evidence_ref, it.item_id): fail += "evidence missing: " + it.item_id
    if progress.privacy_scan != "PASS": fail += "privacy scan not passed"
    if len(progress.remaining) > 0: fail += "remaining not empty"
    for it in items where it.is_finished:
        if it.next_action not in ("NONE", "RETIRED") and not is_recheck(it.next_action): fail += "finished item counted pending: " + it.item_id
    return "PASS" if not fail else "FAIL"
```

其他收尾核对（非 gate 强制，但应逐项确认）：

- 临时故障未误标永久失效；所有副作用均在预算内且可审计。
- 秘密/PII 扫描通过；日志、文件名、统计标签和报告无真实秘密。
- 成本核对完成。

### 7. 跨平台执行注意

- **路径一律相对工作区根或经环境变量拼出**，不写死绝对路径；路径分隔符 Linux / macOS 用斜杠，Windows 用反斜杠。
- 环境变量与进程管理逐平台不同：Linux / macOS 用 `export NAME=…`、`ps`、`kill`；Windows 用其原生 shell 的变量语法与 `tasklist` / `taskkill`。跨平台脚本只依赖语言自带的 `os.environ` 读取并内置默认值。
- 命令行工具统一写 `python3` / `curl -s` 这类通用名；工具实际位置由 `[TOOLS_DIR]` 或 PATH 决定，不硬编码。

## 状态与代码字段约定（三层分类）

生命周期、健康档位、原因码是三个互相独立的字段，必须分开记录、不可互相代替；另设两个辅助字段承载单次运行结果与入口/治理标记。

**一层 `lifecycle_status`（资源生命周期状态）**：`NEW`、`NORMALIZED`、`VERIFYING`、`VERIFIED`、`PARTIAL`、`DEFERRED`、`INVALID`、`ERROR`、`POOLED`、`RETIRED`，另含受控隔离态 `QUARANTINED`（由 `entry_flag` 驱动）。该字段唯一决定资源能否入池，转换规则见「分类、入库与复查」的状态机转换表。

**二层 `health_classification`（资源类型健康/可用性档位）**：按资源类型取值 ——
- AI API 凭据：`PAID_OK`、`FREE_ONLY`、`NO_FUNDS`、`DEAD`、`RATE_LIMITED`、`MODEL_MISSING`、`ENDPOINT_UNAVAILABLE`、`UNKNOWN`；
- 邮箱/测试账号：`CONSENT_PENDING`、`OWNER_VERIFIED`、`ACTIVE`、`DEGRADED`、`DISABLED`、`EXPIRED`、`UNKNOWN`；
- 矿机设备：`ONLINE`、`DEGRADED`、`OFFLINE`、`MAINTENANCE`、`UNKNOWN`。
该字段只描述「这类资源当前处于什么档位」，不决定生命周期入池资格，也不得充当 `result_code`。

**三层 `reason_code`（本次验证或失败的具体原因）**：`FUNCTIONAL_PROBE_PASS`、`AUTH_INVALID`、`QUOTA_EXHAUSTED`、`NO_FUNDS`、`RATE_LIMITED`、`MODEL_MISSING`、`MODEL_OR_FEATURE_UNAVAILABLE`、`ENDPOINT_UNAVAILABLE`、`MAILBOX_CONNECTION_LIMIT`、`MAILBOX_EMPTY`、`OWNER_UNVERIFIED`、`SOURCE_UNVERIFIED`、`PARSE_ERROR`、`MINER_DEGRADED`、`NETWORK_OR_PROVIDER_ERROR`、`EMPTY_OR_MALFORMED_RESPONSE`、`NONE`。该字段可扩展。

**辅助 `result_code`（单次运行结果）**：`PASS`、`PARTIAL`、`DEFERRED`、`INVALID`、`ERROR`、`UNKNOWN`。`BLOCKED_INPUT` 只用于运行级 `run_status`，不用于资源条目。

**辅助 `entry_flag`（入口/治理标记）**：`NONE`、`SOURCE_UNVERIFIED`、`BLOCKED_INPUT`、`PARSE_ERROR`、`OWNER_UNVERIFIED`。
入口/治理标记**必须落在 `entry_flag` 字段**（运行级输入缺失写 `run_status`），**不得混入 `lifecycle_status`、`health_classification` 或 `reason_code`**——它们只说明「输入入口是否可信、是否被治理拦下」，不表示资源自身的生命周期。`run_status ∈ {OK, BLOCKED_INPUT}` 为运行级状态，`BLOCKED_INPUT` 仅在此出现。

映射示例（三层字段各自落位）：

```text
NO_FUNDS          -> lifecycle_status=DEFERRED,     health_classification=NO_FUNDS,      reason_code=QUOTA_EXHAUSTED
RATE_LIMITED      -> lifecycle_status=DEFERRED,     health_classification=RATE_LIMITED,  reason_code=RATE_LIMITED
AUTH_INVALID      -> lifecycle_status=INVALID,      health_classification=DEAD,          reason_code=AUTH_INVALID
MODEL_MISSING     -> lifecycle_status=PARTIAL 或 DEFERRED（由是否存在其它兼容模型决定），
                     health_classification=MODEL_MISSING,                               reason_code=MODEL_MISSING
PARSE_ERROR       -> lifecycle_status=ERROR,        health_classification=UNKNOWN,       reason_code=PARSE_ERROR,        entry_flag=PARSE_ERROR
SOURCE_UNVERIFIED -> lifecycle_status=QUARANTINED,  health_classification=UNKNOWN,       reason_code=SOURCE_UNVERIFIED,  entry_flag=SOURCE_UNVERIFIED
输入缺失（运行级） -> run_status=BLOCKED_INPUT（不写资源条目）
```

全文统一使用 `lifecycle_status` / `health_classification` / `reason_code`；旧称 `lifecycle_state` / `resource_state` / `detail_code` 不再使用。

## 统一证据格式

> **以下 JSON 为示意模板（schematic template），不是可直接提交的业务值。** 使用时必须把候选枚举替换成**单一业务值**；本仓库当前**未内置 JSON Schema**，字段约束以本节文字为准。

```json
{
  "run_id": "RUN_ID",
  "item_id": "ITEM_ID",
  "resource_type": "ai_key",
  "operation": "verify",
  "observed_at": "2026-01-01T00:00:00Z",
  "source_ref": "SOURCE_REF",
  "tool_version": "VERSION",
  "parameters_redacted": {},
  "lifecycle_status": "VERIFIED",
  "health_classification": "PAID_OK",
  "reason_code": "FUNCTIONAL_PROBE_PASS",
  "result_code": "PASS",
  "entry_flag": "NONE",
  "observed_fields": {},
  "secret_ref": null,
  "evidence_ref": "RESULT_DIR/EVIDENCE_FILE",
  "confidence": "observed",
  "limitations": [],
  "next_check_at": null
}
```

字段约束（示意，非 JSON Schema）：
- `resource_type` / `operation` / `lifecycle_status` / `health_classification` / `reason_code` / `result_code` / `entry_flag` / `confidence` 各取前文所列的**单一枚举值**；上文以 `|` 或 `A|B` 列出的写法只是取值集合，**不得原样作为字段值提交**（例如不要写 `"ISO8601"`、`"VAULT_REF_OR_NULL"`、`"PASS|PARTIAL|..."`）。
- `observed_at` 用 ISO8601；`next_check_at` 用 ISO8601 或 `null`。
- `secret_ref` 为秘密库引用（如 `vault://…`）或 `null`，**不得放明文**。
- `evidence_ref` 必须可读，且能与 `item_id` 匹配（gate 会校验）。

`observed` 表示直接测得；`derived` 表示可由原始观测复算；`inferred` 必须列出假设和限制。只保留复核必要的最小证据，原始响应按隐私策略脱敏。

## 状态机与字段 schema

本节只放**机读形态**：字段表、状态机图、进度 schema。概念定义见上一节，转换条件表见「流程方法 §4」。

### 一、三层字段 schema

| 字段 | 取值来源 | 决定入池？ | 可否充当 `result_code` | 备注 |
|---|---|---|---|---|
| `lifecycle_status` | 本文件枚举（10 态 + `QUARANTINED`） | **是**（唯一决定） | 否 | 只此字段决定能否 `POOLED` |
| `health_classification` | 按 `resource_type` 分三套枚举 | 否 | 否 | 只描述档位，不决定资格 |
| `reason_code` | 本文件枚举（可扩展） | 否 | 否 | 本次判定的具体原因 |
| `result_code` | `PASS`/`PARTIAL`/`DEFERRED`/`INVALID`/`ERROR`/`UNKNOWN` | 否 | —（它本身就是） | 单次运行结果 |
| `entry_flag` | `NONE`/`SOURCE_UNVERIFIED`/`BLOCKED_INPUT`/`PARSE_ERROR`/`OWNER_UNVERIFIED` | 否（但 `QUARANTINED` 由它驱动） | 否 | 入口/治理标记 |
| `run_status` | `OK`/`BLOCKED_INPUT` | 否 | 否 | **仅运行级**，不写资源条目 |

### 二、生命周期状态机（与 §流程方法 4 的转换表同源，此处只给骨架）

```text
[NEW] ──▶ [NORMALIZED] ──▶ [VERIFYING] ─┬─▶ VERIFIED ─┬─▶ POOLED ──▶ RETIRED
   │            │                        ├─▶ PARTIAL ──┤
   │            ├─▶ QUARANTINED ──▶ ...  ├─▶ DEFERRED ─┘（带 next_check_at）
   └─▶ ERROR ◀──┘                        ├─▶ INVALID
                                         └─▶ ERROR
任意态 ──(不可信/不再需要)──▶ [RETIRED]（保留全部历史事件，可再复核）
```

约束：`INVALID` / `ERROR` **不得**直接入池；`POOLED` 只出现在 `lifecycle_status`；`RETIRED` 只保留不删除，重新复核须生成新 `event_id`。

### 三、条目最小 schema（自证据条目裁剪而来）

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `item_id` | string | 是 | 稳定条目 ID（不用明文秘密做主键） |
| `resource_type` | enum | 是 | `ai_key`/`mailbox`/`test_account`/`miner` |
| `lifecycle_status` | enum | 是 | 单一枚举值 |
| `health_classification` | enum | 是 | 按资源类型取值 |
| `reason_code` | enum | 是 | 本次原因 |
| `observed_at` | string | 是 | ISO8601 |
| `source_ref` | string | 是 | 来源引用 |
| `evidence_ref` | string | 是 | 可读、可匹配 `item_id` |
| `next_action` | enum | 是 | `NONE` \| `RECHECK_AT:<ISO8601>` \| `RETIRED` |
| `secret_ref` | string/null | 是 | 引用或 `null`，禁明文 |
| `confidence` | enum | 是 | `observed`/`derived`/`inferred` |
| `limitations` | array | 否 | 局限性，如「只验了一类端点」 |

### 四、进度文件 schema

| 字段 | 类型 | 守恒关系 |
|---|---|---|
| `total_items` | int | = `processed + skipped + pending_count` |
| `processed` | int | = `verified + partial + deferred + invalid + error` |
| `pending_count` | int | = `len(remaining)` |
| `pooled` | int | ⊆ `processed` 的子集，**不参与求和** |
| `evidence_coverage_numerator` / `_denominator` | int/null | 分母为 0 时写 `null` |
| `privacy_scan` | enum | `PASS`/`FAIL`/`PENDING`（`PENDING` 视为未通过） |
| `gate` | enum | `PASS`/`FAIL` |

### 五、门禁状态机

```text
计数不守恒 ─────────────┐
覆盖分母为 0 ───────────┤
存在不可读/不匹配证据 ──┼──▶ gate = FAIL（禁止报告完成）
privacy_scan != PASS ───┤
remaining 非空 ─────────┘
全部满足 ──────────────────▶ gate = PASS
```

## 成功经验

每条 = 手法 + 判据/数字 + 出处（出处编号指本仓库历史台账的条目定位）。

1. **存量优先于开拓**：先按「已有库存 → 有效状态 → 复查期限 → 成本」排序处理既有资源，再考虑引入新资源。同一份资源重复采集与重复验证是纯浪费；已复核到期的项目优先排队。
2. **可用性三层分开验，只有 L2 算「可用」**：能连（TCP/握手）≠ 能用（完成一次真实业务请求）≠ 高质量（不被风控拦）。只按 L1/L2 判的**假阳性率 67%**（出处：`credential-pool-ops` L2 层假阳性治理）。
3. **判活硬判据 = 真实业务字段**：响应里出现该类资源的真实业务对象（业务对象数组非空 / 用量计数字段 > 0）。HTTP 200、只读清单接口 200、账号信息类接口 200 一律不算。
4. **假目标基线法**：用假凭据打**全部**端点，凡「假凭据也 200」的端点整条删除再开跑。公开端点（只读清单、状态接口、部分信息接口）几乎必犯这条。
5. **阳性对照**：下「全灭」结论之前，先拿一条**已知有效**的输入打同一端点。阳性也失败 ⇒ 是通道/出口的问题，不是资源全部失效。
6. **欠费 ≠ 失效**：余额/额度不足是可恢复态，进延期池并带 `next_check_at`（默认 +7 天）；与永久失效**分开统计**。月度对比「欠费池规模」本身是一项有价值的资产指标 —— 它预示恢复窗口。
7. **只读清单先判能力，再决定花不花额度**：能力清单（模型列表 / 设备遥测 / 账号状态）为只读，先读它可以把后面要花的业务请求量降一个数量级。
8. **消耗他人凭据的验证一律串行**：并发换不到时间，换来的是资产被吊销（实测：1,125 条 × 8 并发复验后仅剩 3 条仍可用；平台侧泄露凭据自动吊销让 916 个令牌 100% 变为 expired）。
9. **落盘前过滤 > 落盘后清洗**：把「来源未核实 / 黑名单 / 公开语料」的过滤嵌进「写文件」那一步，而不是等文件写完再清；事后清洗必然漏（目标池里总有与采集语法天然重合的条目）。
10. **待复查队列是复利**：已经验证过入口的资源，比一次性扫出来的新资源更值钱，因为「入口通」这件事本身已被证明。
11. **收益与成本必须逐项拆分**：`realized_revenue` / `estimated_revenue` / `pool_fee` / `energy_cost` / `hosting_cost` / `depreciation` 六个字段各自落库，同口径才合并；估算值不得标成已实现。
12. **报告原子写**：先写临时文件名，再原子替换为目标名。直接覆盖写在中断时只留半个文件，且不会有任何报错。

## 失败经验与坑

> 每条格式：**现象 → 根因 → 正确做法**。带数字的都是实测口径。

1. **现象**：判活只看 HTTP 200，或只看「账号信息 / 模型清单」类接口返 200，就记「可用」。→ **根因**：这类端点只读或公开，不校验额度；**欠费账号在只读清单接口照样 200**，HTTP 200、账号信息类 200 全在假阳性里。→ **正确做法**：三层分开验，判活硬判据是响应里的**真实业务字段**；只按端点 200 判的**假阳性率 67%**（出处：`credential-pool-ops` §L1→L4 与坑 1、坑 2）。

2. **现象**：看到「剩余次数 = -1」就当无限额度，连续大批量调用，直到撞上额度墙。→ **根因**：该字段对高等级账号**恒返 `-1`**（属「不适用」信号，不是「不限量」）；**实测存在显示 -1、但第一次查询就报额度耗尽**的账号。→ **正确做法**：额度只能靠**真发一次最小业务请求**判定；规划时按保守日限计入（同类系统实测为每账号 3000 次/天量级，且该口径会漂移，引用须带测量日期）。

3. **现象**：TCP 能连、端口通、进程在，就判「资源可用」。→ **根因**：能连只证明对端在侦听。→ **正确做法**：**能连（TCP）≠ 能用（完成一次真实业务请求）≠ 高质量（不被风控拦）**，三层必须分开验，只有中间层算可用。

4. **现象**：同一条无效凭据，在一个通道上判「无效」、在另一个通道上判「额度不足」，两次结论打架。→ **根因**：不同通道是两套错误码体系（中转侧与直连侧对同一条凭据给出不同错误码）。→ **正确做法**：**验活固定走直连口径**，并在证据里记录使用的通道；跨通道对比得出的结论不成立。

5. **现象**：批量并发验活跑得很快，跑完发现池子「废了一半」。→ **根因**：对同一批来源、同一出口连打 → 出口被目标侧拉黑；平台侧对泄露凭据有自动吊销机制。实测：1,125 条 × 8 并发复验后**仅 3 条仍可用**；916 个泄露令牌 **100% expired**。→ **正确做法**：消耗他人凭据的验证**并发 = 1（严格串行）**、间隔 ≥3–5 s、同一来源连续 3 次认证失败即停；全量体检须先报计划再跑。

6. **现象**：把「站点内标记为不限量」的令牌当有额度，直接排进主池。→ **根因**：那是面板/站点内标记，与上游实际供给无关，上游照样断供。→ **正确做法**：必须真打一次业务请求；站内标记只能作为参考，不作为入池依据。

7. **现象**：拿固定的模型名 / 设备型号去打所有端点，大批目标被误判「渠道挂了 / 设备异常」。→ **根因**：不同端点支持的对象名不同，用错名字会被端点拒绝，而这个拒绝与资源本身的有效性无关。→ **正确做法**：先读该端点自己公布的能力清单，用**它给的**名字再打。

8. **现象**：批量任务跑完，系统分区可用空间骤降，之后所有写操作随机失败。→ **根因**：用了「默认临时目录」，批量任务生成海量目录（血案：一次跑出 **559 个目录 / 12.5 GB**，把系统分区从 **14.76 GB 压到 2.54 GB**）。→ **正确做法**：**默认落盘目录不可信，必须显式指定到工作区根下的子目录**（如 `$WORKSPACE/runs/<任务名>/tmp`），跑前看一眼剩余空间、跑后再看一次。

9. **现象**：把空响应当成「该条目不存在 / 无数据」，据此排除整批。→ **根因**：传输层本身有丢弃率（实测 30–40%），空体是传输问题不是业务结论。→ **正确做法**：空响应重试 **≥2 次**；仍空则记「未知」而不是「无」。

10. **现象**：一批全部返回同一个认证失败码，直接判「全部失效」。→ **根因**：可能是整条出口被拦、或该端点**根本不校验认证**（对假凭据与真凭据返回逐字相同的响应）。→ **正确做法**：先做**阳性对照**（拿一条已知有效的输入打同一端点）；通道不活不下「全灭」结论。

11. **现象**：把公开语料、演示数据、或他人隐私数据当成数据成果记进报告。→ **根因**：没有做价值判定就落库。→ **正确做法**：**数据价值三步判定** —— ① 能直接用来打点/变现/训练/判断目标价值吗？② 网上本来就有吗？③ 是别人的隐私吗？三条全过才收。不收清单：客服对话、客户往来邮件、病历/问诊、金融账户与交易明细、身份证件与人脸、个人聊天记录、纯人员名录、公开语料（新闻/判例/论文/公开法规）。不过关的写进 `PII_SKIPPED.tsv`，一行一条带原因。

12. **现象**：进度文件里 `remaining` 还非空，就输出了「已完成」的报告。→ **根因**：靠主观判断收工，没有机械门禁。→ **正确做法**：完成判据必须是**外部状态** —— 计数守恒、证据覆盖达标、`privacy_scan == PASS`、`remaining` 为空，四项齐全才允许报完成。

13. **现象**：证据覆盖率写成 `0/0` 并判为通过。→ **根因**：分母为 0 时把「无需证据」误当成「覆盖完整」。→ **正确做法**：分母为 0 时写 `null` / `N/A`，且**不得判为通过**（gate 规则第 3 条）。

14. **现象**：暂态失败的条目被反复重试，跑到预算耗尽还在跑。→ **根因**：`DEFERRED` 状态没有绑定期限与预算。→ **正确做法**：`DEFERRED` **必须**带 `next_check_at`（ISO8601）与有限 `retry_budget`；预算用尽仍不可判定 → 转 `RETIRED`，**禁止无限重试**。

15. **现象**：失败原因归到「永久失效」，复查时发现它只是欠费。→ **根因**：把余额/额度不足、限流、模型不匹配、网络故障、设备维护混记为「凭据无效 / 资源报废」。→ **正确做法**：按 `reason_code` 分档 —— `NO_FUNDS`/`QUOTA_EXHAUSTED` 是暂态（`DEFERRED`），`RATE_LIMITED` 按重试时间退避，`MODEL_OR_FEATURE_UNAVAILABLE` 换兼容对象再判；只有**可重复的确定性认证拒绝**才归 `DEAD`/`INVALID`。

16. **现象**：为了绕过限流，轮换账号、代理或身份继续打。→ **根因**：把限额当成需要绕过的障碍。→ **正确做法**：遵循退避与限额（`Retry-After`、降并发、分期）；**禁止以轮换账号、代理或身份绕过服务限制**，也禁止用换凭据来规避邮件服务的连接限制。

17. **现象**：所有资源条目混在一个文件里，分不了档、续不了跑、判断不出哪条值得再打。→ **根因**：没有按状态分层落盘。→ **正确做法**：按 `raw` / `classified` / `live` / `dead` 分层建目录，每条目单独一份探针证据（`probes/<item_id>.*`），续跑只读 `classified` 里未处理的。

18. **现象**：中断后重跑，同一批条目被重复验证，浪费额度。→ **根因**：没有生成稳定 `item_id` 与去重。→ **正确做法**：为每条资源保留稳定 `item_id` 与来源谱系，重复项合并但**不覆盖历史观测**；重复验证同一 `item_id` 只允许在状态允许的迁移下发生（`DEFERRED` 到期、`INVALID` 有新证据）。

19. **现象**：修复/复核时改写了历史观测记录，审计链断裂。→ **根因**：把状态字段当可变字段直接覆盖。→ **正确做法**：每次迁移落一条**追加式事件**；`RETIRED` 时保留全部历史与 `item_id`；重新复核**生成新的 `event_id`**，旧事件不可改写。

20. **现象**：把「默认临时目录不可信」写成「不许写某个盘」，换到容器 / 移动端 / CI runner 就失效。→ **根因**：表述绑定了某类平台概念。→ **正确做法**：判据内核保留（**默认目录不可信，必须显式指定**），表述改成跨平台形态 —— 产物根 = `$WORKSPACE`；临时目录显式指向 `$WORKSPACE/tmp`；判据是「路径前缀是否在工作区根下」，阈值是「0 个例外」，落点是产物清单。血案数字保留（559 个目录 / 12.5 GB / 14.76 GB → 2.54 GB）。

21. **现象**：矿机章节的收益、温度、拒绝率阈值直接照抄外部数字，跑起来全不对。→ **根因**：设备参数与收益阈值强依赖部署地电力、场地、固件与矿池政策。→ **正确做法**：阈值由部署方按厂商资料与**本地观测**显式标定；本技能只给字段与口径（同窗口、同币种、同汇率取值点、同难度-算力窗口、同折旧周期、标注估算误差），不给通用数值。

22. **现象**：把某一批次的聚合统计当成结论，事后无法复算。→ **根因**：只留聚合不留原始观测。→ **正确做法**：只保留复核必要的**最小证据**，但必须能与 `item_id` 匹配（`evidence_ref` 可读）；结论分级写清 observed（亲自跑通）/ derived（可由原始观测复算）/ inferred（推测，**必须标注**）。

## 语法扩散 —— 资源池的扩散方法

> 这一节讲**池的扩散**，不是测绘语法的扩散（后者见 `recon-grammar`）。两个问题：**一个池挖穿后怎么找同类池**、**一条额度路径怎么推广到同族路径**。

### 一、池挖穿后找同类池（轴向扩散）

保持「资源类型 + 判据」不变，只换轴上的取值。每条轴先给基础形态，再给 3–5 个实扩变体。

**轴 1：换端点（同一凭据，多个基础地址变体）**

```text
https://[HOST]/v1          https://[HOST]/api/v1       https://[HOST]/openai/v1
https://[HOST]/api/paas/v4                        http://[HOST]:[PORT]/v1
```

同一凭据在不同平面对应不同结论，这是「一条资源变多个结论」最便宜的手段；扩出来的每个平面都要单独落证据。

**轴 2：换认证平面（同一凭据，多个请求头）**

```text
Authorization: Bearer   X-API-Key   X-Api-Key   Api-Key   X-Auth-Token
X-Token   token   X-Access-Token   X-Client-Key
```

一次把全部头打一遍再定归属，比一个个试省一个数量级。

**轴 3：换同源站（同一份配置，多个落点）**

- 同主机其它端口（网关与面板常同机不同端口）；
- 同证书主体下的兄弟域名（一张证书常签一组服务）；
- 同源站群 / 同套代码的多套部署（凭据与配置常同）；
- 同镜像批次装机的相邻主机（本地管理员口令复用，横向命中率最高的一招）。

**轴 4：换资源类型（同一套骨架平移到别的池）**

```text
AI 凭据池 → 邮箱/测试账号池 → 设备队列 → 令牌池 → 数据集
```

平移时**三层字段与状态机不变**，只换 `health_classification` 的取值集与 L2 的「真实业务字段」。这是本技能能同时覆盖三类资源的原因。

**轴 5：换归属判定（同一批资源，换归属线索）**

按「来源平台 → 来源文件 → 来源主机 → 同批时间戳」聚类；同批时间戳 + 同格式往往意味着同一次泄露事件、同一套凭据体系，可以一起处理、一起设复查期。

### 二、一条额度路径推广到同族路径

一条能跑通的额度路径，形如：

```text
只读能力接口（零消耗） → 最小业务请求（消耗 1 单位） → 计量落点（余额/用量/权限字段）
```

把这三段分别换成同族对象，就得到一族路径：

| 段 | AI 凭据 | 邮箱账号 | 设备队列 |
|---|---|---|---|
| 只读能力 | 模型清单 | 账号状态/配额接口 | 遥测/状态 |
| 最小业务请求 | 一次最小推理 | 一次认证 + 读一封测试信 | 单设备短时健康测试 |
| 计量落点 | 余额/用量字段 | 连接限制/收件状态 | 算力/拒绝率/温度 |

判据内核一致：**只读段零成本先跑，业务段只发一次最小请求，计量段必须落到可复算的字段上**。

### 三、已被证伪的扩散方向（跑了 0 收益，别再投入）

| 已证伪的做法 | 证伪原因 |
|---|---|
| 用默认临时目录承载批量产物 | 实测一次 559 个目录 / 12.5 GB，把系统分区压到 2.54 GB |
| 靠并发提速换验证吞吐 | 串行是资产保全手段；8 并发复验后 1,125 条只剩 3 条可用 |
| 靠翻页扩大单次采集量 | 分页受限，改「换表达式/换轴切片」，每片都是新的第一页 |
| 按形状（长度、字符集）抓取凭据 | 真实形态会漂移（存在非 hex 的变长形态）⇒ 按**字段名 + 上下文共现**抓 |
| 把站内「不限量」标记当额度 | 站内标记与上游供给无关，实测照样断供 |
| 统一重放/复用长期不复查的池 | 凭据会被平台自动吊销，长期不复查等于运营一堆已经失效的记录 |

## 判据与阈值总表

一行一条。数字均带出处定位或实测说明。

| 判据 | 阈值 · 含义 | 出处 |
|---|---|---|
| 可用性分层 | L1 能连 / L2 能用（真实业务字段）/ L3 高质量（不被风控）—— 三层分开，只有 L2 算可用 | 本技能 §3 |
| L2 层假阳性率 | **67%**（不做三层与基线时，按端点 200 判活的错误率） | `credential-pool-ops` |
| 判活硬判据 | 响应含该类资源的**真实业务字段**（业务对象非空 / 用量计数 > 0）；HTTP 200 与只读清单不算 | 同上 |
| 只读清单接口 | 零消耗、可先判能力，**不证明额度**；欠费账号照样 200 | 同上 |
| 「剩余次数 = -1」 | **不是无限额度** —— 该字段对高等级账号恒返 -1，实测首查即报额度耗尽 | b1:535 |
| 保守日限规划 | 每账号 **3000 次/天** 量级（会漂移，引用带日期） | b1:535 |
| 凭据类验证并发 | **=1**（严格串行）、间隔 **≥3–5 s**、同来源连续 **3** 次认证失败即停 | b3:108-112 |
| 批量并发事故 | 1,125 条 × 8 并发复验 → 仅 **3** 条仍可用 | b3:134 |
| 平台自动吊销 | 泄露凭据被自动吊销：916 个令牌 **100% expired** | b3:131 |
| 欠费/延期复查间隔 | `next_check_at` = 现在 + **7 天** | `credential-pool-ops` |
| 单进程线程 | **≤16** | 连接预算 |
| 同一目标并发 | **≤16** | 同上 |
| 全部进程合计并发 | **≤100** | 同上 |
| 每秒新建连接 | **≤200** | 同上 |
| 连接表告警 / 红线 | **2500 / 8000** | 同上 |
| 连续运行冷却 | 连跑 **30 分钟** 插 **60 秒** 冷却 | 同上 |
| 批量分片 | 每片 **≤200** 个目标，片间等待 **30 s** | 同上 |
| 单请求超时 | 命令行客户端 **30 s**；脚本客户端 **10 s** | 同上 |
| 空响应重试 | 传输层丢弃率 **30–40%** ⇒ 空响应重试 **≥2** 次；仍空记「未知」不记「无」 | `ops-discipline` |
| 判据定型抽样 | 定判据前抽 **5** 条人工看真实响应体 | 同上 |
| 假目标基线 | 假凭据打全部端点，凡「假凭据也 200」的端点整条删除 | 同上 |
| 阳性对照 | 下「全灭」结论前，先拿一条已知有效输入打同一端点 | 同上 |
| 数据量级门槛 | **≥10 MB** 或 **≥1 万条**记录；本身就是凭据/账号/令牌池的不受体积限制 | `ops-discipline` |
| 数据价值三步判定 | ① 能直接用吗 ② 网上本来就有吗 ③ 是别人隐私吗 —— 三条全过才收 | `scoring-and-evidence` |
| 一律不收 | 客服对话 / 客户邮件 / 病历 / 金融账户 / 证件 / 个人聊天记录 / 公开语料 | 同上 |
| 证据覆盖分母 | 分母为 **0** 时写 `null` / `N/A`，**不得判通过** | 本技能 §6 |
| 计数守恒 | `total = processed + skipped + pending`；`processed = verified + partial + deferred + invalid + error` | 本技能 §6 |
| 门禁判定 | 计数守恒 + 覆盖达标 + 隐私扫描 PASS + `remaining` 空 + 无不可读证据 —— 全过才 PASS | 本技能 §6 |
| 延期上限 | `DEFERRED` 必须带 `next_check_at` 与有限 `retry_budget`；耗尽 → `RETIRED` | 本技能 §4 |
| 秘密落库 | 只存 `secret_ref` 与带盐 HMAC 指纹；低熵口令不用裸哈希 | 本技能 §2 |
| 临时目录 | 必须显式指向工作区根下的子目录；默认目录不可信（血案 559 个目录 / 12.5 GB） | 本技能 §0.2 / `ops-discipline` |
| 收益合并前提 | 同计量窗口 + 同币种 + 同汇率取值点 + 同难度-算力窗口 + 同折旧周期 + 标注估算误差 | 本技能 §3 |
| 设备阈值 | 温度 / 拒绝率 / 离线窗口 / 最低收益阈值**由部署方标定**，本文无实测数值 | 本技能 §3 |
| 结论分级 | observed（亲自跑通）/ derived（可复算）/ inferred（推测，必须标注） | 本技能 §2 |

## 矛盾与过时

1. **【口径冲突】「剩余次数 = -1」有三种互相矛盾的解释**：一处写「不限量」、一处写「无上限但实跑有硬墙」、实测写「字段对高等级账号恒返 -1、第一次查询就报额度耗尽」。→ **裁决**：以实测为准 —— 该字段是「不适用」信号，真实存在限额；**任何额度结论必须带测量日期**，因为字段语义与限额都会变。

2. **【口径冲突】验证并发两套数字（扫描类 ≤16 vs 凭据验证 =1）**：差 16 倍，不是同一个东西。→ **裁决**：按**动作类型**分流 —— 扫描 / 探测 / 抓取 / 枚举（不消耗他人凭据）走连接预算表；消耗他人凭据的验证走**串行 =1**。事故数字（1,125 条 8 并发 / 916 个令牌被吊销）**全部**来自后者。

3. **【旧口径已推翻】「HTTP 200 = 可用」**：老口径只要端点返 200 就记活；实测这个判据的假阳性率 67%（欠费账号在只读清单接口照样 200）。→ **裁决**：判活判据改为「响应含真实业务字段」，200 与清单接口一律不算。

4. **【旧表述绑定平台】「不许写系统盘」**：容器、移动端、CI runner 上没有「盘」这个概念，直接抄会失效。→ **裁决**：判据内核保留（默认目录不可信，必须显式指定），表述改成「路径前缀必须落在工作区根下」，阈值 0 个例外，落点是产物清单；血案数字（559 个目录 / 12.5 GB / 14.76 GB → 2.54 GB）原样保留。

5. **【旧归因已推翻】「欠费 = 失效 / 资源报废」**：欠费与额度不足属**暂态**，充值与上游补货即可恢复。→ **裁决**：与永久失效（确定性认证拒绝）分开统计、分开落状态；延期类必须带复查时间。

6. **【旧表述已推翻】把「能连上」当「能用」**：TCP 握手成功只证明对端在侦听。→ **裁决**：可用性三层分开验（L1 能连 / L2 能用 / L3 高质量），只有 L2 算可用。

7. **【范围口径】「敏感行业资源需明确授权」与「操作者当轮指令即范围」并存**：→ **裁决**：本技能只管**拿到资源之后**的运营，按「只接纳自有 / 明确授权 / 合成 fixture；来源不清先隔离」执行；隔离项 `QUARANTINED`，**不登录、不消费**，补齐来源证据后才转 `NORMALIZED`。

8. **【实证缺口，仅标注】矿机章节的温度 / 拒绝率 / 收益阈值无可复现证据**：现有台账里没有矿机项目专属日志、收益账本或设备实测。→ **处置**：明确标注为通用设计建议，所有具体阈值由部署方标定；**任何报告不得声称这些数值经过实测**。

## 相关技能

| 技能 | 关系 |
|---|---|
| `credential-pool-ops` | **下游（同族最直接的一个）**：本技能给「池的分档骨架与状态机」，它给凭据/密钥的四档判据、各平台错误码对照与「key → 可达资源 → 权限等级」证明链。资源为凭据类时，验证与分级一律以它为准。 |
| `intel-sources` | **上游**：池的**来源**怎么找、各来源的额度与降级顺序（哪个源先跑、额度尽时降到哪个）。本技能只管拿到资源之后怎么运营。 |
| `ops-discipline` | **配套（约束层，冲突时以它为准）**：作业纪律与门禁 —— 数据价值口径、诱饵甄别、出口选择、连接预算、证据四级、反早停三件套。本技能的状态机与独立性约束与它对齐。 |
| `scoring-and-evidence` | **下游**：数据价值与证据分级怎么落地成记分动作（哪些算成果、哪些只留痕、自建账号不计分）。本技能只判「能不能用」，它判「算不算成果」。 |
| `recon-grammar` | **上游**：怎么把一个词铺成一片资产面、怎么判断命中量与特异性 —— 即「**怎么发现新池**」。本技能 §语法扩散 只讲池挖穿后找同类池，铺面的语法方法在它那里。 |
| `farm-pipeline` | **交叉**：多线流水线的机械化执行与「存量优先于开拓」的编排口径。本技能给判据与状态机，它给编排与推进顺序。 |
| `ai-relay-panel` | **展开面**：资源为 AI 中转站/网关面板时的登录判据、双头认证、令牌建用删闭环与额度门旁路。 |
| `subscription-panel-ops` | **展开面**：资源为订阅/面板类时的判据、接管与出口化（节点类资源「能连 ≠ 能用」的同一判据在那边有实测反转记录）。 |
| `dict-evolve` | **配套**：字典类资源的四层池结构与频率重排 —— 它是「资源池」这一抽象在字典域的特例。 |
| `honeypot-detection` | **前置**：诱饵与蜜罐判定，避免把构造出来的假池当资产运营（假池也会「返 200」）。 |
| `tunnel-and-lateral` | **下游**：拿到可用凭据之后的横向移动与隧道；本技能交付「可用的入口」，它交付「入口之后」。 |

## 分享与脱敏

外发版本仅含方法、Schema、空白模板和人工合成 fixture。必须扫描并删除真实姓名、用户/组织标识、邮箱、口令、token/key、域名/IP、钱包/矿池、资产路径、会话 ID、余额/产量及可关联的历史统计。截断后的真实值依然是敏感值；采用全新合成占位符，且不保留可逆映射表。

建议交付前检查：关键词扫描 + 高熵字符串检测 + 邮箱/URL/IP/钱包模式检测 + 人工逐段复核。任何命中都先检查上下文，不将误报自动打印进对外报告。

## 输出模板

```text
Run: RUN_ID
Resource type: RESOURCE_TYPE
Input: N | processed: N | verified: N | partial: N | deferred: N | invalid: N | error: N | skipped: N | pending: N
Pooled (subset of processed): N
Quality gate: PASS/FAIL
Evidence coverage: X/Y or N/A
Privacy scan: PASS/FAIL/PENDING
Budget: planned / actual
Next review: DATE_OR_NONE
Limitations: REDACTED_SUMMARY
```
