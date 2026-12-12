# sing-box Android 内核升级与运行时验收

## 1. 建立源码和产物证据链

1. 固定主仓 SHA、内核 pin、协议模块 pin、toolchain 和构建 tags，保留最近可联网基线。用 `git merge-base --is-ancestor <upstream-tag> <fork-sha>` 验证基线，不仅看分支名。
2. 从实际交付 APK 解出 `lib/<ABI>/libgojni.so`，执行 `go version -m <so>`，保存 revision、vcs.modified、依赖 replace 和 tags。本地 replace 的 semver 占位符不是实际内核版本，结合 pinned checkout 核对。
3. 同步版本常量与 UI 展示；旧版本字符串只证明标识未更新，不能单凭它判定源码没升级，新版本字符串也不能证明可用。
4. 逐协议分开记录源码保留、注册、配置转换、构造、mock 握手、实际节点出网，不把前三项写成全部适配。

## 2. 移植与依赖闭合

- 对每个冲突比较 fork 行为与上游替代实现；不要整批恢复被上游删除的辅助文件。Android 同时满足 linux tag，新旧 searcher 容易重复声明；先用 `GOOS=android GOARCH=arm64 go list -json ./common/process` 查 GoFiles，再交叉 `go build`，不在宿主直接执行 Android 测试二进制。
- 在最终主模块、完整相对依赖布局运行 tidy 与 readonly tagged 构建。缺兄弟目录时先补布局，不反复 tidy；无 tags 构建不代表 Android 构建。
- 核对 sing-tun/gvisor 实际模块图；需要 `Route.WritePacketDirect` 的实现不能解析到旧 gvisor。在主模块固定 fork replace，提交模块和 `/go.mod` 两条 checksum；依赖模块的 replace 不传递。tidy 后审 diff，再运行 `go list -mod=readonly -m github.com/sagernet/gvisor` 和 `go test -mod=readonly -run '^$' -tags with_gvisor github.com/sagernet/sing-tun`。
- 私有 clone 和 fetch 都用 CI secret，不把 token 写入源码/任务书/日志。协议 staging 补丁保持幂等，本地入口和 CI 使用同一逻辑，避免 staging 覆盖修复。
- 对照接口迁移 Lifecycle scope、DNS Reset/ExchangeAsync、selector.Selected(network)、ConnectionOwner.AndroidPackageNames、TLS logger 和 STDConfig。不能补空方法换取编译；Snell fork 功能换为上游时明确行为差异并测试。

## 3. Android 平台桥接：沿实际构造路径验证

沿 `NewSingBoxInstance → context registry → box.New → NetworkManager/TUN/dialer` 追踪。

- `libbox.PlatformInterface`、旧 `libbox/platform.Interface`、`adapter.PlatformInterface` 是不同 service key；从最终 context 取出核心实际消费类型并测试。直接 `box.Context/box.New` 不会自动执行私有 `libbox.baseContext`，显式核对 local DNS、平台和文件管理注册。
- OpenTun 完整传递地址、MTU、路由、DNS、平台选项；禁止空 JSON 占位。追到 `NativeInterface → VpnService.startVpn → Builder` 验证接收方消费；只序列化而 Kotlin 忽略载荷不算完成。若保留 DataStore 建链，证明它与生成配置一致，不盲目重写稳定逻辑。
- 列清 ParcelFileDescriptor、libcore 返回 FD、libbox dup、tun.New/Close 所有权；只保留唯一明确复制点，失败关闭，测试重复启停 FD 数。仅测 dup 可读写不能证明实际 OpenInterface 无泄漏。
- protect 错误逐层传播：前台保护 socket 错误、后台服务缺失和 `VpnService.protect(fd)==false` 都明确失败。`service?.protect(fd)` 会吞 null/false，Go 正确转发异常也补不了这个缺口；测试缺失/false/成功。IPv6 用 JoinHostPort/ParseAddrPort，错误返回而非 MustParse panic。
- 网络监控验证初始回调、切换、注销生命周期，不接受空成功 stub。优先 Android underlyingNetwork/LinkProperties，首个 up 网卡不是默认网络；activeNetwork 也可能是 VPN 自身。测试无网络、VPN fallback、空 LinkProperties 和切换，轮询降级明确精度及缺失能力。
- 平台 DNS 等待 Android 异步 callback，而不是 Java 方法返回；Success/RawSuccess/rcode/errno/error/cancel 都终结一次并唤醒等待者。测试延迟回调、超时、NXDOMAIN、errno、重复和晚回调。
- Cancel 在同一锁内先保存 ctx.Err，显式取消时回退 context.Canceled，再标终态和 close(done)。否则 done/ctx.Done 双就绪随机返回空成功。直接断言 Cancel 后 Result/Addresses，再确定性预关闭两信号，覆盖 raw/lookup × canceled/deadline；重复测试逐次断言空成功为零。race detector 无报警不等于业务终态正确。
- 返回 DNS 结果用 `Msg.Copy()`，地址切片复制；结构体浅拷贝仍暴露底层切片。测试修改首次返回值不污染后续读取，并测取消回调重入、完成后取消和晚回调。
- ECH 引导查询覆盖实际 HTTPS/SVCB RR；只实现 A/AAAA 不能替代 ECH transport，保留底层网络选择与防回环。

