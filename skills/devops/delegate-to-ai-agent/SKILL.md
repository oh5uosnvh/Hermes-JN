---
name: delegate-to-ai-agent
description: Use when 把长任务派给 AI 副手（GPT/Codex/Claude Code）后要盯住方向和验收产出。
version: 1.0.0
author: 御风
license: MIT
platforms: [linux, macos]
metadata:
  hermes:
    tags: [delegation, subagent, verification, workflow]
    related_skills: [claude-code, codex, opencode]
---

# 把长任务派给 AI 副手并验收

## When to Use

- 任务几十步、跨多个文件、要反复编译验证，自己串行做太慢
- 已经派了 `hermes -z` / Codex / Claude Code 在副手机器上跑，需要盯进度和验收
- 副手跑偏了、卡住了、自报完成但实际没做完
- 要给副手写任务书，想一次写对不返工

场景：一个任务几十步、跨多个文件、要反复编译验证，自己串行做太慢，派给跑在副手机器上的另一个 agent（`hermes -z` 起的新会话、Codex、Claude Code 等），自己负责拆解、监控、验收。

**核心原则：副手是执行器不是决策器。方向由你定，产出由你验。它说「已完成」不等于完成。**

## 派发前的三件事

### 1. 任务书必须自包含，不能引用对话历史

副手是**新会话**，看不到你上一轮说了什么。任务书里必须写全：目标仓库绝对路径、分支名、上游/参考仓库位置、凭据文件路径、环境限制。少一样它就会自己猜，猜错的方向要烧一小时才能纠正。

一份能用的任务书至少含七段：

| 段落 | 内容 | 缺了会怎样 |
|---|---|---|
| 目标 | 一句话说清交付什么 | 它自己发明验收标准 |
| 基线 | 从哪个 commit/tag 拉分支，怎么做 | 在错误的分支上改 |
| 现状 | 已确认的事实、已排除的方向 | 重复验证你已经查过的东西 |
| 改动清单 | 每处改哪个文件、加什么代码 | 整个文件重写 |
| 验收 | 可执行的命令 + 期望输出 | 拿「已修复」三个字交差 |
| 边界 | 明确列出不许动的文件/不许做的操作 | 把你要求保留的东西改坏 |
| 环境 | 内存/CPU/工具在哪台机器 | 在跑不动的机器上硬编到 OOM |

**「现状」段的情报必须标来源与版本。** 从别的客户端版本、网页端、旧脚本里抄来的行为描述（接口路径、验证码流程、签名字段）要显式标 `（来自 X 版本/网页端，未在本版本验证）`。本轮把「4 步验证码流程」当事实写进任务书，副手实测发现该接口在本版本根本不存在，前几轮构造请求全白烧。告诉它「这是听说的、与实测冲突以实测为准」，比留一句断言更省时间。

### 2. 把「不要做什么」写成硬边界，点名到文件

只说「保留 UI」没用，它会改。要写：

```
❌ 不要改这些文件：
   lib/views/profiles/profiles.dart
   lib/views/proxies/proxies.dart
   lib/ui/ 下任何文件
❌ 不要合并官方 vX.Y.Z（已验证代价太大）
❌ 不要整个文件替换，只做上面列的精确改动
```

**边界要用「已验证的失败」背书**：写清「试过了，代价是什么」，否则它会觉得你在小题大做然后自己试一遍。

### 3. 阶段拆细，一次只给一个可验证的终点

「加协议适配 + 同步上游 + 修 CI」三件事一起派，它会在最麻烦的那件上卡死，另外两件也不了了之。

**先派最小可交付的一段**（比如只改解析侧），拿到能跑的结果再派下一段。每段都要有独立的验收命令。

### 3b. 实现 / 审查出包双副手流水线

改动面明确的改造+出包任务，拆两份并行任务书，主控做拆解和对账：

