---
name: proxy-client-fork-maintenance
description: "Use when 魔改 NekoBox/FlClash 改造、内核升级、CI 出包 APK。"
---

# 魔改代理客户端 fork 维护

NekoBox/FlClash 私有 fork 的代码改造 → CI 出包 → APK 交付。风哥发需求直接开工，不问确认。

## 仓库版图
- `oh5uosnvh/Neko-UI` — NekoBox Android 主仓（UI / Clash-YAML 转换层 / libcore）。CI：`.github/workflows/build.yml`（workflow_dispatch，inputs: release_tag / version_code / signed）
- `oh5uosnvh/sing-box`（私有）— 内核 fork，1.14.x-neko 是基于上游 v1.14.4 的移植树；协议源码存在、编译通过不代表运行时适配完成，必须逐项验收。pinned commit 在 `buildScript/lib/core/get_source_env.sh`（COMMIT_SING_BOX），clone URL 同文件（SING_BOX_REPO_URL）
- `oh5uosnvh/Nekobox-MG` — 协议模块集合（shanlian / viewTurbo / fastup / oppa / x365），CI checkout pinned ref 后按 go.mod replace 路径就位
- `oh5uosnvh/flclash-private` + `oh5uosnvh/flclash-mg` — FlClash 族（内核在 `core/Clash.Meta` submodule）
- 内核依赖 replace 全走 `../../<dep>`，CI 用 `buildScript/lib/core/get_source.sh` checkout（私有依赖需 SING_BOX_CLONE_TOKEN 认证）
- GitHub token：`/root/.git_token`；没有就等风哥在消息里给，不要猜

## 硬约束
- 低内存执行机禁止本地 Gradle / assemble / Flutter；gomobile/gobind 全包生成也按重型构建放 CI，不能因它是 Go 工具就当轻量检查。纯 Go 检查先核对可用内存、swap 与临时目录挂载，显式限并发（如 `GOMAXPROCS=2 go test -p 2 ...`），每机同时只跑一组重型测试；swap 是缓冲，不是允许多组构建并跑的容量。资源诊断与恢复见内核升级参考第 10 节。
- `release_tag` 禁止含 `pre`（发布代号保留给风哥发版），用 `1.4.2-mg-debug-<名>`
- APK versionCode = dispatch 的 `version_code` × 5；必须大于用户手机上已装的版本号，否则覆盖安装被拒
- 每个改动必须同步更新测试；CI 全量 JVM 测试全绿才出包。验收分别报告“编译/签名产物”和“运行时/协议可用”，不以静态 PASS 数、mock 或 artifact 存在代替适配完成；用户报告全部协议失效时先验证公共运行链，再逐协议回归。
- 分支纪律：从「最近成功 run 的 commit」切新分支干活；不动发布 tag

