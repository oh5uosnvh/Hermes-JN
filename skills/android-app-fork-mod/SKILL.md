---
name: android-app-fork-mod
version: 1.0.0
author: yufeng
license: private
description: "Use when 二改开源安卓 App：换包名共存、拔限制、打包资产、CI 出 APK。"
metadata:
  hermes:
    tags: [android, fork, ci, github-actions, apk]
    related_skills: [proxy-client-fork-maintenance, apk-redteam-pipeline]
---

# 开源安卓 App 二改（fork → 改 → CI 出包）

## When to Use

- 风哥给一个开源安卓 App 要求二改：换包名与官方版共存、移除内置限制（字数/审查/功能墙）、注入人格或资产库、打包内置资源
- 仓库没有现成 CI，需要从零搭 GitHub Actions 出 APK
- 判断路线：目标源码公开 → 本技能（fork 源码重编）；拿不到源码 → apk-redteam-pipeline 的 smali 路线
- 代理客户端（NekoBox/FlClash 族）内核级改造 → 走 `proxy-client-fork-maintenance`，不重复这里

目标源码公开时的默认路线是 fork 源码重编，不是逆向 APK——源码级改动可维护、可跟随上游、出包走 CI。

## 开工：fork 与工作树

- **无 `gh` 时用 GitHub API 直连 fork**：`export GH_TOKEN=<token>` 后先 `curl -fsS -H "Authorization: Bearer $GH_TOKEN" https://api.github.com/user` 拿 login，再 `POST /repos/{owner}/{repo}/forks -d '{}'`，最后 `GET /repos/{user}/{repo}` 核对 fork 名与 clone_url（fork 名会跟随上游大小写，如 `dsh-go`→`dsh-Go`，以读回值为准）。token 是 secret：只经进程环境或请求头使用，不写进 git remote、脚本字面量或日志。
- **复用已 clone 的树，不重复拉大仓库**：上游数百 MB 的仓库，`git remote add fork <fork_url>` + `git checkout -b feat/xxx` + push 即可，比重新 clone 快得多；浅克隆（`--depth 1`）也能推新分支。
- **大仓库/大依赖安装放持久盘，别用 /tmp**：/tmp 常是 ~1GB 的 tmpfs，`git clone` 大仓库或 `npm install` 大包（如 DSH 全套 673 包）会 ENOSPC。开工先 `df -h /tmp`，工作目录放 `/root/work` 这类持久盘；跨文件系统 mv 是拷贝+删除，磁盘够再搬。

## 流程