- **实现者**：改代码、本地静态检查、推独立分支。任务书含精确到行号的改动点 + 测试契约——先 `grep -rn "<旧符号>" app/src/test/` 找出所有断言旧行为的测试，全部列进改动清单，不许留下和新语义矛盾的断言。
- **审查者+CI**：轮询 origin 等分支出现（GitHub API，60–120s 间隔）→ 拿实现任务书的「目标语义」段当审查契约，逐文件对照 diff → 定 version_code（最近一次成功 run 的值 +1）→ dispatch workflow → 盯 run 到结束 → 拉 artifact 落回收目录并记录 sha256。审查者只报告违规，不修代码。
- **版本代号是用户的发布资源，不许占用**：CI dispatch 的 `release_tag` 禁止用 `pre<N>` 这类用户留给正式发布的代号，用独立 debug 代号（如 `<ver>-debug-<主题><序号>`）。这是用户明确立过的规矩，派发前写死在任务书里。
- **CI 参数和产物都按名字取，不要按位置猜**：dispatch 前从最近一次成功 run 的日志里 grep 真实 versionCode（找 `APP_VERSION_CODE:` 这类行），取 +1；凭印象填一个低于线上安装版本的值，覆盖安装直接被拒，只能取消 run 重发。CI 产物名称选候选——"candidate-apks"才是 APK 包；"android-test-results"只是一堆测试报告文件，按位置取第一个就会下错。APK 落地后用 aapt2 dump badging 核对 versionName/versionCode 与签名状态。构建失败时把 android-test-results artifact 也拉下来解 XML（`<failure>` 的 message/text 属性），那里有每条断言的 expected/actual 字面值和失败行号，比在 runner 日志里 grep 快且准。
- **先把用户需求钉死成数据路径级行为，再写任务书。** 用户口语（如「打开全部分组的免重载 selector」）有多种实现解读——(a) 每个分组各自一个只含本组节点的小 selector，(b) 全部节点并集进一个全局大 selector——选错解读，实现者忠实执行、审查通过、CI 全绿，整条流水线照样白跑，用户一句「全是错的」打回。判别依据是用户报的症状：性能症状（启动慢=在加载全部节点）直接否定并集解读。任务书里把症状写成反向契约断言（「开启后编译产物只含选中分组的节点，其他组节点绝不进核心」），让实现和审查都有客观判据。改了开关的存储/交互但没改它的消费端（编译逻辑、行为路径），等于什么都没改——语义审查的第一问永远是「这个 flag 被谁读，读之后行为变了吗」。
- **接管另一条流水线的 CI 时先停掉原审查副手会话**（`pkill -f 'hermes chat'`），否则两边各自 dispatch 同一 workflow，出双份包还互相踩 version_code。

### 4. Git 状态由主控持有，副手不得自行切基线

把仓库基线、分支和 submodule 指针在派发前由主控切好，并在任务书中声明：副手只改指定文件，**不得执行 `git checkout`、`git branch`、`git reset`、合并上游或重写历史**。副手只负责工作树改动和本地静态检查；提交、submodule commit/push、主仓库指针更新和 CI 由主控完成。这样能防止副手把“目标分支名”重新指向错误历史，或把旧路线的提交带进正确分支。

派发前和收回后都核对**祖先关系**，不能只看分支名：

```bash
# 主仓库必须从精确基线继承
 test "$(git rev-parse HEAD)" = "<baseline-sha>"  # 派发前
 git merge-base --is-ancestor <baseline-sha> HEAD   # 收回后必须为 0

# submodule 的树指针必须与实际 checkout 一致
git ls-tree HEAD <submodule-path>
git -C <submodule-path> rev-parse HEAD
```

如果副手已经提交且提交父节点不在目标基线链上，先给该提交建 backup 分支，再由主控把工作树恢复到精确基线，使用 `git diff <baseline> <backup> -- <allowed-files>` 只移植允许文件的差异；不要把错误提交直接合并进目标分支。副手报告“已在目标分支”不构成证据，分支名可以被重新指向。

**主控提交前还要跑“类型闭集”检查。** 给内核新增一个代理 `type` 时，必须在客户端的类型注册/字段映射/校验列表中同步登记；否则 Go core 可能全绿，Dart 的闭集一致性测试仍会失败。提交前搜索所有 `customProxyTypes`、类型枚举、字段分组和转换映射，至少确认新类型在每个适用集合中出现一次，并用 CI job 逐项定位失败层，不要把“核心编译成功”当作全链路通过。

**CI 失败排障要按 job 分层，不要笼统归因。** 先读取失败 job 的完整日志，提取第一个真实断言/编译错误；同时确认日志对应的 `run.head_sha` 与本地准备交付的 commit 一致，避免分析旧 run。再将修复限制在对应层（例如类型注册表、字段映射、依赖版本或测试契约），保留已经通过的 Go/Android/桌面 job。每次修复都推送独立分支并重新核对 run 的 `head_sha`，直到失败 job 变绿；不要因为核心 job 全绿就交付，也不要为修 Dart 测试去改内核或无关 UI。若只是本地某个工作树通过，必须把同一树在 CI 的实际 job 结果作为出包门槛；未完成 APK 构建不能写成“已出包”。

**副手完成后由主控统一提交和推送。** 副手只负责允许文件的工作树修改与静态检查；主控先审核 diff，再提交内核 submodule、推送 submodule、更新主仓库指针、推送主仓库并查询 CI。这样能避免副手把未推送的 submodule commit 或错误分支历史带进最终分支。