## 流程
1. **定基线**：GitHub API 查最近成功 run，锁定分支+sha。本地 clone 过期先 fetch，别基于旧树改
2. **先验 App 完整生成配置，再改代码与测试**：从真实 ConfigBuilder 分别导出正式连接和延迟测试的最终 JSON（含 custom merge），先用目标内核与完整生产注册表解码原文，必须包含 inbounds、DNS、outbounds、route.rules/rule_set、experimental。然后执行可在测试环境运行的 New → Start → Close；Android TUN 的实际启动另设设备门槛，不为避平台依赖删掉其 decode 检查。DNS 子图投影只证明 DNS，不能证明整份配置兼容；手写最小配置只测桥接。覆盖 HEV/mixed、native TUN、IPv4/IPv6、sniff 各模式、resolveDestination、默认/订阅/selector/FakeDNS；同时盘点入站、TUN、DNS、路由和 outbound 已删除字段。改动后搜索整个 `app/src/test` 树中断言旧行为的测试、fixture 和字符串断言，全部改齐再 push。
3. **本地自检**：先跑可执行的行为测试与实际 tagged Go 构建，再用字符串契约检查补漏；输出真实退出码和覆盖边界。静态 PASS 数量不能代替 DNS 异步、FD 生命周期、平台注册及协议 round-trip 测试；被 skip 的关键测试必须列未验收。独立审查测试红转绿后，把有效 fixture 纳入最终源码与 CI，并核对测试使用的实现哈希等于准备提交的文件；不要把仅存在副手临时目录中的绿灯当成最终分支持续受保护。
4. **push + dispatch**：先把已验证的内核 commit 推到远端，再更新主仓精确 pin 并读回核对；主仓和内核使用隔离修复分支，避免与其他会话合并未验实现。dispatch 前固定验收清单并检查新增 bridge helper、测试文件均进入提交，不能只收报告列出的部分文件。调用 `POST /repos/{owner}/{repo}/actions/workflows/build.yml/dispatches`，body 显式带 ref / release_tag / version_code / signed。
5. **盯包与分层验收**：读取同一 head_sha 的 libcore/build/test job，成功后拉 `candidate-apks`（不是 `android-test-results`）；解包算 sha256，`aapt2 dump badging` 验 versionCode/versionName，`apksigner verify --print-certs` 验签名和预期证书。dispatch 显式设置 signed=true；unsigned APK 只能标为构建产物，不作为可安装成品交付。
6. **资源初始化也是出包门槛**：完整 JSON 解码通过后，必须让默认路由的 `route.rules/rule_set` 真正进入 `box.New` 初始化。fixture 主动建立独立的 geo domain/IP 规则及普通本地 source/SRS 规则，并断言它们确实生成、被引用且进入加载器；测试里没有默认规则，不能证明用户默认配置可启动。用最小可控的本地规则资源覆盖 geo 别名、普通 source/binary 文件、缺资源错误和加载器 hook；DNS 子图启动会跳过这些路径，不得据此报告整配置可启动。文件资源或 Android 能力无法在宿主直接提供时，显式注入测试资源或 mock provider 验证加载路径，并将真实设备资源部署列为未验收，不能静默删规则、换远程规则或关路由绕过错误。
7. **运行时验收后才称适配完成**：从实际 APK 提取 libgojni.so，用 `go version -m` 核对源码 revision、依赖替换和构建 tags；再验证 Android VPN 启动、TUN 参数、protect、防回环、DNS 和网络切换。先跑普通协议对照，再逐个验证魔改协议握手与 HTTP/DNS 出网。源码存在、Go/JVM 测试、AAR 和 APK 编译全绿都不能代替联网验收；缺节点或设备就明确列未验收，不把包交给用户代做第一次功能测试。全部魔改失效先查公共平台/DNS/dialer 路径，别逐协议盲改。
8. **失败**：读取失败 job 完整日志，区分依赖解析、Go 编译、Android 链接、gomobile 导出、Kotlin 编译及运行时失败；修对应层并递增 version_code 重发。测试命令保留真实退出码，不用 `go build | head; echo OK` 掩盖失败。若 Gradle Test Executor 以 134 退出而没有 XML 断言，按测试进程异常中止取证，不直接归因 OOM 或内核 native；先收详细日志、hs_err 和 worker 输出，再隔离测试类验证候选原因，不能删掉验收门槛来出包。诊断步骤见内核升级参考第 11 节。