1. **定基线并验证源码对应关系**：按用户指定选正式版或最新 pre-release，不擅自把 pre 换成正式版。用 Releases API 核对 `prerelease`、发布时间、资产，再解析 tag（annotated tag 要递归解引用到 commit），读取该 commit 的 `versionName/versionCode` 并对照发布说明与 APK。三步实测命令缺一不可：`curl -s https://api.github.com/repos/<o>/<r>/branches` 列分支（本地 clone 的分支表常是陈旧的，别只信 `git branch -r`）、`git tag -l | grep -i <关键字>` 列 tag、`git show <tag>^{commit}:<build.gradle 路径> | grep -E 'versionCode|versionName'` 读树里真实版本。**列 tag 一律用 `grep`，不用 `head`/`tail`**：`0-beta-*` 这类 tag 的字典序和 `0.7-preview`、`1.15` 交错，截断会整批漏掉 beta tag，于是误判「仓库没有这个版本」。若全部 beta tag 都解引用到同一个稳定版 commit、且该 commit 的 versionCode 远低于 release 标题里的 build 号，说明发布二进制出自私有源、公开树没跟进——此时只有「APK 补丁」或「退回公开树那个版本改源码」两条路，列清证据让用户拍板，不要自行假设源码可用，也不要擅自把版本要求降级。`target_commitish=main`、tag 名称和 Release 标题都不能证明源码已同步；tag/main 仍是旧版本时，不只改版本号冒充新版。报告源码/二进制差异；用户确认 APK 路线后以官方 APK 为基线，加载 `apk-redteam-pipeline`，不把尚未验证的重打包方案写成已跑通。源码路线读 BUILDING.md / .gitmodules 并按需初始化子模块，避免缺原生依赖。
2. **改包名共存**：`applicationId` 是唯一身份源。manifest 里 `${applicationId}` 模板的 authority（FileProvider/Shizuku）自动跟随，不用动；要抓的是硬编码——`grep -rn '"<原包名>' --include="*.kt" --include="*.xml" src/`，重点 `res/xml/shortcuts.xml` 的 targetPackage/targetClass 和仓库里 `PACKAGE_NAME` 常量类。action 字符串、序列化 descriptor 里的包名不影响共存，不动。
3. **拔内置限制**：先找校验函数本体再找全部调用面（设置页 Save 按钮、CLI/config 写入器、提示词组装处），在函数体一处短路（恒返回 Ok/true）比逐个调用点改稳——所有写入面同时解锁。注意 Kotlin `if (true) return X` 之后的死代码只是 warning 不是 error，可保留原逻辑做回滚参考。
4. **打资产 + 首启 seed**：资产放 `src/main/assets/`。seed 代码挂在仓库 init 里（App 首次扫描前），必须 `runCatching` 包住——Application/Repository init 抛异常 = 应用永久起不来的 crash 循环。解压带三件：zip-slip 防护（条目名含 `..` 或 `/` 开头跳过）、marker 文件防重复解压、逐条目跳过已存在文件。磁盘扫描型仓库（按目录收录）解压即生效，无需注册表写入。
5. **重定向应用内更新**：检查 `RELEASE_REPO`、更新渠道及鉴权能力；指向私库不等于更新器可读取。未实现安全鉴权时明确改用手动更新或禁用自动检查，不把 PAT 烘焙进 APK。versionCode 必须递增，签名保持一致；包名不同才可与官方共存。
6. **搭 CI**：上游无 workflow 就从零写（见下方 CI 清单），push 触发 + workflow_dispatch 双通道。dispatch 入口（release 上传）用 inputs 传 tag。仓库隐私架构见坑区的「fork 转私」条目。
7. **UI 行为类改动**（弹窗手势/收回逻辑等）：先画出允许/禁止的退出矩阵，再查项目实际 Material3 版本的实现；分别验证标题拖动、列表拖动/惯性、点选、完成、遮罩、系统返回和重新打开。不要把特定版本的 `confirmValueChange` 或 `onDismissRequest` 行为当成跨版本保证。仅禁止列表拖动退出时，在列表边界消费剩余滚动，不要顺手把全部返回路径置空；确需限制退出时，也要验证保留的按钮和标题拖动在面板动画、旋转、后台恢复后仍可达。源码标记只证明补丁存在，不能证明手势或无卡死。无真机时将运行时行为标为待验收。
8. **验收后交付**：artifact 下载解包验证（见下），sha256 落盘，传到自己的 GitHub Release（应用内更新器靠它），`MEDIA:` 直发 APK + sha256 + 下载链接，不贴代码。

> 版本链路：改 UI 行为/修 bug → versionCode+1 + versionName 后缀+1 → commit 到私库 → 触发构建机 workflow（带 release_tag input）→ APK 落私库 Release → 下载验证 → 交付。

## 执行与切线纪律