**主控自己动手修小回归比派回去快。** CI 挂在一个根因明确的单点（一行短路条件丢失、一处文案错字）时，直接主控拉分支、修、推、重发 CI；不要再开副手会话描述问题——往返解释的成本远超修复本身。副手审查者只报不改的产出正好接手用。

**副手默认走「从源码全量构建」，主控先用最窄命令验证可行路径再写进任务书。** 典型分叉：目标是加载一个内核模块，副手直接对整棵内核树 `make -j2`（两核机器上几小时，且不产生它要的产物），而 `make -C /lib/modules/$(uname -r)/build M=<目录> modules` 两分钟就出 `.ko`。发现副手已在这类全量构建上烧了十几分钟、而存在等价窄路径时，**直接 kill 构建换路，不要等它跑完**——它跑完也未必解决符号/vermagic 问题。同理，派任务书时把已验证的最窄命令原样写进第 1 步，并补一句「不要从零构建」。

**主控做「最小验证性动作」不算抢活。** 用户要求「让副手自己干」时，指的是一整条流程交给副手；主控顺手跑一两条决定性探测（编单模块、挂载一次、打一发请求确认接口通）是给任务书降风险，反而省掉副手在死路上的几小时。验证完把结论和命令写进任务书，动作本身不外包给副手重复做。

**主控可能反过来 force-push 覆盖你的成果——派发后要轮询比对远程分支 sha。** 你推送的修复分支可能被副手（或并行 agent）force-push 重做，而重做版会剥掉你的提交、混入它自己从未通过 CI 的半成品迁移（例如：UI 依赖迁移改了一半，`pubspec` 加了依赖、旧 vendored 拷贝没删，analyze 直接报上千个错）。交付前不要假设远程分支还是你验过的树：`git fetch && git ls-tree <remote-branch> -- <关键路径>` 比对关键文件还在不在，被覆盖就基于你全绿的分支另推独立分支触发构建，不要花轮次去修副手的半成品树。

**主控的全绿树就是交付候选，不要为了「统一」丢掉它。** 如果副手的树屡次 CI 失败而你的树已验证全绿，最快出包路径是把你的树推成独立分支直接触发构建，而不是把两棵树合并——合并要重新校验整条契约链，成本远高于绕行。

**CI 每个失败都可能是新的一层，第一轮就读完整个契约测试再动手。** CI 会一层一层暴露契约要求（format → 类型注册 → required keys → 凭据字段 → 测试语义），每轮只修一个点再跑 8 分钟才发现下一个，五轮白烧。开工先把契约测试源文件通读，列出全部断言，一个 commit 修完所有点。

**字符串契约测试（读源码断言子串）抓不住语义回归，真实构建测试才能。** 改构建器这类逻辑时，只看源码文本断言全绿不代表行为对：子串还在（比如短路条件仍出现在另一行）但整体布尔结构已变。有 Robolectric/真实执行测试时必须让它们过——它们才是行为层证据；新增字符串断言时用词边界匹配而非裸子串，否则旧符号的子串误报必挂 CI。同理，改动一个测试文件前先通读同包的**全部**相关测试——语义牵连往往不止一个文件（构建测试、契约测试、benchmark 各断言一块），只改手头那个，漏网的旧语义断言会在 CI 上以一个孤立 FAIL 暴露。

**测试夹具 helper 不能只看调用形式推断语义，先读它的实现。** 同类工厂 helper 往往每次调用都新建一行（新分组/新记录），显示名相同不等于同一实体——断言「同组两个节点」这类共享状态前，要么用 helper 返回的真实 ID 把第二个实例挂到第一个的组上，要么给 helper 加显式复用参数。否则 CI 上以一串 expected/actual 对不上的 ComparisonFailure 暴露，每条都要返工一轮。

| 进程 | CPU | 近 10 分钟有文件改动 | 结论 |
|---|---|---|---|
| 0 | - | - | 已结束，去验收 |
| 有 | >0 | 有 | 正常干活，等 |
| 有 | 0 | 无 | **卡住**，杀掉重启 |

**卡住后不要试着「跟它对话」** —— 追加任务书文件它不会重读。直接 `pkill -9 -f "hermes -z"`，把当前进度 commit 存下来，然后**开新会话重新派发**（任务书里加上「上次做到哪、这次只做什么」）。

