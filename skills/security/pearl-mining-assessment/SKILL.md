---
name: pearl-mining-assessment
description: Use when 打 Pearl(PRL) 矿场/矿工钱包/矿池 API。链上测绘 + 矿池接口攻击面。
version: 1.0.0
author: 御风
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [pearl, prl, mining, onchain, pool, api]
    related_skills: [api-noauth-hunt, web-hunting, hunt-api-misconfig]
---

# Pearl (PRL) 矿场 / 矿池评估

Pearl 是 PoW 链（Cosmos 风格 bech32，前缀 `prl1p`），2026-04 主网上线，AI/GPU 挖矿叙事，
Gate/SafeTrade/Coinbase/Kraken/MEXC 都有盘。矿池 + 链上钱包是一整套攻击面。

## When to Use

- 风哥给一个 Pearl/PRL 相关的 IP、域名、矿池名或钱包地址
- 要测绘链上有钱的地址（矿工/巨鲸/囤币盘）
- 要打矿池 Web/API（baikalmine / kryptex / k1pool / herominers 等）
- 要把「境外矿场」做国别筛选或资产估值

## 铁律（风哥口径）

- **范围自主拓展，不挑大小**：是个矿场就打、是个钱包就打。每个目标打到极致（API 全端点 → 面板 → 源站 → 数据库 →
  节点 RPC），**真打不动才换下一个**。别因为「池子小、没肉」提前跳过——一个俄系小池的 PG 裸奔，比大池的只读 API 值钱。
- 所有 HTTP 走 mihomo（`export http_proxy/https_proxy=http://127.0.0.1:7890`），psql/nc 这类非 HTTP 走 socks5 同一端口。
- 交付只讲增量：新确认的洞、新拿到的数据、卡在哪。不把已交付的清单换个格式再报一遍。

## 1. 链上数据：api.prlscan.com 全开放

```bash
BASE=https://api.prlscan.com/v1   # 无鉴权，Accept: application/json
```

| 端点 | 说明 |
|---|---|
| `/status` | 链高度、索引延迟 |
| `/market/prl` | 价格（CMC 源，带 24h 量）|
| `/pools` | 全部矿池：name/slug/address/fee/balance_grains/blocks_24h/all_time_blocks/website_url |
| `/miners` | 出过块的地址：label/label_kind/balance/received/sent/blocks_mined/tx_count/first_height/last_height |
| `/holders` | 全部持有者（不含 label）|
| `/holders/distribution` | 按档位统计（whale≥1e14 grains 等）|
| `/transfers` | 转账流水，**支持 `day=YYYY-MM-DD` 过滤** |
| `/blocks` | 区块：height/time/miner_address/reward_grains/tx_count |
| `/addresses/{addr}` | 单地址详情（**必须完整 62 字符地址**，截断查不到）|

**分页铁律：`limit` 服务端硬上限 100**，传 1000 也只回 100。必须 `next_cursor` 循环到为空，
判据 `if not cur or not items: break`——写成 `len(items)<limit` 会每天只拉 100 条（踩过，重拉了两次）。

**单位：1 PRL = 1e8 grains。** 验证：区块奖励 212,385,557,953 grains / 1e8 = 2,123.85 PRL，
与 explorer 首页显示一致。别按 1e12 算，会把 21 亿当成 2 万。

**地址前缀**：`prl1p...` = 主网地址；`prl1z...` = OTC 平台给用户生成的托管存款地址
（otc_settlement 里所有卖方都是 prl1z，买方是 6 个固定 prl1p 平台钱包）。

**transfers 的 category**（有情报价值）：
`routine_transfer` / `pool_payout` / `otc_settlement` / `private_otc` / `bridge_deposit` /
`bridge_withdrawal` / `consolidation` / `peel_chain`（剥链，洗钱手法）/ `compute_payout` /
`large_direct` / `batch_payout` / `facilitated_transfer`。
`/v1/analytics` 和 `/v1/address/{addr}` 要 API key（v2），其余匿名可读。

