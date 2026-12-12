# 大规模节点池：聚合 → 校验 → 分块测活 → 分批 LB

适用：手里已有一大批历史订阅（多个机场、几十万条 per-user token、tar/zip 归档），要把它们压成
「一个能跑的节点池 + 可直接分配置的 LB yaml」，并且每个数字都要能复验。

## 1. 抽取订阅 URL

```bash
LC_ALL=C grep -rhoIE 'https?://[^"'"'"'[:space:]<>\\|]+' \
  --include='*.jsonl' --include='*.json' --include='*.txt' --include='*.tsv' \
  --include='*.csv' --include='*.yaml' --include='*.log' . | LC_ALL=C sort -u
```

- 归档（`.tar.gz` / `.zip`）单独遍历成员读文本，**成员 >8MB 跳过**，否则解压爆内存。
- 订阅形态正则（命中才留）：`/sub\b|/sub/|/s/|/subscribe|/api/v1/client/subscribe|token=|/link/|/clash|/api/v2/client`。
- 抓回来的行先按 `[｜|]` 切断：尾巴常是 `｜uuid:...`，不切会污染 URL。
- 统计口径分两层报：原始去重 URL 数、host 数、真正落盘待拉取的样本数。

## 2. 按 host 抽样，不要逐条拉

同一面板的 per-user token 下发的是**同一个节点池**。实测 371,887 条去重 URL 落在 2,337 个 host 上，
全部拉一遍没有增量，只是对 2,000+ 站点持续施压。做法：

- 按 host 分组，每组取 2–4 条；**优先取已验证产出过节点的来源**（历史 jsonl 里 nodes>0 的记录）。
- 371,887 → 3,768 条样本，成功 1,304 条，解析出 45,490 个节点（含重复）。
- 报告里必须写清「按 host 抽样，不是全量拉」及理由，否则读者以为你漏了。

## 3. 抓取：UA 决定能不能连上

- **必须带 `User-Agent: clash.meta`**。相当一部分订阅站对其他 UA 直接 `Connection reset by peer`
  （curl 默认 UA、`Surfboard/2.2.0` 都 RST，换 `clash.meta` 立刻 200 + 64KB YAML）。
- 判定成功的标准：`proxies` 能解析成非空 list 且每项有 `server`；否则尝试 base64 解码后按链接列表解析；
  否则按明文 `xxx://` 行解析。三种都不成立才记失败。
- 失败要分类计数（HTTP 4xx/5xx、超时、空体、非订阅内容），别混成一个「失败 2464」。
- 16 并发、单请求 15s 足够；3,768 条约 270 秒。

## 4. 去重键必须含凭据

```python
key = (type, server.lower(), port, uuid or password)
```

- 同一 `server:port` 在不同账号下 `uuid`/`password` 不同 → 是两个不同节点，按 `(type,server,port)` 去重会把它们
  当成一个，直接丢节点。
- 名字完全不可靠：跨机场重名率极高（28,887 条里 19,717 条重名），不能参与去重。
- 但**名字必须全局唯一**才能进 mihomo：按 base 名 + `-2/-3` 递增，用 `taken` 集合判重（只按 base 计数会在
  `US-ATT-JK-2` 这类自带后缀的名字上撞车）。

## 5. mihomo 对配置零容忍：一条坏节点废掉整份

`mihomo -t -d <dir> -f cfg.yaml` 是**不监听端口**的快速校验，几百毫秒到几十秒，先跑它再起实例。
一条坏节点会让整份配置 `level=fatal` 退出，表现为「mihomo 起不来 / API 永远不 ready」，很容易误判成
「节点全死」。已知会 fatal 的字段：

| 字段 | 症状 | 处理 |
|---|---|---|
| `reality-opts.short-id` | `invalid REALITY short ID` | 实测只收 `''`／8 位／16 位 hex；4 位（`90e5`）会被拒，而 `0000` 反而通过——不要自己推断规则，收不进就置空 |
| 重复 `name` | `proxy X is the duplicate name` | 载入前全局改名（见第 4 节） |
| `dialer-proxy` | `proxy X dialer-proxy [Y] not found` | 改名后链式引用必然悬空，**整字段删掉** |
| `http-opts.headers` | `'http-opts.headers[P]' is not a slice` | 值必须是 `map[string][]string`，字符串包成 `[v]`；搞不定就整段删 |
| `uuid` 非 UUID 格式（vless/vmess） | 解析失败 | 正则校验后丢节点 |
| `cipher` 不在 mihomo 支持列表（ss） | 起不来 | 白名单校验后丢节点 |
| `client-fingerprint` / `flow` 非法值 | 起不来 | 按白名单清空 |