## 4. gomobile 与 Kotlin 绑定

1. 下载指定 SHA 的 AAR，解开 classes.jar，用 javap/类解析检查导出类与入口，核对 Kotlin 消费同一产物。
2. 仅绑定 libcore 时，入口参数引用未绑定外包类型可能导致整个 InitCore/NewSingBoxInstance 被跳过。把 LocalDNSTransport、ExchangeContext、Func 契约放绑定包内，内部薄适配到 libbox；type alias 也须核对生成身份。
3. wrapper 保留异步完成/取消、错误和实例语义，同步更新 Kotlin 已移除方法；加 AAR API surface gate，再跑 Kotlin 编译。
4. DNS/UID 等缩写映射从实际 gobind/Java 类核对，不猜 lowerCamelCase；扩展回调后搜索所有实现类和测试替身。
5. 同时保留单终态直接测试与实际 transport 异步测试，不能因其中一种通过就省略另一层。

## 5. Go 链接与工具链

- 区分包编译、c-shared 链接与运行。`go build` 不等于 gomobile 链接通过。
- 保留 Android pidfd linkname workaround 时，已验证的兼容参数是 gomobile `-ldflags='-s -w -checklinkname=0'`；先用目标 toolchain 最小 Android ELF 红绿复现，再验 AAR。不要全局关闭检查或无评估删除 workaround。
- 宿主实验包私有 linkname 与 Android 问题分别记录；排除测试要列明，不报全量绿。runtimepatch 文本验证/对齐不替代 runtime routing 语义与 generation 测试。

## 6. 公共运行链与 DNS schema

先导出真实 `buildConfig(profile)`、`TestInstance → buildConfig(profile,true)` 最终 JSON，包含订阅/selector/custom merge，用目标版本实际 decoder 和生产 registry 执行 New/Start/Close。手写 type=local 配置绕过 Kotlin 生成器，不能证明 App 输出兼容。

### DNS 迁移矩阵

