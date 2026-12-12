# 矿池 API 矩阵（2026-12 实测，全部未授权可读）

按「泄露价值」排序。标 ⚠ 的是能直接吐矿工清单的。

| 池 | 端点 | 泄露 |
|---|---|---|
| **baikalmine** | `POST /api/engines/GetPoolMiners` | ⚠ 全部矿工地址+算力+lastShare+isOffline |
| | `POST /api/engines/GetPoolMiner` `{"type","coin","miner"}` | 任意矿工打码 IP、paymentThreshold、累计收益、每笔 tx、worker |
| | `POST /api/engines/GetPoolPayments` | 全池支付 33,030 笔（address/amount/timestamp/tx），服务端每页强制 30 |
| | `POST /api/engines/SetPayment` | **无鉴权写**，改 settings.ip / paymentThreshold |
| | `POST /api/pool/GetEntities` `{}` | 13 个池的 MongoDB `_id` 与配置 |
| **kryptex** | `GET /prl/api/v1/pool/topminers` | ⚠ 25 个大矿工地址+算力+worker 数（第 1 名 6,193 PH / 19,636 worker，名字可填邮箱） |
| | `GET /prl/api/v1/miner/balance\|payouts\|payouts/{a}/csv\|workers\|settings/{a}` | 任意矿工余额、1,219 笔支付明细、CSV 直接下 |
| | `POST /prl/api/v1/miner/settings/{a}` | **无鉴权写** `{"threshold","ip_address"}`，ip 必须合法 IPv4 |
| **luckypool** | `GET /api/stats_address?address=<addr>` | ⚠ 任意矿工：email 字段、paymentThreshold、unlocked/locked、**worker 的 region（ru1）、minerAgent 版本、端口、firstConnect** |
| | `GET /api/stats` | 含 config：coin/redisKey/explorer/端口表 |
| **herominers** | `GET /api/stats_address?address=<addr>` | ⚠ 32 字段：balance/paid/roundScore/blocksFoundPool/soloBlockStats/minPayoutEffective |
| | `GET /api/stats` | 池统计 + charts |
| **oyster** | `GET /api/openapi.json` | 完整 OpenAPI（11 个 GET，无写接口） |
| | `GET /api/v1/miner/{addr}` / `/workers` / `/payments` / `/pplns-window` / `/found-blocks` | 任意矿工余额、per-worker 遥测、支付历史 |
| | `GET /api/v1/pool/blocks` / `/blocks/{h}/credits` | PPLNS 分成明细 |
| **alphapool** | `GET /api/miners` | ⚠ **50 个大矿工地址+worker 数+算力+份额**，第 1 名 16.65 PH/s |
| | `GET /api/stats` | 链状态 |
| | `/admin/` Basic Auth 401（realm=Pearl Pool Admin），312 组字典未命中 |
| **peryn** | `GET /api/payments` | 每 2 小时一批、1,200 payee、9,700 PRL ≈ **$191k/天**；`usdtPayments` 走 BSC 付 USDT |
| | `GET /api/blocks` / `/api/live` | 区块、AI 模型价格表 |
| | `app.peryn.ai` login/console/miner/cloud/affiliates | Next.js App Router，REST 全 404 |
| **k1pool** | `/api/api.json` | 完整 OpenAPI（6 个只读） |
| | `/api/miners/{pool}` / `/api/payments/{pool}` | ⚠ 全部矿工 + 支付地址 |
| **grandpool** | `api.grandpool.io/pools` | 9 个池的 info（blockchain/algo/fee/solo） |
| **pullsigal** | `/api/stats` | 池统计（1.2KB） |
| **pearlhash** | 只有 `/api/stats`（191 字节） | 其余全 404，Next.js App Router 无 REST |

## 打不动的

- **pearlhash.xyz**：除 `/api/stats` 外所有路径 404（含 `/miner/{addr}`、`/dashboard`、`/login`）；`pool.pearlhash.xyz` → AWS Global Accelerator（stratum 入口）
- **prl.suprnova.cc**：老牌静态站，`/users/` 404，`.env` 403，面板是 `YourStats.html`
- **mineprl.com**：S3 静态站，所有路径 200 但都是 SPA fallback（2704 字节）
- **pearlfortune.org**、**pearl.jetskipool.ai**、**pearlpow.com**、**pearlpool.cloud**、**pearlpool.io**、**coin-miners.info**、**goldenpool.net**、**akoyapool.com**：站少/挂了/S3，JS 抓不到 API
- **pearlerpool.com**：Vercel 单 JS，无 API 路径

## 判据

「200 但内容一致」= SPA fallback，不是接口。同一路径多次请求响应长度完全相同（如 3476/2704/20000 字节），
直接判定无此端点，别继续换编码试路径穿越。