- 用户确认路线后直接落地补丁、推送并触发 CI；不以反复说明「将会构建」代替实际运行。状态必须绑定真实 commit/run URL：未出现新 run 就明确尚未启动，旧版成功 run 不充当新版进度。
- 用户从专项修复切到官方新基线时，停止相关副手，隔离它们已写入的未提交改动；新 worktree/分支只接入当前要求的人格、技能和共存改动，不夹带未验收的性能补丁或旧手势策略。停止请求不保证副手从未写文件，切线后检查 diff 再建交付提交。切线时**复用上一路线已产出的资产包**（技能 zip + manifest + 人格原文），直接拷进新路线的 assets 目录，不重新打包——重打一次就多一次「字节变了」的风险，哈希对账白做。
- 全部编译、重打包、签名与 Android/JVM 测试在 GitHub 执行；本机只做读取、源码/资源编辑及轻量静态检查。检查真实工具与凭据配置，不把记忆中的文件路径当存在性证明；凭据只通过安全存储、进程环境或内存请求头使用，不复制进补丁脚本、命令字面量、Git remote 或交付资产。
- **派 GA-only 任务前先把本机编译链清干净，并在任务书里点名禁用。** 要点名到命令：`gradle` / `gomobile` / `kotlinc` / `d8` / `aapt2` / `keytool` 一律不许本地跑，本机只允许 git 操作和纯 Python 对账（技能数/文件数、逐文件 sha256、人格哈希）。开工先 kill 上一轮遗留的构建进程并看 `free -m` 可用内存回升——OpenMinis 这类仓库的 `gomobile bind`（rclone AAR）会把小机器的 swap 打到 1.6G、物理内存只剩百来 MB，跑到一半才 OOM，白等十几分钟。同一条任务书里还要**重述 CI 地雷**——副手不读本技能，你不写它就踩：明确禁用 `android-actions/setup-android@v3`（该包已从 SDK 仓库下架，必挂）、给出 runner 自带 SDK 的实际路径、NDK 装包重试、`-Xmx6g` 与 `kotlin.daemon.jvmargs`、以及 push+dispatch 会触发两个 run。
- **JVM 才能得出的结论要日志，不要文采。** gradle 测试结果、`apksigner verify`、`apkanalyzer` 这三类必须让副手贴 Actions 日志原文；只给「已验证通过」四个字按未执行计。源码搜索、行号引用、括号配平都只算静态线索。
- 内置人格保留用户指定原文并记录原文哈希；技能与宿主插件分开盘点。技能文档随包存在不等于 Hermes Python 插件已能在 Android 宿主注册运行；没有适配并验收的插件不得宣称「全部插件已集成」。给 App 加插件中心（GitHub 地址安装 / 第三方插件生态移植）的做法、判型与降级口径见 [references/plugin-system-integration.md](references/plugin-system-integration.md)。

## 卡死 / ANR 排查

- 用户没有日志时仍主动检查代码和既有监测链，不反复要求同一份不存在的日志；把已证实缺陷、风险假设、尚未复现的用户症状分开汇报。
- 先区分主线程阻塞、模态窗口持有输入与系统悬浮窗触摸区域；返回失效不等于 ANR，截图里的浮条也不等于全屏拦截。具体取证与回归设计见 [references/android-ui-freeze.md](references/android-ui-freeze.md)。
- 修改必须有能失败的针对性测试；流式更新节流要覆盖最终 flush、取消、工具边界和异常。全部编译、构建和 JVM/设备测试走 GitHub Actions；未能真机复现时只交付候选修复并明确限制。

## 首次搭 CI 清单（ubuntu-latest 出安卓包）

- **不要用 `android-actions/setup-android@v3`**——它安装的 `tools` 包已从 SDK 仓库下架，该步必挂。runner 自带完整 SDK（`$ANDROID_HOME=/usr/local/lib/android/sdk`），直接用：`SDKM="$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager"`（latest 不在时 `find $ANDROID_HOME/cmdline-tools -name sdkmanager` 兜底）。
- **sdkmanager 装 NDK 包重试循环**：CDN 拉 NDK zip 会中途损坏（等 45 分钟后报 Zip 错误），包 4 次重试 + 每次失败清 `ndk/<ver>` 和 `.temp` 再来。装 `ndk;<r28+>`、`cmake;3.22.1`、`platforms;android-<compileSdk>`、`build-tools;35.0.0`，并 `echo ANDROID_NDK_HOME=... >> $GITHUB_ENV`。
- **大文件 Kotlin 编译 OOM**：单文件上万行的项目，gradle.properties 默认 `-Xmx2048m` 会让 compiler backend 抛 OutOfMemoryError（表现为 `Couldn't transform method node` 的内部错误栈，不是直白的 OOM）。上 `-Xmx6g -XX:MaxMetaspaceSize=1g` + `kotlin.daemon.jvmargs=-Xmx4g`，runner 16G 内存扛得住。
- **构建期要读的 properties 模板先复制**：仓库只提交 `.example` 时，CI 里（或直接提交一份）补上真实文件，空值能编过。
- **release 走 debug 签名配置的仓库无需 keystore**，`assembleRelease` 直接出可安装包。
- **「只编译不打包」的快车道只在 classpath 能自洽时成立**：想用 `:app:compileGithubDebugKotlin` 把反馈从 12 分钟压到 5 分钟，前提是依赖里没有靠 native-deps 步骤产出的文件——`libs/rclone.aar` 这类产物不存在时，Gradle 在 `checkAarMetadata` 阶段就报 `Could not find :rclone:`，编译一步都没跑。先在 CI 里确认该 artifact 由哪一步生成、能否只跑那一步（gomobile 建 rclone 本身就要 5–8 分钟，等于没省），不能省就删掉快车道，别留一个永远红的 workflow 干扰判断。
- **push + dispatch 双触发会跑两个 run**：留一个，另一个 cancel（`POST /actions/runs/{id}/cancel`）；已完成的 cancel 返 409 不用管。
- **排错只看三层**：`/actions/runs/{id}/jobs` 拿 step 级结论 → 定位失败 step → 拉 job 日志 grep `##[error]`。Kotlin 编译错在 `e: file://...行:列`，一行一个。每轮修一层，改完 push 让 CI 重跑，别攒。