- 同查 ConfigBuilder、SelectorDnsPolicy、SubscriptionDnsBuilder 与 DNSServerOptions。旧 address/address_resolver、顶层 fakeip、rcode server、DNS outbound:any 和特殊 block/dns outbound 都建独立红例；目标 decoder 和初始化是权威，不只字符串扫描。
- typed server 保留已注册 `neko-tcp/neko-tls/neko-policy/neko-selector`，它们不是 legacy address；换标准 transport 会改变连接池、取消和超时。
- 保留 direct DNS 直连语义，不机械保留旧 detour：typed transport 默认自行直连，显式 detour 到空配置 direct outbound 会在 Start 报 `detour to an empty direct outbound makes no sense`。只有依赖该 outbound 的非默认拨号选项时才保留并做实际初始化测试；remote DNS 的代理 detour 则按业务意图单独保留。域名上游的 domain_resolver 指向先存在且不循环的 bootstrap，正常与测速都有 route.default_domain_resolver 和逐出站 resolver。
- 查询策略与服务器主机名 bootstrap 策略不同；不能把 server strategy 机械改名 domain_strategy。逐条保留 direct/remote/fakeip 地址族意图，用目标支持的 DNS client/rule 策略验证。
- `rcode://success` 使用者改 `action=predefined, rcode=NOERROR`，不是 response_rcode 匹配；移除旧 server 引用，predefined 不机械保留 route 动作的 disable_cache。
- 顶层 dns.fakeip 与 address=fakeip 分别迁移成 type=fakeip server、范围和选择规则；别因提供 IPv6 范围就静默改变 IPv4-only 语义。
- TLS/URL/scheme/端口/path、hosts、订阅优先级、fallback、custom 合并全部做 fixture。decoder 接受但 New/Start 拒绝的案例不得标绿。

### App fixture CI 接线

1. 复用真实 Robolectric/Room/节点分组 helper，直接调用生成器。Kotlin 测试放 app/src/test/java 或显式 sourceSets；根 tests 模板不会自动跑。
2. 复用成功 CI 的 Gradle variant，不猜 OssDebug/PreviewDebug 可互换。`-Dneko.dns.fixtureDir` 通过 `testOptions.unitTests.all` 的 systemProperty 显式转发到 worker JVM。
3. 逐个 `test -s "$fixtures/<name>.json"` 检查预期导出；空目录、零匹配、Go Skip 都阻断 assemble。覆盖正常、测速、FakeIP、local、订阅单节点/selector、自定义 transport、predefined。
4. 消费 fixture 的同一 job 重建精确 Go toolchain、私有认证和 pinned 兄弟依赖布局；AAR 不携带另一个 job 的 Go 源码。协议 staging 补丁幂等。
5. 第一关必须用完整生产注册表对导出的最终 JSON 原文执行 `option.Options.UnmarshalJSONContext(ctx, content)`，不得先投影或删除 inbounds、route.rules、rule_set、experimental/custom 字段。第二关再做 New/Start/Close；Android TUN、文件资源等启动依赖单独分层处理。为测试 DNS 而投影 DNS/outbounds/resolver 时，必须先过原文 decode，且把投影结果标为 DNS 子图启动证据，不能覆盖 Android 或整配置启动门槛。fixture registry 缺 local/hosts/fakeip/自定义 transport 时先修夹具，与生产配置本身无效分别报告。
6. 保留旧输出红例、手写现代 schema 对照、App 真实绿例三层，不把未执行模板/语法检查当 Robolectric 成功。

### 入站与 TUN schema 盘点

1. 从目标版本的 `option/inbound.go`、`option/tun.go` 及对应构造器收集拒绝条件，映射到 App 实际赋值位置；正式连接与测速共享的 mixed 入站也必须覆盖。
2. 对 mixed 的旧 `sniff`、`sniff_override_destination`、`domain_strategy` 建目标 decoder 红例；它们嵌入的旧 InboundOptions 可在解码时被整组拒绝。按官方 rule-action 迁移说明设计 sniff/resolve/route-options 的顺序与条件，先把 trafficSniffing 模式、目标覆盖开关和 resolveDestination 的旧语义写成行为断言，再改生成器，不能只删除字段让配置解析成功。逐字段查目标 `option/rule_action.go` 及路由消费端，不臆造 `override_destination` 一类未经 schema 证实的字段；旧 sniff 覆盖行为若无法一对一映射，明确记录待验证语义而非把两个 UI 模式静默合并。路由动作须在 route 对象建立后插入，并用最终 rules 顺序验证它没有落在提前返回的用户 route/reject 之后；覆盖测速和正式入口，不只断言 action 字符串存在。
3. 对 native TUN 的 `inet4_address/inet6_address` 向 `address` 迁移保留地址族与路由语义；检查 endpoint_independent_nat、GSO 及旧 route address 字段的目标实现。不要把 mixed 的解码拒绝规则外推到 TUN：某些旧 TUN 字段仍能兼容解码，红例必须断言实际观察，不要求所有旧字段都报同一个错误。
4. 完整 fixture 至少覆盖 HEV mixed 与 native TUN、sniff 关闭/开启/覆盖目标、resolveDestination 开关、IPv4/IPv6/双栈、正式连接与测速。含 Android TUN 的完整 decode 可以在宿主跑，但不把其宿主 Start 或静态字段扫描称为真机建链成功。
5. 完整解码后继续核查 New/Start 对旧出站 destination override、DNS rule、resolver 图、文件资源和实验字段的语义拒绝；decoder 绿灯不是整套运行链绿灯。修复候选未跑过的迁移方案只能列待验证，不写成已验证配方。