## 坑
- **新增资源释放代码先核对最终 pinned API**：真实数据库 Reader 的生命周期从实际类型和底层所有权确认，不能因为另一快照有 Close 就直接调用。geosite Reader 若仅暴露 Upstream，按底层 io.Closer 关闭；MaxMind Reader 用其自身 Close。对最终 pin 做完整 libcore tagged 编译后再跑 Android CI，mock geo provider 通过不会编译执行 libcore 的真实 DB wrapper。
- **GitHub 监控使用认证与容错**：查询固定 run/head_sha，限流或短暂网络失败按退避重试，不把 watcher 非零退出报成 CI 失败，不重复 dispatch 同一未修复源码。下载产物、验收与监控状态分开记录。
- **geo 别名与资源格式分层验收**：`no_backup/geosite:cn` 表明加载器正在打开字面别名，不证明外部 `geosite.db` 丢失；先验 alias→hook 分派，再以真实 DB 验资源。SRS、geosite DB、GeoIP MaxMind DB、XZ 是不同格式，不靠扩展名判定；自定义 URL 的前缀/内容要在发布前验证，拒绝把 SRS/HTML 当 DB 并保留旧有效文件，不擅改用户 URL 或以删规则代替修复。提取/更新错误和首次启动就绪状态属于运行契约，详见内核升级参考“规则集与资源加载契约”。
- **DNS schema 迁移保留业务语义**：新 schema 不要求把已注册的 `neko-tcp/neko-tls` 改成标准 transport；保留自定义连接池、取消和超时语义。保留 direct DNS 的直连语义，但 typed DNS 默认直连时不要显式 detour 到无配置的 direct outbound，目标内核会在 Start 拒绝；区分查询策略与 DNS 服务器域名 bootstrap 策略，不能把旧 server strategy 机械改名成 domain_strategy。正式连接与测速都要有闭合 resolver 图；迁移检查矩阵见内核升级参考第 6 节。
- **全节点不可用先看本次启动的首个实际 decode 错误**：`dns.servers[0]` 或 `inbounds[0]` 的 removed 错误发生在握手前，先修正式连接与测速共用的生成器，不盲改协议。DNS 修完不能假定其他 schema 已兼容；旧入站 sniff/domain_strategy 应按官方迁移为路由动作，并覆盖触发这些字段的真实用户开关。旧 TUN 字段可能仍能兼容解码，区分“明确拒绝”“兼容但需迁移”“仍支持的自定义扩展”，不要见旧字段就盲删。以生成输出红绿用例验证，不靠重开兼容开关或手写 fixture 冒充修好。日志头版本只标识导出 App；混入的历史核心日志不能证明当前启动成功，先关联本次启动时间与失败行。
- **按本次启动阶段定位，别把下一层错误叫旧故障复发**：`decode config`、`create service/initialize router`、`Start`、握手和出网分别记录；用户新日志已经进入规则集加载时，说明前面的 schema 拒绝已越过，不等于代理已可用。报告只引用本次启动时间、版本和首个真实失败，不重复输出日志中的本地代理密码或用户设备资料。
- **Android 平台接口类型必须对上消费端**：`box.New` 读取 `adapter.PlatformInterface`；只注册 `libbox.PlatformInterface` 不会自动适配。Neko 直接 `box.Context → box.New` 不调用私有 `libbox.baseContext`，必须在自有 registry 显式注册平台 local DNS。不要把上游函数存在误认为该路径执行。
- **DNS Java 回调返回不代表查询完成**：使用一次性终态和完成通知等待 Success/RawSuccess/rcode/errno/error/cancel。Cancel 保存 ctx.Err 或 context.Canceled；即使 done/ctx.Done 同时就绪，也不得返回空成功。晚回调不覆盖终态，Result 深拷贝 DNS Msg；独立测试覆盖延迟响应、双就绪、回调重入与 race。
- **gomobile 类型身份是导出契约**：只绑定 libcore 时，入口参数引用未绑定外包的 libbox.LocalDNSTransport，可能导致 InitCore/NewSingBoxInstance 被跳过。用 libcore 同包 LocalDNSTransport/ExchangeContext 薄包装，在 Go 内转换；检查实际 AAR classes 和生成 Java 方法名，不能只凭 Go 编译通过或 Kotlin 命名猜测。
- **同名协议先确认实现身份再派测试**：任务书和验收矩阵固定 UI 输出 type、实际 Go 包路径、构造器和 wire 特征；标准 HTTP XHTTP transport 的 POST/回包通过，不能算黑石裸 TCP `libcore/protocol/xhttp` 的加密首包通过。主控先读测试 import、被复制的生产文件和拨号入口，再接受协议 PASS。
- **TUN FD 和默认网络要验证真实语义**：保留 TUN 参数，指定原始 FD 与唯一 dup 的所有权以及失败关闭路径；protect 错误逐层追到 Kotlin `VpnService.protect(fd)` 的 Boolean，服务不存在或 false 必须明确失败，仅 Go 包装层返回 error 不代表底层拒绝已传播。默认网络优先由 Android underlyingNetwork/LinkProperties 获取，不能把首个 up 网卡当默认出口；空 monitor 成功返回不是适配。
- **Go 1.26 Android linkname 兼容**：保留上游 pidfd workaround 时 Android gomobile 需要 `-ldflags='-s -w -checklinkname=0'`；不能以最小 ELF 通过代替 AAR/真机验证。sing-tun 所需 gvisor fork 必须在 libcore 主模块锁定并提交 go.sum，依赖包的 replace 不会传递。
- **字符串契约测试抓不住语义回归**——真实构建测试（Robolectric）才会炸。只跑字符串自检就 push = 把语义 bug 留给 CI 烧一轮
- **测试 fixture 同名组不是同组**：`node()` 类 helper 每次调用新建一个分组，「同组两节点」夹具必须用真实 groupId 加节点，否则编译出的 selector 只有一个节点、跨节点断言必挂
- **dispatch 前先查上次成功 run 的实际 versionCode**（run 日志或 aapt），猜错就白烧一次构建还要取消重发
- **改前钉死根因**：风哥抱怨的是现象（如「连接慢 10 秒」「全部节点不可用」）。只重塑开关/选项而不消除产生现象的逻辑 = 没改，会被整单打回。diff 写完自问：这个改动是否直接消除用户抱怨的现象？
- **同时只盯一个 run**：重发前先 cancel 旧 run（`POST /actions/runs/{id}/cancel`）并杀掉旧 watcher，避免两个 watcher 抢包或拿到过时 APK
- **App fixture 验收必须成为出包硬门槛**：把 Kotlin 导出测试放入实际 Gradle test source set，选择当前 CI 已使用的 flavor/buildType（如 PreviewDebug），将 fixture 目录通过 Gradle Test 的 systemProperty 显式传入测试 JVM；生成后逐个检查预期文件非空，再运行目标内核 decoder/New/Start 验收，缺文件直接失败，不能以 Go 的 Skip 收口。跨 job 验收须重建 Go toolchain、私有认证和完整兄弟依赖布局，不能假设下载 AAR 就带齐 Go 源码。具体接线见内核升级参考第 6 节。
- **改 CI workflow YAML 后自查嵌套结构**：`env:` 只能是 step 属性，放进 `run: |` 块里会变成 shell 命令 `env:: command not found`（127）；push 前用 YAML 解析或目视确认 step 键都在正确层级
- **多会话并行同一分支时，dispatch 前先 fetch 看 head_sha**：其他会话可能在同分支追加 commit，基于旧 head 的 watcher/run 判定会错位；发现外来 commit 先看内容再决定重放还是合并