## 出包验收（不过不交付）

- 用 `apkanalyzer manifest application-id` 或 `aapt dump badging` 解析真实 applicationId/versionCode；字符串池出现目标包名不能证明安装身份正确。用 `apksigner verify --verbose --print-certs` 验签并与上一版证书对比，保证可覆盖升级；签名块魔数只作结构线索，不作验签结论。
- 解包逐项核验资产、原生库和 dex，并按实际扫描/提取算法核验完整技能树；有设备时额外验证沙箱执行命令，不把文件存在当运行成功。
- sha256 写进交付说明；发布后读回确切 Release/asset 的名称、大小和状态，必要时下载比对哈希。私库未登录不可读属于预期，302 本身不证明下载内容正确。

## 官方 APK 路线补充

- OpenMinis 官方 `0-beta-build44`（1.16-beta.6）需与同名旧源码分开：在 GitHub 用 apktool 3.0.3 解码，真实 R8 `Ld3/v;->a(Context)` 是 SoulStore ensureExists，`Lv3/w1;` 构造函数第一次 `t(Z)` 前是技能首次扫描入口。对签名/字符串/出现次数做断言，版本变化必须重新定位，不盲套混淆名。
- 保留官方校验：注入独立 Seed helper，Soul 仅首次缺失时从原样资产 seed；skills 首扫前安全解包到 `files/minis-global/skills`，不覆盖用户文件，全部成功才写版本 marker。helper 可在 GitHub javac→d8 后做最小 helper.apk，再用 apktool d -r 提取 smali 合入；不需要本机 Java。
- apktool 3 的 `apktool.yml` versionCode 写裸数字 `142`，不能加引号（否则 NumberFormatException）。技能根前缀保留末尾斜线，例如 `n[:-len('SKILL.md')]`；最长前缀匹配全文件后断言直接子目录 SKILL.md 数与源技能根数一致，防止 `//SKILL.md`。
- 共存补必要 intent 目标，不替换类名：静态快捷方式 targetPackage、manifest authorities 和自定义签名权限；beta44 还含 OAuth HTML 的 `package=com.openminis.app;end` 和无障碍扁平组件 `com.openminis.app/.accessibility.MinisAccessibilityService`。后者要变成 `新包名/com.openminis.app.accessibility.MinisAccessibilityService`，保留真实类全名。
- 独立新签名要在 CI 对旧版 release APK 运行 apksigner 并比证书 SHA256，再决定能否覆盖；不能因包名/versionCode 正确就宣称覆盖升级。构建结果只私库 release，公开构建 run 读回 artifacts total_count 必须为 0。
- OpenMinis（Minis）1.16 系列只发二进制，公开树停在 1.15 / versionCode 37：要改 1.16 只能打 APK，用户同意退回时走 1.15 源码省事得多。1.15 源码里人格、技能、模型三处的确切文件与行号，以及「单份 SOUL.md 改多人格预设」「模型刷新要替换不要追加」的实现要点，见 [references/minis-android-115-source-map.md](references/minis-android-115-source-map.md)。