### 规则集与资源加载契约

1. 沿 `generateRuleSet → 最终 route.rule_set → box.New → 本地规则集加载器` 追踪，区分逻辑 tag、资源别名、真实文件路径与远程 URL；`geosite:cn` / `geoip:cn` 在 fork 中可能是别名，不是相对文件名。看到 `open <working-dir>/geosite:cn` 先查别名解释层是否执行，不能直接认定 geo 数据库没下载。
2. 对比旧 fork 和新版 local rule-set 实现，核对 `nekoutils.GetGeoSiteHeadlessRules/GetGeoIPHeadlessRules` 的安装点与调用点。函数存在或 init 已赋值不证明加载器会调用。已验证的恢复方式是在新版 `NewLocalRuleSet` 普通文件解析前识别 `geosite:`/`geoip:`，取分类名调用相应 hook，以返回的 headless rules 走新版 `reloadRules`，随后返回规则集；不走 BasePath/Open，不给别名安装普通文件 watcher。hook 缺失、未知 code 或 DB 错误必须带别名传播。别名以外的 source/binary 路径保留上游逻辑；分别测试 hook 调用次数、匹配、reload/Close、缺 hook/DB 以及普通 SRS 不调用 hook。该实现已通过 mock-provider 和真实 Box New→Start→Close，仍须另验 App 使用的实际数据库。
3. 分别测试实际 alias 分派、mock headless-rule provider、普通 JSON/source 和 binary/SRS 本地文件、provider 缺失、未知规则名、文件缺失及 Close/reload。测试应调用真实 `box.New` 并消费路由规则集，不用字符串存在检查替代。普通文件路径不得被别名处理误拦，加载失败不得静默回退为全匹配、空规则或放行。
4. 将真实 App 的默认 CN domain/IP 规则加入导出 fixture。原文 decode 后保留 `route.rules/rule_set` 进入初始化；仅保留 default_domain_resolver 的 DNS projection 必须明确是子图测试，不能覆盖规则资源验收。无平台依赖的初始化用本地最小资源或显式 mock hook；Android TUN Start 单独留设备门槛，不删除路由来造整配置绿灯。
5. 独立检查资源准备顺序：包内资产、外部自定义数据库、下载后的 source/SRS 和版本文件是否与加载器格式/路径一致；初始化若异步提取资源，验证首次启动是否等待完成，错误是否传播、reader 是否关闭。用户自定义资源类型和 geosite/geoip 用途应做诊断，不擅自重写设置或更换规则源来掩盖移植错误。
6. 沿 `rulesProvider → AssetsActivity 下载分支 → externalAssetsPath → geo hook` 读真实实现，不按 provider 数值猜 Karing/官方/自定义含义。对照 DataStore 代码默认值、Preferences XML 默认值及实际持久化值，分别验证 GeoIP URL 指向 GeoIP DB、geosite URL 指向 geosite DB；已有设置不会因修默认值自动修好。日志中的 URL 只能证明配置字符串，不能证明手机文件已被覆盖。
7. 对每种资源使用对应生产解析器做格式正负控：真实 SRS 可作 binary rule-set，但相同字节改名 `.db` 不能作为 geosite/MaxMind DB；GeoIP 与 geosite DB 也不可互换。校验下载 HTTP status、内容格式和文件发布结果，不把 HTML/错误响应或 `rssite:` 规则链接当数据库。失败不得更新版本/显示成功或破坏现有有效库。
8. 给提取函数构造确定性失败测试：损坏 XZ、缺 asset、写入/重命名失败都应显式失败；断言 DB 不存在或解压失败时没有发布成功版本。用通道阻塞提取，再调用生产 hook，分别记录提取前失败/完成后成功，证明是否存在 readiness 窗口，不能以 race detector 无报警否定逻辑竞态。同步屏障、校验后原子发布和错误传播的候选修复必须另经红绿验证，不能把已发现问题直接写成已完成方案。
9. geosite 与 GeoIP hook 成功打开 reader 后，在每个成功/错误返回路径释放资源，错误路径不调用 nil reader；重复规则加载/reload 测试应核对 FD 不持续增长。先读最终 pinned `common/geosite/reader.go` 的实际 API：若 Reader 没有 Close 而仅有 `Upstream() any`，对返回对象断言 `io.Closer` 后关闭并清空引用；MaxMind reader 则调用自身 Close。不要为消除泄漏新增一个不存在的方法调用。先在最终完整依赖布局编译 libcore（含生产 tags），再运行 Android gomobile；只跑内核 alias mock 测试无法发现 libcore/geosite.go 的编译错误。mock headless provider 只验证分派，真实 DB 正控验证解析与 cn 分类，两个证据分开报告。
10. 从最终 APK 检查包内 DB/XZ 与版本条目，必要时解包解压并用生产解析器验分类；本地源码未生成 assets 不证明 APK 缺资源。对同一完整 App fixture 分别运行 mock hook 正控、真实 DB 正控、缺失/损坏/错格式负控；保持 route.rules/rule_set 原文，不通过去规则、自动换远程 cn 或返回空规则收口。