## 分工与交付（风哥口径）
- 我：拆解、对账、验证、交付；核心代码改造派 deputy1、审查+CI 派 deputy2，都 `--reasoning high`
- 副手模型先核对每台配置与网关；新会话显式传 `--provider <网关provider> --model <用户指定模型> --reasoning high`，再读 state.db 核对实际 model、reasoning 和 billing_base_url。模型名前缀可能被解析成同名 provider，绕过指定网关；只核对 CLI 参数或默认配置不算生效。默认配置变化不会切换已运行任务，旧任务需定向停止再开新会话。
- 实现岗与审查岗使用独立源码目录；派发前实际放好主仓/内核/协议依赖并核对基线，任务书写绝对路径和允许修改范围。主控统一提交、pin、push、dispatch，审查岗只报不改；副手自报须用实际 diff、命令结果和远端 SHA 复核。不要让多个任务同时推同一分支，也不要在等待补丁时重发同一未修复 SHA。
- 收到副手整文件先与当前待交付基线逐块 diff，尤其检查分组 selector 成员范围、已迁移 DNS、默认 resolver 和协议模块映射是否被回退。源码目录名或“已完成”报告不证明基线正确；旧基线补丁只提取本次允许范围的 hunks，不整文件覆盖或直接 merge。回收后重跑此前已绿的行为契约，防止为修入站重新引入全节点加载或旧 DNS。
- 审查前先把实现者当前补丁同步到审查者的隔离目录，记录文件哈希或精确 commit；旧基线上的红灯不能判定新补丁失败，新补丁的单测绿灯也不能覆盖审查者未取得实现的边界测试。每份红绿结果必须指明实际测试的源码身份。主控独自补过的 Kotlin/Go 文件也必须同步给审查岗，否则其“修复缺失”只证明快照过期；报告冲突先比较目标文件哈希，不重复派发已经完成的修复。
- 同一实现目录同时只允许一个写任务；重派前定向停掉旧实现任务并确认退出，不能因换模型或追加任务书就在同一快照启动第二个写入者。收回时按完整 diff/文件清单取补丁与测试，不只取报告列出的几个文件，防止漏掉构造器导出或辅助实现。
- 主控复验使用最终 CI 的 toolchain、构建 tags、模块模式和链接参数，不能把另一 Go 版本的通过直接外推；分别记录执行成功、零匹配测试和未覆盖路径。低内存针对性测试用 `GOMAXPROCS=2 GOMEMLIMIT=700MiB go test -p 1 ...` 作为可调整起点，`-p` 与数值分开写，避免不被识别的附着参数落入测试二进制。测试临时目录显式放项目磁盘 scratch，并在重编译前检查该挂载点容量，避免把临时内存盘耗尽误判成源码失败。
- 副手结果先按会话 ID、任务范围、实际文件 diff 与测试证据归档，再报告进度；分析岗的 `No files modified` 不能外推成另一实现任务未写代码。报告未出现在预期路径时，先查任务约定的仓库内路径与最终消息，不能把“没找到报告”说成“实现没做”。实现任务只交迁移矩阵不交补丁时，明确判为未完成，并把下一阶段限定为实际编辑和验收文件。
- 每轮先固定“本轮要消除的失败断言、实现者、审查者、提交门槛”，已有绿灯按源码哈希复用；审查发现的新阻塞必须附可运行复现，再交实现者修。不要反复启动宽泛的“再全面审查”任务或让两个写任务在同一目录并跑，否则测试对象持续变化、适配永远无法收口。公共运行链应优先完成真实 NewSingBoxInstance 创建/Start/Close 集成，再追加协议测试；不要因构建全绿跳过它，也不要把无限增加审查范围当成进展。
- 副手重启或公网地址变化后，先实连新地址核对主机身份与源码/产物是否保留，再更新 SSH 别名；读取报告、测试日志和旧任务状态，只恢复未完成的阶段。会话数据库 ended_at 为空不证明进程仍运行，重启后的历史 tool-running 状态也不是活任务；新任务从已落盘证据续做，不重跑整套迁移。
- 用户要求持续适配到出包时，副手报告只是阶段输入：收回完整改动清单与文件，主控审查并复跑关键验证，发现遗漏就立即派回明确的下一段，不把“等下一步指令”当收尾。只有工具明确要求的异步交接才结束当前轮，结果到达后继续推进。进度回复先报当前验收层、真实结果、阻塞和正在执行的动作；没有 Android 运行证据时不要再称“最后一步”或“最终包”，因为后续层仍可能暴露新的接口或运行语义错误。
- 交付：`MEDIA:` 直发 APK 文件 + sha256 + versionCode + 分支/commit；不贴代码

## 深度参考
- sing-box 内核升级状态与移植地图：`references/singbox-kernel-upgrade.md`
- Clash YAML→sing-box 转换坑（VMess 全挂类问题）：`references/clash-yaml-vmess-parsing.md`