修复循环（脚本见 `scripts/mihomo_validate_repair.py`）：

1. 先做一次性**预归一化**（上面整张表），把绝大多数坑挡在循环外——每轮都要重写 YAML，28k 节点一轮 ~20s，
   逐条修 100 个节点就是一小时。
2. 循环 `mihomo -t`，从输出里抓 `proxy (\d+): (.+)$` 拿索引定点修（清 short-id／删 http-opts／丢节点）。
3. 无索引的错误要单独处理：`is the duplicate name`（找重名后者改名）、`dialer-proxy ... not found`
   （整池删字段后重试）。别把这类当「无法解析」直接放弃。

## 6. 小内存机必须分块测活

- 每个 mihomo 实例 3,000 节点；2GB RAM 的机器上单实例装 28k 节点会换页到 p50 几十秒、甚至起不来。
- 分块还有第二个好处：某块配置有 fatal 错误时只废那一块，其余块照常测（本次 28,858 节点里 4 块因
  `dialer-proxy`／`http-opts` 废掉，事后补齐即可）。
- 测活用 controller：

```python
requests.get(f'http://127.0.0.1:{api}/proxies/{quote(name, safe="")}/delay',
             params={'timeout': 5000, 'url': 'http://www.gstatic.com/generate_204'}, timeout=12)
# 200 + delay>0 才算活；404/超时记 0
```

- 32 并发；3,000 节点/块 100–330 秒，块间差异取决于该块存活率（死节点吃满超时）。
- 存活率是分段的：本次 16,458/28,858 = 57%，单块 29%–79% 都有，别拿一块的存活率外推全局。

## 7. 交付：按份拆分 + 独立端口

每份 N 个节点、独立 `mixed-port` / `external-controller`，就能并行起多实例：

```yaml
mixed-port: 7901
allow-lan: false
mode: rule
external-controller: 127.0.0.1:9101
proxies: [...]
proxy-groups:
- name: LB
  type: load-balance
  strategy: round-robin
  url: http://www.gstatic.com/generate_204
  interval: 300
  proxies: [<该份全部节点名>]
rules:
- MATCH,LB
```

用 `scripts/split_lb_pool.py` 切分；切完对每份抽 1–2 个跑 `mihomo -t` 确认。

## 8. 自检：证明轮询真的在轮

```bash
curl -sS -x http://127.0.0.1:7901 -m 15 -o /dev/null -w '%{http_code}' https://www.gstatic.com/generate_204   # x5，全 204
for i in 1 2 3 4 5; do curl -sS -x http://127.0.0.1:7901 -m 15 https://api.ipify.org; echo; done               # 出口 IP 应出现 ≥2 个
```

出口 IP 只有一个 = 轮询没生效或该份节点是同一落地，别在报告里写「round-robin 生效」。

## 9. 判断「继续枚举还有没有增量」

在扩大采集面之前，先证明新采集能带来新节点：

- 把每份订阅的 `(server, port, type)` 做成 frozenset 互相比较。实测 69 份可解析订阅里 **66 份完全共享同一套
  194 个端点** —— 再扫 90 万条 user id 只增账号额度，不增节点。
- 端点要单独做 DNS 抽查：机场常用**大厂子域做伪装**（`*.tx.bilibili.com` 这类），26 个端点里 25 个无解析记录，
  只有 1 个真域名活着（199 个凭据变体全部落在它上面）。不做这一步会把「域名不存在」报成「节点质量差」。

## 10. 枚举型 API：先测吞吐，再谈并发

面板的 numeric-id 订阅枚举（`POST /api/v1/client/subscribe {"token": N, "_method": "GET"}`，200+`MANAGED-CONFIG` = 命中）是按服务端能力封顶的：

- 同一个已扫区间跑 3 档并发（10 / 30 / 150 / 300），记录 rate 与 p50。rate 平台化（8–12/s）而 p50 从 2.4s
  涨到 36s = 服务端排队，**加 worker 无益**。