## 坑

- **内置 Agent 预设/人格前先查耦合面**：要移植的「人格」文本（agent.cordis.yml 的 persona/prefix）常引用一堆 `xxx_*` 工具、subagent 角色和 skill 工具，这些都实现在源仓库的 lib/ 里。只拷人格文本 + 技能 md，目标项目挂载预设后会引用不存在的工具、跑不起来。要么整套插件一起内置，要么明确降级为「只放文本、工具缺失」并说明限制。动手前读源项目人格文件的 import 与工具引用，以及「首次落地到 $HOME/...」的注册/同步逻辑，确认目标项目的发现机制（插件扫描 presets/ 目录 vs 启动代码拷贝到 user preset 目录）再定内置方案。
- **开工前把硬阻塞和路线分叉一次性问清，再埋头改**：缺 token/secret、版本升级会迫使全部补丁重 pin、或要内置的组件与宿主强耦合时，先用 clarify 给「推荐项优先」的选项问 scope 与版本——选错版本意味着成百上千处补丁重做。用户已在对话里给的明文决定直接照做，不二次确认。
- **Kotlin 块注释会嵌套——KDoc 里写 `/*` 直接编译不过**：Kotlin 的 `/* */` 支持嵌套，注释正文里出现 `lib/*.js`、`skills/**.md`、`presets/*` 这类路径会当成新的注释开始，编译器报的位置是文件末尾 `Unclosed comment` + 前面某个花括号 `Missing '}'`，指向的不是真错处。手写注入代码时把注释里的星号换成全角 `＊` 或写成 `\*`，落盘后跑一遍「字符串/注释配平」检查（逐字符状态机：跳过 `"""`、`"`、`'`，统计 `/*` 与 `*/` 深度，结束时深度必须为 0）再 push。
- **Python 生成 Kotlin 代码经 shell heredoc 落盘会吃转义**：`replace("\\", "/")` 这类字符字面量经 bash 双引号 heredoc 后变成非法 Kotlin（编译报 `Expecting '"'`）。注入代码用 patch/write_file 工具直写文件，或写成 `replace('\\', '/')` 单引号字符字面量；落盘后括号/引号配平检查一遍再 push。
- **资产注入文本保持字节级原样**：风哥要求「原汁原味一字未改」的人格/文档类内容，拼接时不得改写、重新排版或去掉转义；包一层分隔说明可以，正文不动。
- **按扫描器实际层级转换技能包，并保留全部配套文件**：OpenMinis 的 `SkillDiskSignature.skillIdsOnDisk` 只认直接子目录中的 `SKILL.md`。先遍历压缩包内所有 `SKILL.md`，建立「原技能根前缀 → 唯一目标目录」映射，再按最长匹配前缀重定位该根下的每一个文件（包括脚本、参考文档和资源文件），不能只处理名字包含 `SKILL.md` 的条目，否则技能可见但辅助文件全丢。检查重名、目标路径约束、源/目标逐文件哈希和文件数量，再模拟新装及旧 marker 升级；换版本 marker 触发重新 seed，但不得覆盖用户已编辑的内容。
- **APK 内资产要「模拟运行」验证**：不能只验文件在不在 APK 里——用 Python 对 assets 里的 zip 按提取代码的同样规则模拟一遍，输出目录数/抽样点名，和预期对上才算验收过。qyg.1 就是资产在但结构错，装到手机上才发现。模拟时**先建前缀映射再重定位**：第一步把每个 `*/SKILL.md` 的父路径收集成前缀表（最长优先），第二步按前缀把该目录下**所有**条目重定位；只在「条目自身路径里含 SKILL.md」时才算文件，会把 910 个文件数成 400（只数到 SKILL.md 本身），看起来「文件数=技能数」却没人发现辅助文件全没算进去。技能数与文件数两个数都要报，且源 zip 的 sha256 要与打进 APK 的那个字节一致。
- **区分补丁存在、构建通过和行为验证**：源码搜索/括号计数只作静态检查；用构建实际 checkout SHA 对齐补丁，运行针对变更的测试并读取结果。UI/卡死类必须另有手势测试或主线程响应测试；只有 assemble 成功时不得报告「已修复」。截图徽章或模型列表可见也不能证明推理请求、密钥和工具调用都已通过。
- **改限制先确认上游有没有把校验做成安全特性**：校验逻辑如果同时防真实破坏（如 zip-slip、SQL 注入），只拆「体验限制」层，防护层保留并在注释里写明哪层被短路了。
- **「拉取/刷新」类列表改语义先找持久化写入点**：追加与替换是两种语义，只改 API 层没用——合并通常发生在设置页 ViewModel 或 store 的 `existing + fetched` 里。改成替换后必须同时满足：拉取失败保留原表不清空、重复拉取幂等（结果集合 = 本次拉到的集合）。验收贴「拉取前 N 条 → 拉取后 M 条」实测对比，不拿代码 diff 充当行为证据。
- **同一分支 push 和手动 dispatch 撞车**：见 CI 清单第 6 条，先 cancel 再盯，避免拿到过时 run 的产物。
- **改代码前先确认在哪个分支上**：本地 clone 可能还停在之前建的辅助分支（如构建机 workflow 分支），在错误分支上 patch 源码会把改动打到上游干净代码上——patch 前先 `git branch --show-current`，交付提交前再确认一次 HEAD 是私库工作分支。
- **私有二改先设计存储与构建隐私**：公开 fork 不能直接转 private 时，新建独立私仓迁移；浅克隆推送缺对象先补全历史。用户要求私有后，源码、资源和 APK 都只入私仓，不能继续双推公开仓。若另用公开构建仓，只放 workflow，限制触发者、使用最小权限 secret、checkout 禁止持久化凭据，并把产物直接上传私库；不要在公开 run 上传 APK、私有源码缓存或包含源码/凭据的日志，登录才能下载的公开仓 artifact 也不等于私有。分支重置、删 tag 和代码搜索零命中不证明旧提交/运行产物不可访问，报告必须说明清理范围与历史暴露限制。
- **私库 Actions 配额用尽的表现是「0 step 秒挂」**：run 创建后 5–10 秒就 `completed/failure` 且 `jobs[0].steps` 为空（length=0），或者跑到一半 step 变 `cancelled` 而 run 卡在 `in_progress` —— 这是账户级配额/账单拦截，不是 workflow 或代码问题，改 YAML 重发无用。判据：同一 workflow 之前同一分支刚成功过，之后每个 dispatch 都秒挂。处置：把源码留在私库，构建放到**公开仓库**（fork 或独立空仓）跑，用 PAT checkout 私库 `repository: owner/private-repo` + `ref: <分支>`，产物用 PAT 直传私库 release；公开仓这次 run 的 artifacts 必须为 0（`total_count` 读回核对），日志里不打印源码与凭据。已验证：改走这条路后同一天出包成功。公开仓里**已注册**的 workflow 才能 dispatch——新加的文件只存在于非默认分支时 `POST /actions/workflows/<file>/dispatches` 返 404，此时改造已有 workflow 加 `source_ref` input 比重建快。
- **不要再从 runner shutdown 推导私库时限**：`runner received shutdown signal` 仅证明 runner 被终止；检查取消来源、实际 RAM、OOM、超时、平台事件及可读取的配额。多个相似失败仍不足以证明固定时间上限，权限不足的 billing 响应不能补足该证据。R8 关闭会改变包体和运行时特征，应作为独立实验验收，不能宣称必然治好终止问题。缓存 key 应含工具链/依赖输入并用 restore-keys 复用，不能永久固定以掩盖依赖变化。
- **secret 加密上传**：PUT /repos/{repo}/actions/secrets 需要 libsodium sealed box 加密，用 pynacl：base64 decode 仓库 public-key → SealedBox.encrypt(secret) → base64 → encrypted_value。装不上 pynacl 的环境用 `python3.13 -m pip install --break-system-packages pynacl`。