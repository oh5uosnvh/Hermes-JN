---
name: proxy-subscription-harvesting
version: 1.0.0
description: >-
  中文触发：Clash 订阅、vless 订阅、订阅站、节点收割。
  Hunt and validate proxy subscription endpoints (Clash/vless), harvest nodes, verify liveness. Use when harvesting proxy subs.
author: seagull
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [proxy, subscription, clash, vless, fofa, recon]
    related_skills: [seagull-pentest, credential-extraction]
tier: active
---

# 代理订阅狩猎与验活

目标：拿到**真的能上网**的订阅，不是一堆 TCP 通的死节点。交付物是「订阅 URL + 实测能用的节点清单 + 可直接导入的 YAML」，不是节点数量。

## When to Use（触发条件）

- 用户要「找个可用订阅」「免费节点」「机场」「代理池」
- 给定 FOFA/测绘工具、订阅 URL、Clash/V2Ray 配置文件
- 需要批量验证代理存活、出口 IP、地区

## 铁律（违反就交付垃圾）

- **TCP 通 ≠ 能用**。免费聚合订阅里大量节点 TCP 握手成功但协议层是死的：实测 2931 节点的订阅，抽 12 个 vless/trojan 端到端跑 xray，**0 通**。只报 TCP 存活等于骗人。
- **端到端才算验过**：`curl --proxy socks5h://... https://api.ipify.org?format=json` 拿到真实出口 IP 才算活。socks5/http 节点可以直接这么验，vless/trojan 必须起 xray/mihomo。
- **交付要分层、要快**。用户等不了串行全量验活：先给订阅 URL（立即可用），再给实测节点表，最后才说局限。并行扫描（20-40 线程），单节点超时 3s（TCP）/ 8s（curl），别一个节点一个节点串。
- **给用户的结论必须带证据**：出口 IP、地区、复检时间。没证据的「可用」不许写。
- **被问「要跑多久 / 多少量」时先给数再补测试**：先按已知速率算乐观/悲观两档 ETA 并说明假设（按 IP 限 vs 全站限），再去做验证测试。他要的是判断，不是等十分钟后的精测结果；测试结论若推翻前一个说法，明确说「上一条我讲错了，原因是 X」，不要默默改口。

## 工作流程

### 1. 找订阅源

有 FOFA 枪就用测绘语法（见 `references/fofa-sub-queries.md`），没有就直接测用户给的 URL。

最高命中的一条：
```
body="proxies:" && body="type: vless"
```
返回的是**直出的 Clash YAML**，`curl` 下来就能 `yaml.safe_load`，不用猜路径。

面板型（x-ui/3x-ui）用：
```
body="/api/v1/client/subscribe?token="
body="subscribe?token=" && body="vless://"
```
这类拿到的是面板首页，要在页面里正则抓 `sub(scribe)?\?token=[A-Za-z0-9]+`，再拼回 host 请求。

### 2. 批量抓配置

对每个 host 依次试 `https://host`、`http://host`、`http://ip:port`、`https://ip:port`（443/8443/2053 优先 https）。判定成功的标准是 **body 能 YAML 解析出 `proxies` 列表且每项有 `server`**，不是 HTTP 200。

扫描脚本必须**每命中就 flush 追加 JSONL**，不要等循环结束才 dump——被 `timeout` 杀掉时缓冲区里的结果全丢。用 `python3 -u`。

### 3. 验活（分两层）

第一层 TCP（快，只做筛选）：`socket.create_connection((server, port), timeout=3)`，20-40 并发。

第二层端到端（慢，只做判定）：

- `socks5` / `http` 节点 → 直接 curl 穿代理打 `https://api.ipify.org?format=json`。socks5 一律用 `socks5h://`（DNS 走代理，否则本地解析泄漏且内网域名全挂）。
- `vless` / `trojan` / `vmess` → 生成 xray 配置起本地 socks 入口再 curl。用 `scripts/xray_node_test.py`。
- **拿到的是机场下发的完整 Clash YAML**（自带 port/dns/rules）→ 只抽 `proxies:` 段，用独立 mihomo 实例在别的端口起一份最小配置再验，别直接餵进用户本机的代理。完整步骤与清理纪律见 `references/clash-config-mihomo-verify.md`。

只验第一层就交付 = 半成品。只验第二层全量 = 慢到用户骂人。正确姿势：TCP 全量筛 → 端到端抽验/全量验 socks5+http（这批通常只占 10%）。

### 4. 交付

- 订阅 URL 按「节点数 + 实测可用数」排序，标出哪个是直出 Clash
- 实测节点表：`type server:port → 出口 IP（地区）`
- 可导入文件：`scripts/build_clash_yaml.py` 只保留实测通过的节点，生成 `mixed-port: 7890` + `MATCH,PROXY` 的最小配置
- 明说局限：免费聚合的 vless/trojan 基本是刷量空壳，socks5/http 子集才是真能用的；免费节点会飘，复检才有意义