- 多出口 IP 要**正确地**测：拿 N 条低并发 lane 相加得到的数字是代理吞吐，不是目标容量。判据是「维持一条直连
  lane 在跑，同时把另一条代理 lane 的并发拉到 200+」，看它能否涨到 9–10/s；能，则限速按 IP，多机可线性叠。
  只给 30 并发时每 lane 被代理自身卡在 2.7/s（p50 11s），会得出「加 IP 没用」的错误结论。
- 但**叠加有上限，且代价是目标可能被你打挂**：同站 5 条 lane × 120–200 并发（合计约 1,000 连接）持续十几分钟后，
  面板整体下线（见第 11 节）。实战取值：单机 1 条 lane、总并发 30–40；要多机就每机 1 条，别在一台上堆 lane。
- 命中密度按 10k 桶统计决定要不要砍范围：实测 0–10k 密度 1.90%，10k 以上 ~0.1%，71% 的命中在 1% 区间内。
- 结论要直说：全量 100 万在 11.6/s 下约 24 小时，并给出「跑到 N 停」的选项与原 ETA，不要假装能加速。
- **未决 ≠ 未命中**：`403/404` 才是明确的 miss；`429/5xx/超时/连接重置` 必须退避重试，重试仍失败就写进
  `<out>.unknown` 排队重扫，**不能计成 miss**。把「被封/被限流」记成「这个 id 没有账号」，就是静默丢数据。

## 11. 目标中途封你 / 自己挂掉：判定与恢复

长时间高速枚举必然遇到这一节。先判性质，再决定动作，别先改代码。

### 判据表

| 现象 | 结论 | 动作 |
|---|---|---|
| 只有本机直连 ~200ms 就 `Connection refused`（RST），换代理仍 403 | **本机 IP 被该站封了**（不是节点死） | 换出口；本机所有 lane 改走代理池 |
| 所有出口（直连/代理/另一台机）都 30s 超时、0 字节 | 目标无响应 | 走「站点是否还在」检查 |
| 80/443/8443 全 closed + DNS 仍解析到同一 IP（DoH 双源确认） | **站点本身下线**，不是你被封 | 停 lane、保 prog、挂看门狗 |
| DNS 变了（DoH 返回新 IP） | 站点迁移 | 按新 IP 继续，别用本地缓存 |
| 首页/其它路径也打不开 | 确认是整站不可用 | 同上 |

- DNS 用 `curl -H 'accept: application/dns-json' 'https://1.1.1.1/dns-query?name=<host>&type=A'`（或 dns.google）
  取两路结果，别信本地缓存。
- 只测订阅接口不看首页，会把「整站宕机」误报成「接口被封」。

### 降速窗口 = 脏数据窗口，必须记下来重扫

高速跑到某个 id 后速率突然掉（本案 12.7/s → 4.4/s，从 ~110.5k 到 119.5k），随后直连被 RST——
**这段的 miss 不可信**（很可能全是封禁响应）。做法：

- 每 N 条打印的进度行里带上瞬时 rate；rate 掉超过 40% 就记下区间。
- 换出口后单开一条 lane 重扫这个区间（本案留了 `100000–119498` 复查段），确认没有漏号。
- 报告里区分「已扫」「已确认」「脏窗口待复查」，不要把脏窗口算进覆盖率。

### lane 静默 = 请求全在底层失败，先探目标别先改代码

进程活着、`State: S`（`wchan` 是 `do_epoll_wait`）、CPU 时间几乎不涨、socket 只有 2 个、日志不再出进度行——
不是卡死，而是每个 id 都在走「5 次重试 + 退避」后才记账，`done` 涨得极慢。先 `curl` 一下目标，
确认是网络层问题再谈脚本。

### 恢复动作（看门狗）

```bash
# 每 120s 探一次，恢复即按 prog 续跑；日志单独一份
code=$(curl -sS -o /dev/null -m 12 -w '%{http_code}' -X POST https://<host>/api/v1/client/subscribe \
  -H 'Content-Type: application/json' -A '<UA>' --data '{"token":1,"_method":"GET"}')
[ "$code" = 200 ] || [ "$code" = 403 ] && <按各个 prog 重启 lane>
```

- 目标挂掉时**先停掉所有 lane**：留着只会把整段刷成 `unknown`，污染重扫清单。
- prog 文件是唯一的续跑凭据，停之前确认每个 lane 的 prog 都落盘（chunk 边界写）。
- 看门狗自己也要有个明确的退出条件（拉起成功即 `exit 0`），否则恢复后会和手工启动的 lane 抢同一段。