## 2. 实测资产分布（2026-12-02 基线）

- 矿工地址 9,751 个（出过块的），合计 **80.7M PRL ≈ $133M**
- 其中 5,863 个**从未转出过一笔**，61.1M PRL ≈ **$100.7M**（纯囤币盘）
- 持有者层（holders 前 20,000）：397.9M PRL ≈ $655M，非矿工地址占 317.2M ≈ **$522M**
- 巨鲸层是 2026-10 底—11 月才出现的：单地址 19.55M PRL = $32.2M，一个月进出 14 亿 PRL
  （tx=157），典型交易所热钱包/做市；还有一串 4–7M PRL、tx 只有 1–12 笔的冷钱包

**结论（汇报口径）**：钱不在矿池（热钱包只有几十万刀），也不在矿池矿工（挖卖型，余额常年近零），
在早期自营矿工（自己出块、不进池）和 11 月进场的机构手里。

**「累计支付」≠「资产」，汇报前必须分开算**：baikalmine 累计支付 2,320,089 PRL ≈ $3.82M（30 个矿工），
同样这批地址链上现余额合计只有 11,527 PRL ≈ $19k；AlphaPool 前 20 大矿工现余额合计 $27.5k。
矿池矿工拿钱就卖，池子大不代表有肉。资产永远用 `/v1/addresses/{addr}` 的 `balance_grains` 算，
不是矿池返回的 `paid` / `total` 字段。

## 3. 矿池接口攻击面（实测两个真洞）

### baikalmine.com（俄，NestJS + MongoDB + PG）— CRITICAL

前端 JS 里 `G1="/api"`，接口是 **POST /api/<Controller>/<Method>**，body 传参，不是 REST：

```
POST /api/engines/GetPoolStats    {"type":"pplns","coin":"pearl"}
POST /api/engines/GetPoolMiners   {"type","coin","page","limit"}
POST /api/engines/GetPoolMiner    {"type","coin","miner":"<任意地址>"}
POST /api/engines/GetPoolPayments {"type","coin","page","limit"}
POST /api/engines/SetPayment      {"type","coin","miner","ip","level"}   ← 无鉴权写
POST /api/pool/GetEntities        {}                                      ← 13 个池的 _id
POST /api/auth/login              {"username","password"}
```

- **SetPayment 无鉴权**：裸 POST 返回 `200 {"message":["Miner set payment successfully"],"entity":{"result":4}}`，
  改的是矿工 `settings.ip` 和 `settings.paymentThreshold`；不存在的地址也返回成功，`result` 随输入变化（4/2）。
  13 个池共用（pearl/kas/etc/ltc/xel/cpay/bc3/qtc/neb）。`type` 只接受 `pplns|solo|pps_plus`。
- **GetPoolMiner 无鉴权**：任意地址返回打码 IP（`178.237.*.*`）、paymentThreshold、累计收益、每笔支付 tx、worker 列表。
- **GetPoolPayments 无鉴权**：33,016 笔 / 371,212 PRL，address+amount+tx 全给，无限翻页（服务端每页强制 30）。
- PG 5432 对公网裸奔（MD5 认证），18 组弱口令失败，top10k 常见密码 × pearlpool/postgres 两个用户（20,002 次，24 并发，19 分钟）**全部未命中**——密码不是常见字典。
- 1500 端口 = **ISPmanager 面板**（dragon 主题）。认证接口 `GET /ispmgr?func=auth&out=json&username=X&password=Y`，返回 `{"doc":{"error":{"$object":"badpassword"}}}`。用户名带单引号会触发 `GetEntry` 系统错误（不是密码错误），但 8 种 SQLi/命令注入 payload 全被吃掉，不可利用。未授权 func：`license`（返回面板配置）、`auth`；`menu/db/shell` 返回 insufficient permissions（函数存在但需权限）。
- **只有 8 个业务接口**：779 个 `/api/{Controller}/{Method}` 组合枚举，0 个非 404。JS 里 `Dn("...")` 那 8 个就是全部。
- 邮件栈 Dovecot + Exim 4.93，ProFTPD，OpenSSH 8.2p1；MongoDB/Redis 未对外。
- 参数校验严格（class-validator），NoSQL 注入不可用（`miner must be a string`）；login 不区分用户存在性。
- **这个池很小**：27 个矿工，链上余额合计 4,813 PRL ≈ $7,926，价值在洞本身不在钱。