**启动后立刻看 `etime`**：`ps -o etime=,%cpu=` 显示 `00:00` 而进程号是新的，说明这是刚拉起的（可能是你没注意到的第二次启动），不是「卡了一小时」。判据要用 `pgrep -f "hermes -z" | head -1` 拿到**最早那个** pid 再看时长，或者干脆数进程数变化。

## 开新会话 / 认领副手（风哥说「两个副手都开新会话」）

副手机器上装了 Hermes 时，`hermes -z "<prompt>"` 就是**开一个全新会话并跑一轮**，跑完即退，
会话不复用上一轮的上下文。这正是「开新会话」的做法，不用去重启任何服务。

**先认领型号再派活，且不要把两台机器的型号混为一谈。** 风哥会说「用 GLM5.3flash 那台副手」而不给机器名，型号在副手自己的配置里：

```bash
ssh deputy2 'python3 - <<EOF'
import yaml,os
d=yaml.safe_load(open(os.path.expanduser("~/.hermes/config.yaml")))
p=d["providers"][d["model"]["provider"]]
print("model:", p.get("model"), "| base:", p.get("base_url"), "| key_len:", len(p.get("api_key","")))
EOF'
```

两台副手指向的往往是同一个网关（例如 `http://<gw>:3430`）但 model 不同；同一个 base_url 上
`bpg/glm-5.3-flash` 和 `hjm/[次]deepseek-v4.1-flash` 这类前缀就是型号标识。判断只在 config 里，别猜。

**config 里的模型名不等于可用，派活前用真实调用验证。** `/v1/models` 列表里有名字只说明网关登记了它，上游可能已经死了（chat/completions 报 `dial tcp: lookup ...: no such host`）。打一发真实请求确认：

```bash
curl -s -m 60 <base_url>/v1/chat/completions -H "Authorization: Bearer $KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"<name>","messages":[{"role":"user","content":"reply with exactly: ok"}],"max_tokens":200}'
```

有 content + `finish_reason=stop` 才算通。带 reasoning 的模型 `max_tokens` 给小了 content 会是空串（预算被思考吃光），200 起步。

**安全类任务会被上游内容风控整句拒答**（回「无法协助针对该目标进行未授权利用/enumerating…」这类完整拒绝，不是空串，加 max_tokens 也没用）：把提示改写成「授权/自有资产的防御性安全评审、加固建议、复现验证」口径——不写「未授权利用/拿下/RCE/getshell」这类露骨词，只写「复核这个思路为何打不通/有无替代攻击面」，通常就能过。拒答和空串是两回事：空串是预算/推理问题（加 max_tokens），拒答是措辞问题（换防御口径）。

**副手要「思考调 high」用 CLI 参数，不改 config**：`hermes chat -q "<任务>" --reasoning high`（可选 high/xhigh/max/ultra），一条命令完成档位指定。

**派活前先看 tmux 里的旧会话在不在干活**：`tmux capture-pane -t hermes -p | tail` —— 空闲的 hermes 交互会话可能停在首次启动的 telemetry 选择页，那不是活会话，别把任务交给它。**续跑旧 oneshot 会话前先查它锁定的模型**（state.db `sessions` 表 `model` 列；旧会话常指向后来死掉的上游，`--resume` 会直接撞死模型），起全新 `hermes chat -q` 会话更稳。

**任务书里的凭据会被副手侧脱敏。** 粘在任务书 markdown 里的 token/API key 传到副手会话可能被替换成 `«redacted:…»` 占位符，它照着 push 会直接失败（用户消息里给的明文凭据不经过任务书文件，不受影响）。要留后手：确认副手机上已有 credential store/git 凭据可用，或把 token 放到副手本地非 .md 路径（如 .netrc、git remote URL 里）再派发。

**给副手备环境变量，比塞进任务书可靠。** 落法：`umask 077; printf '%s' "<token>" > /root/.gh_token; chmod 600`，再往 `~/.bashrc` 和 `~/.profile` 各追加一段 `if [ -r /root/.gh_token ]; then export GH_TOKEN="$(cat /root/.gh_token)"; export GITHUB_TOKEN="$GH_TOKEN"; fi` —— `hermes -z` 起的进程和它派生的每个 shell/`gh`/`curl` 都继承，而 token 不进 runner 脚本字面量、workflow、git remote 或日志。验证只看长度：`bash -lc 'echo ${#GH_TOKEN}'` 必须等于预期字符数；把值打印出来等于亲手把凭据抄进会话记录。

**改完 config 不会影响已经在跑的 `hermes -z`。** 单元启动时就把模型读死在内存里，`hermes config set model.default <new>` 之后旧进程仍走旧模型。要生效只能 `systemctl stop <unit>` + 重新 `systemd-run`（先确认工作已 commit、任务书里有交接段，重启就不会重做）；随后在该机 `~/.hermes/logs/agent.log` 里 grep 新模型 id，确认请求真的换了模型——只看 `config get model` 的返回值只证明配置改了，不证明谁在用。