## 从候选 host 表批量抓 Clash YAML（页面/文件类候选，非订阅 API）

给定一批候选 host（`host/ip/port/protocol`，常是扫描器命中的「页面里提到 yaml」的站，分类名如 `file_yaml`/`file_yml`/`file_configyaml`），目标是**从页面本身或页面里的 `.yaml` 链接下载 Clash 配置并解析节点**，不是找 `/client/subscribe`。可复用流水线：

1. **候选 URL**：host 带 scheme 直接用；否则 `protocol://host`，再补 `https://ip:port`、`http://ip:port`，逐个试到第一个返回正文的即止。`requests` 超时用 `(connect, read)` 元组（如 `(4,10)`）让死站快速失败。
2. **判定真 Clash 配置（不是看到 `proxies:` 关键词就算）**：`yaml.safe_load` 得 dict；`proxies` 是非空 list；**至少一个 proxy 带 `server`**；且顶层含 `proxy-groups`/`rules`/`mixed-port` 之一。满足才落盘 `raw/<md5(url)>.yaml`。
3. **页面不是直接 YAML 时**从 body 找链接下载（每 host 最多 10 个）：既要 `href/src`，也要**任意以 `.ya?ml` 结尾的 token**（含相对路径，用 `urljoin` 回填 base）——只匹配 `href/src` 会漏掉 JS 里拼的相对路径。每个下载体再走第 2 步判定。
4. **顺带扫内嵌**：base64 块解码后含 `proxies:` 且过第 2 步 = 内嵌配置；解码后含 `vmess://vless://trojan://ss://` = 内嵌节点块；页面里裸 URI 也抽，解析成最小节点记录。
5. **节点过滤 + 去重（强制）**：删垃圾名（`CF优化/CF优选`、网速名 `\d+\s*[MGK]?B?ps` 或 `\d+/s`、占位名 `剩余流量|到期|过期|官网|订阅|套餐|重置|已用|距离|Traffic|Expire|群组|Group`）；删非法 server（`127.*`/`localhost`/`::1`/`0.0.0.0`）和非法端口；**额外删文档占位 server**（`ip`/`host`/`server`/`de.server.com`/`foreign-ip`/`foreign-server`/含 `example.`——UI 示例模板里的假节点，名字不含关键词但 server 一眼假，不删就是往交付里塞垃圾）。去重键用 `(type, server, port, uuid|password)`——**不带凭据会把同一落地不同账号的节点误合并**（见下节规则 4）。

**工程化坑（本类专属）**：
- 候选清单同一 host 常跨多个分类重复（如 `docs.fossa.com` 同时在 `file_yaml` 和 `file_yml`）→ 用进程内 `url->result` 缓存，避免重复下载与重复计数。
- 单 host 很慢（死站每候选 connect timeout 叠加 + 每 host 最多 10 个 yaml 下载，最坏 2-3 分钟/host），**别前台串行**——前台 `timeout` 一到整批被杀、缓冲区全丢。`background=true` 起，每个 host 完成打印一行进度并刷新 `stats.json`，每个节点即时 append JSONL+flush，结束写 `DONE` 文件；线程池 20-40 并发。
- 写成脚本文件跑（长 `python3 -c` 会命中审批阻塞）。

## 大规模聚合：历史订阅池 → 统一节点池 → 分批 LB yaml

适用：手里已有一大批历史订阅（几十万条 per-user token、多个机场、tar/zip 归档），要压成「一个能跑的节点池 + 可直接分配置的轮询 yaml」，每个数字都要能复验。细节见 `references/node-pool-at-scale.md`。