### 平台集成与收口

- 真实调用 NewSingBoxInstance，测试 type=local、普通 direct/socks 对照、Start、异步 DNS 地址、取消 callback、Close及重复 Close；仅注册 direct/socks 不算拨号成功。
- mock 必须触发目标错误：Java 先返回再 callback，protect 返回错误，默认网络改变。验证最终注册类型，FD所有权和失败关闭。
- 用明确失败断言/源码哈希/绿灯/未测项收口，新阻塞附可执行复现；避免无限全面审查。将独立回归并入最终源码CI，不只留副手临时目录。

## 7. Artifact 核验

- 从指定成功 run 读 artifact 名称/ID/过期与 head_sha，不复用旧 run ID；下载 candidate-apks，非测试报告。监控用认证 GitHub API、固定 run ID 和适度轮询；捕获 HTTP 403/429/5xx 与超时，依据 Retry-After/限流信息退避重试。watcher 异常只表示观测中断，重新查询 run/jobs 后才能判构建状态，不因此重复 dispatch。认证值只从凭据来源在进程内读取，不写入 watcher 源码、日志或任务提示词。
- GitHub API 重定向签名 URL 认证失败时，加唯一查询参数重新获取 Location，再不带 GitHub Authorization 请求目标，别重试过期 URL或输出 token/签名链接。
- ZIP CRC、AndroidManifest、ABI、SHA-256、go version -m 分开验证；用 aapt badging 查版本、apksigner 查证书。CI SIGNED=true/验签成功是CI证据，不替代本地独立验签。

## 8. 同名协议与 mock 身份

1. 固定 UI type、Go 包/constructor、wire和认证特征，沿最终 registry/dialer 追踪。读测试 import/复制来源，覆盖错包要重新归类。
2. `transport/v2rayxhttp` 是标准 HTTP XHTTP；`libcore/protocol/xhttp` 是黑石裸 TCP xstream。HTTP POST PASS 不计黑石 PASS。
3. 私有协议用固定非敏感材料和独立 mock 解码器/已知 wire 向量，避免客户端与服务端复制同错而自洽。分开构造、首包、TCP、UDP/UoT、TLS及实际节点；skip/live gate 未开启就未测。
4. 黑石 fixture 核对生产 cipher.go 字节/哈希，验证 50-byte key2 的0x31前缀剥离为49-byte token、68-byte sess、key1 MAGIC、AES-128-CTR首包、目标地址、双向解密、UoT v2和非HTTP反向断言。cipher测试不等于生产outbound/dialer/Android出网通过。