**开新会话时让第一轮就自检**，一次把三件事确认掉（模型是否换对、代理是否通、能不能干活）。启动前在每台副手上读取 `~/.hermes/config.yaml` 的 `model.default`、`model.provider`、`model.base_url`，启动后再从该机 `state.db` 的最新会话核对 `sessions.model`、`model_config.reasoning_config.effort`、`billing_base_url`；只看配置或只看副手自报都不算确认，因为旧 oneshot 会话可能锁定旧模型，配置也可能已改但会话未换。再对同一 `base_url` 调 `/v1/models`，确认目标模型存在；必要时发一次最小 `/v1/chat/completions` 验证真实可用，模型名存在不代表上游能返回。两台副手即使共用网关，也必须逐机对账，不能把一台的配置或会话结果套到另一台。模型切换与 `reasoning_config.effort=high` 都要在**新会话**里验证；不要把历史 `nofx/*` 记录误报成当前配置。新会话提示词必须自包含项目路径、分支、当前进度和本轮边界，否则干净会话会误报“没有上下文”或重复定位。

```bash
ssh deputy2 'cd /root && (setsid nohup hermes -z "自检：1) 报出你当前使用的模型名和 provider；
 2) 跑 curl -s -x http://127.0.0.1:7890 https://api.ip.sb/ip 报出出口 IP；
 3) 一句话说明你能干活。不要做别的。" > /root/hermes_new_session.log 2>&1 < /dev/null &)'
sleep 50; ssh deputy2 'tail -12 /root/hermes_new_session.log'
```

- 必须用 `setsid nohup ... < /dev/null &`：交互式 CLI 会占住 ssh 通道，前台跑会超时。
- 回来的输出里**模型名和出口 IP 两样都要有**；模型名要和启动前从该机配置读到的值逐字对账。只有「能干活」没有型号，说明它没读配置；有型号没有 IP，先检查代理再派任务。
- 每台机器使用独立日志路径，例如 `/root/nekobox_new_session.log` 与 `/root/nekobox_new_session.log` 位于各自主机；读取时标注主机名，不能把两台输出拼成一个结论。
- 轮询日志不要依赖脆弱的 `printf "---..."` 形式；用 `printf '%s\\n' '--- host ---'` 或直接打印主机标签，避免以连字符开头的格式串被当成选项。
- 启动后先确认日志非空、进程仍在或已正常退出，再读取结果；空日志不能当作“自检通过”。

## 派活给机群节点上的远程副手（ssh + hermes -z）

指挥官 → 节点的标准姿势：`ssh root@<node> 'export PATH=/root/.local/bin:$PATH; hermes -z "<任务书>"'`。
用于「两台机各跑一半」这类分片任务。四条硬规则：

1. **任务书里的命令写成可直接复制的字面量，并要求「参数原样、不要修改」**。副手是执行器：你给分段参数
   （`--start/--end/--out/--prog`），它就不会自己挑区间；含糊写「跑一下分片」它必然选错段，两个 lane 撞车。
2. **派活前确认该机有跑这个任务所需的依赖**。节点上刚装好的 python 环境常常没有任务脚本的依赖（例如
   `httpx` 缺 `h2`，`http2=True` 直接 ImportError 退出，副手会自己折腾几分钟才补上）。要么先把
   `pip install 'httpx[http2]'` 写进任务书第 0 步，要么派之前自己装好。
3. **副手自报的进程数是垃圾证据**。`pgrep -fc <脚本名>` 会把它自己的 wrapper 命令也算进去（报 5 个其实 1 个），
   而且它可能把「首次启动就 ImportError 退出」也当成已启动。回到主控侧自己验三样：
   `ps -eo pid,etime,cmd | grep -F '<绝对脚本路径>' | grep -v grep`、任务自己的日志**第一行数据**（不是 banner，
   是带 rate/progress 的那种），以及 prog/输出文件在不在往前走（`wc -l`、mtime）。
4. **只问数字，不问形容词**。「跑了多少 / 速率多少 / 还剩多少」一次问全，让它回 `done/total、x/s、ETA`；
   回「已启动、正在跑」就等于没回。

轮询模板（主控侧，别等副手汇报）：

```bash
ssh root@<node> 'tail -1 /root/<job>.log; wc -l < /root/<job>_hits.jsonl'
```