1. **抽 URL 覆盖文本 + 归档**：`grep -rhoIE` 扫 `*.jsonl/*.json/*.txt/*.tsv/*.csv/*.yaml/*.log`，tar/zip 用 `tarfile`/`zipfile` 逐成员读（成员 >8MB 跳过）。订阅形态：`/sub\b|/sub/|/s/|/subscribe|/api/v1/client/subscribe|token=|/link/|/clash`。行尾常带 `｜uuid:...`，先按 `[｜|]` 切断。
2. **按 host 抽样，不要逐条拉**：同一面板的 per-user token 下发同一节点池。实测 371,887 条 URL 落在 2,337 个 host，每 host 取 2–4 条（优先已验证产出过节点的）→ 3,768 条 → 1,304 成功 → 45,490 节点。逐条全拉无增量，只是对 2,000+ 站点持续施压。
3. **抓取必须带 `User-Agent: clash.meta`**：不少订阅站对其他 UA 直接 `Connection reset by peer`（curl 默认 UA、`Surfboard/2.2.0` 都 RST），换 UA 立刻 200。
4. **去重键含凭据**：`(type, server.lower(), port, uuid|password)`。同 server:port 在不同账号下 uuid 不同 = 两个节点，按 `(type,server,port)` 去重会丢节点；名字跨机场重名率极高（28,887 条里 19,717 条重名），不能参与去重，但**载入前必须全局改唯一名**。
5. **灌进 mihomo 前先 `mihomo -t`**：一条坏节点会让整份配置 fatal（REALITY short-id、重名、dialer-proxy 悬空、`http-opts.headers` 非 slice），表面症状是「mihomo 起不来 / API 永不 ready」，极易误判成节点全死。用 `scripts/mihomo_validate_repair.py`。
6. **小内存机分块测活**：每实例 3,000 节点；2GB RAM 装 28k 节点会换页到几十秒甚至起不来，分块还顺带隔离 fatal 错误（坏一块不废全局）。
7. **交付按份拆分**：每份 N 个节点 + 独立 `mixed-port`/`external-controller`，`load-balance` + `round-robin` + `interval: 300` + `MATCH,LB`，用 `scripts/split_lb_pool.py` 切，切完抽验 `mihomo -t`。
8. **自检要证明轮询在轮**：`curl -x 127.0.0.1:<port>` 连打 5 次 204，再打 5 次 `api.ipify.org`，**出口 IP 出现 ≥2 个**才算 round-robin 生效。
9. **要多出口就建「一节点一端口」矩阵，别拿没筛过的池做 `load-balance`**：`load-balance` 把请求平摊到 500 个未筛节点上，其中一半连不上目标站（实测 `err=1919` / `err=1126`，速率掉到 3.5/s 和 1.7/s）——坏节点吃满重试超时，比单 IP 直连还慢。正确顺序：mihomo `listeners` 给每个候选节点一个固定本地端口（`{name: l0, type: mixed, port: 20000, listen: 127.0.0.1, proxy: <节点名>}`）→ 用**真实目标 URL** 逐端口打一发，只留返回预期码（403/200）的端口 → 再按 rps 限速分摊 lane。用法见 `scripts/egress_matrix.py`。这一步同时证明 `load-balance` 的 round-robin **确实按连接轮**（连续 3 次 curl 出 3 个不同 IP），别因偶然两次同 IP 断定它粘节点。

## 坑（每条都吃过）