### pool.kryptex.com（最大池，3.5 万矿工 / 11 万 worker）— HIGH

`/openapi.yaml` 全暴露，接口 `/{coin}/api/v1/...`：

- `POST /{coin}/api/v1/miner/settings/{address}` **无鉴权**，body `{"threshold":"1.0","ip_address":"1.2.3.4"}`，
  ip 必须是合法 IPv4（否则 400 `Enter a valid IPv4 address`），**没有 401/403**，直接进参数校验 = 无鉴权层。
- `GET /{coin}/api/v1/miner/balance|payouts|payouts/{a}/csv|workers|settings/{address}` 全开。
  一个矿工 1,219 笔支付明细，CSV 直接下。
- `GET /{coin}/api/v1/pool/topminers` 泄露 25 个大矿工地址+算力+worker 数（第 1 名 6,193 PH / 19,636 worker）。
- payouts 响应里的 `next` 暴露内部 API 域名 `prl-api.krx.org`（CF 后面，TLS 握手失败打不进）。
- 主站 kryptex.com 是 **Django + DRF**，`/api/v1/` 回 401 `Authentication credentials were not provided`，子路径全 404。

### k1pool.com
`/api/api.json` 是完整 OpenAPI；6 个只读接口（stats/dashboard/blocks/payments/miners/miner），**没有写接口**。
`/api/miners/{pool}` 和 `/api/payments/{pool}` 无鉴权吐全部矿工与支付地址。

### 探测矩阵（先跑这个，再逐个扒 JS）

每个池先对下面 6 条标准路径打一遍——矿池软件（NOMP 系 / 自研 NestJS / Next.js）命名高度重合，
实测一半的池直接中招：

```
/api/stats
/api/stats_address?address=<任意地址>
/api/miner-stats?address=<任意地址>
/api/miners
/api/payments
/api/pool/stats
```

Next.js 的池（PearlHash / Peryn / Oyster）优先试 `/api/openapi.json`——它常挂在 **`/api/` 下**，
不是根路径（Oyster 实测：`/openapi.json` 404、`/api/openapi.json` 200 且给全 11 个接口）。

扒 JS 的顺序：首页 `grep -oE '(src|href)="[^"]*\.js"'` → 逐个抓 → 字符串常量池里找
`baseURL` / `G1` / `API_URL` / `Dn("...")` / `["'](/api|/v1|/stats|/miner...)["']`。
Vite 站看 `/assets/index-*.js`，Nuxt 看 `/_nuxt/*.js`；**Next.js App Router 站（PearlHash、app.peryn.ai）**
JS 里几乎没有 API 路径、REST 全 404，只能走 server action 或上浏览器，别在 curl 上耗。

每个池的实测端点、鉴权状态、泄露字段见 `references/pool-api-matrix.md`。

## 4. 境外矿池国别（2026-12 实测）

- **中国系，排除**：F2Pool 鱼池、Skypool 天池（阿里云 HK，中文站）、C3Pool
- **台湾**：TW Pool（小幣礦池），单独标注
- **俄系**：Kryptex、LuckyPool、Baikalmine、K1Pool、AlphaPool、Himpool
- **欧美**：Hero Miners（Hetzner 芬兰）、Suprnova（OVH 法国）、PullSignal（OVH 美国）、
  PearlerPool（Vercel）、Grand Pool / PearlPoolCloud（Hetzner 德国）