## 9. 交付矩阵

- 同SHA构建、版本/ABI/内核来源、签名、平台VPN/DNS/protect/TUN/切网、普通协议对照与各魔改实网分别列证据。
- 缺设备/节点明确阻塞；签名包不是适配完成，不把用户当第一次功能测试。
- 静态检查若断言缺陷仍存在，PASS只是复现成功，不是修复通过。零测试/helper/独立副本去skip不能外推生产全链路。
- 独立模块 -mod=mod 修正后通过不代表原树 -mod=readonly/CI可构建；记录来源、补丁、模式，最终完整布局复验。

## 10. 低内存副手取证与恢复

1. 新IP先实连核对hostname/uptime/目录，再更新别名；取报告和日志后只恢复未完阶段。SQLite ended_at=NULL/tool-running不是进程存活证据。
2. 检查 free/swapon、`df -h / <scratch> /tmp`、`findmnt /tmp`和按RSS排序的ps。小tmpfs既耗内存又可单独写满，TMPDIR设项目磁盘scratch。
3. 读 journalctl --list-boots及前次kernel日志，检索OOM/Killed process/memory pressure/panic/lockup，对照关机记录。无kill行只报内存压力嫌疑，历史OOM与最近失联分开定性。
4. 整包gobind/gomobile回CI；本地一组限并发/内存的针对测试，swap不允许多组构建并跑。可从 `GOMAXPROCS=2 GOMEMLIMIT=700MiB go test -p 1 ...` 调整。
5. 用户要求swap，先核对余量/已有swap/目标不存在，再 fallocate -l 4G、chmod600、mkswap、swapon；已有文件不重复格式化。幂等写fstab，读回swapon --show --bytes/free/stat/fstab验证，不为测试主动重启，不称已验证重启挂载。
6. 不删源码、证据、其他容器腾空间；只清已确认可再生且无活任务使用的缓存。旧IP迟到超时不能说明新机再次崩溃。

## 11. Gradle Test Executor 异常中止取证

1. 固定失败run/head_sha，区分 Kotlin 编译失败、测试断言失败和 worker异常中止。退出134通常对应SIGABRT，但单凭数值不能认OOM、AAR ABI或内核native错误。
2. 下载 android-test-results，先解析XML failure；若只有binary/output.bin且没有断言，继续收Gradle `--stacktrace --info`、Test Executor命令/标准错误、`hs_err_pid*.log`、`replay_pid*.log`、JVM core/heap线索、cgroup memory.events及内核OOM日志。归档步骤设always，保留原失败不绕过门槛。
3. 分开记录 Gradle daemon 与测试worker JVM内存；org.gradle.jvmargs不证明worker具有相同heap。串行诊断用 `--no-parallel --max-workers=1` 与显式 maxParallelForks=1，不能仅凭配置推断资源故障已修复。
4. 沿实际调用链判断native可达性：纯buildConfig序列化不等于调用Libcore；Robolectric初始化、Room/SQLite模式、native graphics和同worker资源积累分别是候选，没崩溃栈只列假设。
5. 将配置生成测试、native图形测试和大数据stress类拆开运行定位。SQLite LEGACY等模式切换只能作为单变量A/B，先保留原红例和真实结果；未运行的去注解/调heap建议不写成可靠修复。
6. 每轮重跑重新定位第一个真实失败层，不沿用上一轮 abort 归因；worker 恢复后可能已经进入 fixture 的 Go Start 并暴露新语义错误。逐个记录 fixture 子用例结果，不将总体 failure 误报为 JVM 再次崩溃。找到原因后恢复完整必需测试集，先证明 App fixture 导出与实际目标内核 decode/New/Start 通过，才允许 assemble/上传候选。测试 worker 不再 abort 不自动证明 DNS 迁移语义正确。