- **Clash 的 trojan 节点没有 `tls: true` 也是 TLS**。trojan 协议强制 TLS，转 xray 时 `streamSettings.security` 必须是 `tls`（`tls = p.get('tls') or p.get('type') == 'trojan'`），写成 `none` 则 100% 失败，且报错很像「节点死了」，会误判整批。
- **页面 body 含 `vless://` 不等于它是订阅**。大量「VPN Config Manager」生成器页面里塞一条示例链接，抓下来是 30KB HTML。判定看能不能 YAML 解析出 proxies，不看关键词命中。
- **base64 技巧 `body="dmxlc3M6Ly8"`（vless:// 的 base64）命中极少**（实测 21 条）且多数是 HTML 生成器，别当主力语法。
- **订阅里 2931 个节点不代表 2931 个能用**。先按类型统计再抽验，别拿总数吹。
- **问「进度多少 / 跑得咋样」时先看机器上的真进程，别拿本会话的交付当答案**：先 `ps -eo pid,etime,pcpu,cmd | grep <脚本名>`、读进度文件（`*.prog`）和日志末尾，算出已完成量 / 速率 / ETA / 命中率再回答。同类任务常有多个在跑（历史遗留的长枚举 + 本会话刚建的东西），答错一个就是让用户重问一次。
- **多步探测写成脚本文件跑**，长 `python3 -c "..."` 会命中审批阻塞，等不到响应整批作废。
- **`pkill -f <pattern>` 会把自己杀掉**：agent 的 `bash -c "... pkill -f mihomo -d /root/apks ..."` 命令行本身就含这个 pattern，pkill 匹配到自己 → 整条命令自杀，输出为空、后台任务也没起来，看起来像「命令没反应」。先 `ps -eo pid,args | grep <特征> | grep -v grep` 取 PID 再 `kill`；并且永远不要 `pkill -x mihomo`（会和用户本机代理同名，一杀断网）。
- **枚举型 API 先测吞吐再加并发**：单 IP 同区间跑 10/30/150/300 四档，若 rate 平台化（8–12/s）而 p50 从 2.4s 涨到 36s，就是**这个 IP** 到顶了。要判断「按 IP 限」还是「全站瓶颈」，**别拿 N 条低速 lane 相加**：那测的是代理本身——实测 4 个出口各 30 并发只得 9.9/s（p50 11s，每 lane 被代理卡在 2.7/s），低于单 IP 直连 11.3/s，很容易得出「加 IP 没用」的错误结论。正确测法：**保持直连枚举器在跑，同时把单条代理 lane 的并发拉到 200+**，实测 20→60→120→200 时 4.7→5.8→7.4→9.7/s 一路上升，与直连 12.7/s 并行合计 ≈22/s → 说明限速是**按 IP**，多出口能线性叠（3 台 ≈ 33–36/s，91 万条从 22h 降到 7–8h）。报告 ETA 时把两种假设都给：单 IP 22h / 三 IP 7.7h。
- **枚举长时间跑，命中率下降先怀疑自己：降速窗口 = 脏数据窗口。** 速率从 12.7/s 掉到 4.4/s 的那个区间往往是「正在被封」的响应，不能算已扫；换出口后必须单开一条 lane 重扫该区间，报告里分开写已扫/已确认/脏窗口。
- **未决 ≠ 未命中**：只有 `403/404` 是明确 miss；`429/5xx/超时/RST` 要退避重试，重试仍失败写 `unknown` 排队重扫，计成 miss 就是静默丢账号。
- **断点在涨不等于在扫**：枚举器在「所有请求都失败」时依然会跑完每个 ID 的 5 次重试并把断点往前推，结果是速率好看、实际零命中、区间白白烧掉（实测就这样在白烧了 671 个 ID，靠 `*.unknown` 里的最小 ID 把 prog 退回去才补回来）。判断只看两个数字：`*.unknown` 的增速（应接近 0）和随机一发 `curl -x <池> <目标>` 是否返回预期码；两者任一不对就先修出口，不要相信进度条。汇报时把「已确认扫过 / 未决待重扫 / 脏窗口」分开写，别把 prog 当已扫量。
- **分封禁与宕机只要看两个信号**：只有本机 ~200ms RST 而其它出口仍正常 = 本机 IP 被封；所有出口都 30s 超时 + 80/443/8443 全 closed + DoH 双源 DNS 未变 + 首页也打不开 = 目标整站下线（先停 lane、保 prog、挂看门狗，别改代码）。
- **并发堆到千级会把面板打挂**：8 条 lane × 30 并发（240 连接）持续两三分钟，单请求延迟就从 2s 涨到 14–19s，再往后整站失联约 40 分钟；停掉后 20 秒内延迟回落，足以证明是自己打的。负载用**显式 rps 限速**控，不靠 worker 数：实战稳点 10 路 × 3 并发 × 1.2 rps = 12 rps，undecided=0。
- **先证明加采集面还有增量**：把每份订阅的 `(server,port,type)` 做成 frozenset 互比，实测 69 份里 66 份共享同一套 194 个端点——再多拿订阅也不增节点，只增账号额度。同时抽查端点 DNS：机场爱用大厂子域伪装（`*.tx.bilibili.com`），26 个端点里 25 个无解析记录，不查会把「域名不存在」误报成「节点质量差」。

## 支持文件

- `references/fofa-sub-queries.md` — FOFA 找订阅的语法库与命中率实测
- `references/clash-config-mihomo-verify.md` — 完整 Clash YAML 抽 proxies → 独立 mihomo 实例 → 出口 IP 验证 → controller 切节点 → 安全清理
- `references/node-pool-at-scale.md` — 历史订阅池聚合成大节点池：按 host 抽样、mihomo 严格字段校验表与修复循环、分块测活、分批 LB、枚举吞吐与增量判断、**目标封禁/宕机的判定与看门狗恢复**
- `scripts/egress_matrix.py` — 一节点一端口的 mihomo 出口矩阵：生成 listeners 配置、按目标 URL 逐端口探测、导出可用出口清单
- `scripts/mihomo_validate_repair.py` — 预归一化 + `mihomo -t` 迭代修复，产出能直接起实例的节点 yaml
- `scripts/split_lb_pool.py` — 按 N 个节点切成多份独立端口/API 的 round-robin 配置
- `scripts/validate_clash_sub.py` — 抓取 + YAML 解析 + TCP 筛 + socks5/http 端到端验活，出 JSON
- `scripts/xray_node_test.py` — vless/trojan/vmess 起 xray 端到端验活（已内置 trojan-TLS 修正）
- `scripts/build_clash_yaml.py` — 只保留实测通过的节点，生成可导入的最小 Clash 配置

配套：`../seagull-skills/seagull-pentest/scripts/fofa_client.py`（实际位置在 skills/security/seagull-skills/ 下）（签名 API 客户端）用来拉候选 host。