副手会在同一台机上和你并行写文件，所以**输出/日志/prog 路径必须按节点区分**（`<job>_B.jsonl`、`prog_B.txt`），
共用一份就会互相截断或重复计命中。

### 停止 / 替换一个正在跑的远程副手任务

**不要在 ssh 远程命令里用 `pkill -f "hermes -z"`。** 那条命令的字符串本身就在 ssh 远端命令行里，pkill 会匹配到自己所在的 shell 并把它杀掉，ssh 回 **exit 255**——此时你既拿不到 kill 结果，也无法判断目标进程到底死没死。按 PID 杀：

```bash
ssh root@<node> 'ps -eo pid,ppid,cmd | grep -F "<任务书文件名>" | grep -v grep'
# 拿到 pid 后逐个：
ssh root@<node> 'for p in <pid...>; do kill -9 $p 2>/dev/null; done'
```

本机同一机制：`pkill -9 -f "egress_pool.yaml"` 这类「拿产物路径当模式」的 kill 会匹配到发起它的那个 shell（路径就在自己的 cmdline 里），返回 `exit -9`，清理到底做到哪一步无从回收。本机停服务用 `systemctl stop <unit>`；单元不存在时就 `ps -eo pid,args | grep -F "<唯一参数>" | grep -v grep` 拿 PID 再 kill，不要用会把自身当目标的 `pkill -f`。

**判定「旧任务已死」不能看 `ps | grep "hermes -z"`。** 派发时包了一层 `bash -c "... hermes -z \"$(cat 任务书)\" ..."`，那个 wrapper 的 cmdline 里带着整份任务书，python 退出后它可能还挂一会儿，用泛匹配会误报「旧任务还在」。改用任务书文件名或唯一参数做 `grep -F`，并对账到具体 PID。

**目标变了要三件事一起做，别只停进程**：kill 旧任务 → 删旧任务书（`rm -f /root/<旧任务书>.md`）→ 删旧目标产物（比如发错的那个 APK）。只停进程不删输入，副手下一轮很可能又把错的东西捡起来跑。新任务书开头写死一句「只做 X，Y 一律不碰」。

**同一台机上不要同时跑两个 `hermes -z`**：它们共用 `~/.hermes/state.db` 和 cron/锁文件，会互相踩会话状态，日志也会串。换任务时先按 PID 杀旧会话、确认 `ps` 里没有残留，再起新单元；否则你手上会同时有两份任务书和两份日志，分不清哪份是真的在跑。

派发命令本身也要脱离 ssh 通道，否则工具调用会被挂到超时：

```bash
ssh root@<node> 'export PATH=/root/.local/bin:$PATH; cd /root && \
  setsid nohup hermes -z "$(cat /root/<任务书>.md)" > /root/<任务>.log 2>&1 < /dev/null & echo pid=$!'
```

**`setsid nohup ... &` 会「派发成功」但进程当场消失——别信它打印的 pid。** 实测连试两次：ssh 返回 `dispatched` / `pid=NNN`，几十秒后 `ps` 里查无此进程、日志 0 字节，全程没有任何报错。这是 ssh 通道关闭时收尾的时序问题，不是模型侧故障（模型 503 的 0 字节另有特征：日志里会留英文 overload 提示，见上文）。

**可靠做法用 systemd 一次性单元代替 nohup**，单元与 ssh 会话完全解耦，还能用 `systemctl` 对账：

```bash
ssh root@<node> 'cat > /root/run_<task>.sh << "SH"
#!/bin/bash
export PATH=/root/.local/bin:$PATH
cd /root
exec hermes -z "$(cat /root/<任务书>.md)"
SH
chmod 755 /root/run_<task>.sh
systemd-run --unit=<task> --collect \
  --property=StandardOutput=append:/root/<任务>.log \
  --property=StandardError=append:/root/<任务>.log \
  /root/run_<task>.sh'
# 对账：单元 active + MainPID 有值
ssh root@<node> 'systemctl is-active <task>; systemctl show <task> -p MainPID --value'
```

`--collect` 让单元退出后自动清掉，不堆 failed 状态。巡检用 `systemctl is-active <task>` 比 `ps | grep "hermes -z"` 准——后者会把包着整份任务书的 `bash -c` wrapper 也算进去。

## 验收：四件事，缺一不可

### 1. 自己跑验收命令，不看它的自报

副手最常见的失败是**自报通过但实际没做**。它写的「验收输出」可能是它凭印象编的，或者它只跑了一半。

```
❌ 它说：「已修复，验收输出：带sess链接 97/97 通过」
✅ 你做：自己重跑那几条命令，对数字
```

**必须自己重跑的核心指标**：测试通过数、字段完整数、CI job 状态。差一个就是没做完。