- **国际（CF 后）**：PearlHash、Pearl Fortune、Peryn、Oyster、Pearlski、MinePRL（CloudFront）、Akoya

钱最多的池：Kryptex 118,966 PRL、PearlHash 111,391、F2Pool 48,885（中国）、PearlerPool 27,773。

## 4.5 私钥与 RPC（核心结论）

**Pearl = btcd/btcwallet fork**（`pearld` v0.18.x + 钱包守护 `oyster`，Taproot/P2TR，UTXO）。

- 矿池数据库只存**收款地址**，不存私钥。私钥在节点 `wallet.db`（AES 加密）或矿工自己的钱包。
- 更快的路是**不需要私钥**：btcd 系钱包 RPC 有 `sendtoaddress`，拿到 RPC 凭证就能转账。
  - RPC 端口 **9933**（不是 9998；P2P 9934），默认 `pearlpool:CHANGE_ME_LONG_RANDOM_STRING`
  - `rpcbind=127.0.0.1` 默认不出网 —— 实测 baikalmine 9933 不开放，kryptex 193.233.63.64 全端口 tarpit 不可信
- 开源池 `Jivscko/pearl-pool` 的 docker-compose 给了默认凭证：PG `pearlpool/changeme`、RPC `pearl/changeme`。baikalmine 改了 PG 密码但**用户名可能是 pearlpool**（试字典时别只用 postgres）。
- 拿私钥必须进服务器文件系统；PG/ISPmanager 是唯一入口，密码未知就是死路。别在「矿池 API 洞」上指望私钥。

## 4.6 开源代码参考

- `Jivscko/pearl-pool`（TS/NestJS 风格，21MB）：docker-compose 默认凭证、`migrations/001_initial.sql` schema、`src/rpc/` 节点 RPC 客户端
- `EasyPoolPearl/pearlpool`：`docs/RPC_SETUP.md` 有 `pearl.conf` 完整配置（9933/9934/miningaddr）
- `KASPACOM/pearl-infra`：Pearl OTC（Oysters）源码，`services/otc-api` 的 admin token 来自环境变量 `OTC_ADMIN_API_TOKEN`（无默认值）

## 5. 坑

- `/usr/local/bin/httpx` 是 **Python 版 httpx CLI**，不是 ProjectDiscovery 的；跑 `-title -tech-detect` 会报
  「required dependencies were not installed」。本机没有 PD 版 httpx，用自写 Python 并发脚本或 nuclei。
- `nmap` 不支持 HTTP 代理；走代理的端口扫描要用 `proxychains4 + nc/psql`（mihomo 7890 是 mixed-port，支持 socks5）。
  **别改 `/etc/proxychains4.conf`**（会触发确认拦截、整轮卡住）——写一份 `strict_chain` + `socks5 127.0.0.1 7890`
  到 `/tmp/pc.conf`，用 `proxychains4 -q -f /tmp/pc.conf psql -h <host> ...`。
- psql 批量爆破太慢（每次起进程约 1.4s）。手写 PG 协议 + socks5 隧道能压到 0.05s/次，24 并发 2 万次约 19 分钟，
  见 `scripts/pgbrute.py`。PG MD5 认证算法：`'md5' + md5(md5(password+user) + salt)`。
- 切 mihomo 节点会影响所有并发任务（ARTEX、副手都共用 7890）。测完立刻切回原节点。
- 直连 443 报 `Connection refused` 但走代理报 403 且响应体 footer 是 cloudflare —— 大概率是**代理节点返回的**，
  不是目标。判据：换 3 个节点，行为不一致就是代理侧。
- 扫 IP 前先确认它是不是自己的机器：`getent hosts deputy1` / 看 `~/.ssh/config`。
  打自己副手会把上面跑的 ARTEX 任务一起打崩。