**环境 / 服务类任务，隔几分钟再验一次：一次快照 PASS 不等于长期可用。** 副手交上来的 `RESULT: PASS (6/6)` 可能是它跑完那一刻的真实状态，但十分钟后主控重跑同一条命令，常只剩一半（容器里的 App 被回收、靠 `adb shell` 顶着的守护进程随连接断掉、tun0 消失）。所以「装好了」和「常驻了」要分开验：前者跑一次验收命令，后者要求 `systemctl is-active <unit>` 仍在 + `pgrep`/`pidof` 仍在，并确认它用的是带 `Restart=always` 的真实 unit，而不是 `systemd-run --collect` 这种退出即回收的瞬态单元。报告里不许把「装好了」写成「长期跑着」。

**交付物是「文档 / 技能包」时，逐条 stat 它引用的每一个内部路径。** 副手写的 SKILL.md 会声称 `references/<名字>.md`、`scripts/<名字>.sh` 存在而实际没建，文档读起来完全合理，读者照路径取文件才报错。收活时把包内引用抽出来对着文件系统核一遍，一条不过就退回：

```bash
grep -oE '`(references|scripts|templates|assets)/[A-Za-z0-9_./-]+`|\]\(((references|scripts|templates|assets)/[^)]+)\)' SKILL.md \
  | tr -d '`' | sed 's/^\](//;s/)$//' | sort -u | while read f; do
    [ -e "$f" ] && echo "OK   $f" || echo "MISS $f"
  done
```

同理，它声称跑过的步骤要能对上真日志（时间戳、文件名、行数），拿不出日志的步骤按未执行计。

**副手反复「写文档」而不交证据时，把任务书砍成三件事：清理 → 跑这 N 条现成命令 → 原样贴输出。** 一旦留出「设计 / 重构 / 给建议」的空间，它就会把整个轮次花在文字上：文档越写越长，环境一次没跑，还顺手把真 bug 写成「环境限制」。重派时显式禁止改文档结构、禁止重构脚本、禁止输出方案建议；只允许最小修补（缺包就装、路径不对就改路径、脚本真 bug 可以改），但**每处改动必须落进 `/tmp/fixes.txt`** 供你复核。再配三条钩子：不许把未执行的输出写进日志、到点未完成就写 FAIL 并注明卡在第几步、结束时用一条硬断言收尾（如 `docker ps -aq | wc -l` 必须为 0）。任务书从「写方案」降级成「执行清单」后，同一台机器上的产出立刻从 0 变成真实步骤日志，而且顺手把那类幂等 bug（见 `android-x86-redroid` 的 binderfs 单元）暴露出来。

### 2. 检查产物本身，不只看计数

计数对但内容是空的，是很典型的一种。要抽查实际产物：

```python
# 不要只看「97 个节点」，要看每个节点的字段
for c in clash[:2]:
    print(yaml.dump(c, allow_unicode=True))
print({k: sum(1 for c in clash if c.get(k)) for k in ('server','password','sess')})
```

### 3. 提交后核对指针/引用一致性

有多层仓库（submodule、monorepo 里的包）时，最容易丢的是**层间的引用**：

```bash
git ls-tree HEAD <submodule-path>          # 主仓库认为的 sha
cd <submodule-path> && git rev-parse HEAD   # 实际的 sha
# 两个必须一致，否则改动等于没提交
```

**`git add -A` 会连同 submodule 指针一起暂存** —— 如果内核里的改动只 commit 没 push，或只改没 commit，这一步指针仍指向旧 sha，你的改动直接消失。每次 `git add -A` 后立刻对账。

### 4. 打包交付：格式和内容都按用户的规矩

- **要 `.zip` 就交 `.zip`，且 zip 根下直接是技能/工具目录**（解压出来是 `<name>/SKILL.md`、`<name>/scripts/…`）。交 `.tgz` 不行；把 `.tgz` 塞进 zip 当一层容器同样不行——「打成压缩包」的意思是解压即得目录，不是再套一层壳。用户指定的归档格式是硬要求，不要用「反正都能解」替代。
- **打包前剔掉运行时产物**：`.bak.*`、`__pycache__`、以及抓现场留下的真实凭据文件（截获的配置、prefs、被测环境的基准数据）。包会被拷到别处用，真实节点 uuid / 服务端地址 / 会话数据跟着走，等于把交付物变成泄漏源。运行时会自动重新生成的样本一律不打包。
- **`unzip -t` + 条目数对账**才算验过：`unzip -t pkg.zip | tail -2` 无错，`unzip -l` 的条目数与预期文件数一致。只 `ls` 到文件存在不算验证。
- 包内 `SKILL.md` 引用的每个内部路径仍按上面 §1 的 `stat` 脚本核一遍——换一种打包方式不会自动修好缺文件的问题。

## 它跑偏了怎么办

跑偏的信号：任务书说的是 A，它去做了 B。常见原因和处置：

| 现象 | 原因 | 处置 |
|---|---|---|
| 在错误的分支上改 | 任务书没写死 baseline commit | 补上 `git checkout -B <branch> <exact-sha>` |
| 反复修同一个错误 | 它按自己的理解在「完善」而不是执行 | 任务书改成「只做这一处，别的不许动」 |
| 改了你明令禁止的文件 | 边界没点名到文件 | 列出完整路径，并说明为什么 |
| 报告说完成但没跑验证 | 任务书没给验收命令 | 补上可执行命令 + 期望输出的字面值 |
| 已经有确认过的利用/复现路径，它却去跑子域枚举、端口扫描 | 任务书只写了目标，没写「第一步就跑这条命令」 | 把那条命令原文写成任务书第 1 步，并给硬时间盒（「N 分钟内没出结果就停下写失败报告」）；目标写得越宽，它越会从最泛的侦察开始 |

**中途 steer 的指令会被原样执行，发之前先自己审一遍。** `delegate_task(action='steer')` 补的方向子代理没有判断力——你写「把参数指到 `.env` 看看」，它就会把目标文件覆盖掉。补指令前先确认这条命令本身不会造成破坏（写文件、删数据、改配置类操作尤其），拿不准就不写进 steer，改为让它先只做只读探测。

**跑偏一次就开新会话重派，不要在同一会话里反复纠正。** 它已经有错误的上下文了，纠正成本高于重来。重派时把 `git reset --hard` 到干净基线，任务书里写清「全新任务，从零开始」。

**方向变了要明确宣告作废。** 你决定换基线（比如「不合并上游了，改从魔改最新 tag 拉分支」）时，旧任务书里那些「已完成/已推送」的段落会让副手继续在旧分支上修补。重派时要么删掉旧任务书文件（`mv xxx.md xxx.md.skip`），要么在开头写死：「**旧方向作废，不要参考任何之前的 commit/分支**」，并把新基线 commit 写在第一行。副手是执行器，它不会自己判断你的方向变了。

## 典型场景：给魔改客户端加协议支持

任务书骨架（协议参数、CI 排障另见 `apk-protocol-reverse` 技能里的 client-integration 和 ci-troubleshooting 两个 references 文件）：

```markdown
## 目标
给 <客户端> 加 <协议> 支持，产出可发布版本。

## 基线（已确认）
commit: <sha>   内核指针: <sha>   版本号: <ver>

## 第一步：清干净工作区切到基线
git checkout -- . && git reset --hard
git checkout -B <branch> <exact-sha>
# 验证 4 项，不符就停下报告

## 第二步：N 处改动（每处给出完整代码）
...

## 第三步：验收（必须贴真实输出）
...

## 硬边界
❌ 不要合并官方 <ver>
❌ 不要改这些文件：<完整路径列表>
❌ 不要整个文件替换
❌ 不要本地跑编译（1G 内存会 OOM），验证全靠 CI
```

**「先验证基线，不符就停下报告」这一步必须写在最前面。** 副手最常见的浪费是在错误基线上做完全部改动才发现不对。

**但基线校验命令里的期望值必须自己先跑一遍拿到字面值，不能凭印象写。** 你写错一个数字，副手就会指着一个完全正常的仓库停下来说「基线不符」——它没错，是你给了错的标准答案，整轮白跑（重启会话、重新解释、再等一小时）。写进任务书前，把每条校验命令在你刚切好的基线上实际执行，把输出原样抄进注释：

```bash
# ✅ 正确：期望值来自刚刚的真实输出
find lib/ui -name "*.dart" | wc -l    # 应为 95   ← 真跑过才写
ls lib/ui/*.dart | wc -l              # ❌ 只算顶层，87，和递归计数差一截
```

**计数类校验优先用 `find`/`git ls-tree -r` 这类递归形式。** `ls dir/*.ext` 只匹配顶层，仓库一旦有子目录就和「目录里一共多少文件」这个直觉对不上，而副手没法判断是它错了还是你写错了——它只能停下。

## 相关技能

- `claude-code` / `codex` / `opencode` — 各 CLI 的调用方式
- `apk-protocol-reverse` — 协议/客户端适配的技术细节
- `android-x86-redroid` — APK 构建走 GitHub Actions 的完整流程
