---
name: efan-newpanel-assessment
description: Use when assessing efanccyun.org airport panel.
version: 1.0.0
author: 御风
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [airport, efan, api, assessment]
    category: security
---

# 饿饭cc云新面板评估（efanccyun.org / efanyunapi.com）

## When to Use

- 目标域名命中 `efanccyun.org` / `efanccyun.homes` / `api.efanapp.com` / `api.efanyunapi.com` / `ca.bitznet.app` 同族
- 要复盘或复用「免认证 `/v1/clients/{id}` 全量脱库 → 撞库 → 订阅」这条链
- 评估其它「WHMCS/v2board 主站 + 自研 APP 聚合层」双栈机场（同类漏点）

2026-11-23 迁移后的新系统：Vite+React SPA + Go 后端，**不是** WHMCS/V2board。旧系统在 `efanccyun.homes`（WHMCS，保留一个月后下线）。

## 历史最大战果：`/v1/clients/{id}` 免认证全量脱库（2026-11，已修）

旧 WHMCS 栈时期，Go 聚合层 `api.efanapp.com` 的客户查询接口**完全没挂鉴权**：

```
GET https://api.efanapp.com/v1/clients/{id}     # 无 token / 无 cookie / 无任何头
→ {id, uuid, email, firstname, lastname, companyname, status, created_at, updated_at}
```

- id 连续 2–376204（二分定上界），`/v1/clients/` 带斜杠还免认证吐前 50 条；`page/limit/offset/cursor/last_id` 全被忽略
- 结果：**365,165 条 / 365,158 唯一邮箱**，覆盖 id 空间 97.1%（Active 64,501）
- 判据必须是业务码 `code:0`，不能只看 HTTP 200（存在 `200 + code:1` 业务错误）
- 邮箱本身没密码/订阅；下游靠 **登录零限速**（30 次/9.3s 无锁定）撞库 → 482 号 → 477 条有效订阅 / 39,720 GB
- 2026-12-05 复核：`/v1/clients/{id}` → `{"code":1,"message":"资源不存在"}`，`/v1/clients` → `接口不存在`，**已修**

完整方法（id 标定、存活率抽样、四件套脚本、数据画像、时间线）见 `references/client-db-dump.md`。
教训：双栈机场的**聚合层/桥接层**最容易漏鉴权，主站有中间件不代表 APP API 有。

## 架构与入口

| 项 | 值 |
|---|---|
| 主站 | `https://efanccyun.org`（CF 白标 `cf.cf556677881.com`） |
| 同后端别名 | `https://api.efanapp.com`（同 `/v1/*`） |
| 订阅网关 | `https://api.efanyunapi.com` |
| 推广域 | `https://api.efanapi.com`（301 回主站，无独立后端） |
| 前端 | `/assets/index-*.js`（单 bundle，无懒加载 chunk，无 sourcemap） |
| 鉴权 | 请求头 Authorization 携带 uuid-v4 令牌；前端存 localStorage["efanuser:token"] |
| 响应 | `{code,message,data}`，`code:0` 成功 |

**SPA catch-all 陷阱**：所有非 `/v1` 路径返回同一份 1316 字节 index.html。判据是 size 相同，不是状态码。

## 接口全量（从 bundle 的 `ne` 对象还原）

公开：
```
GET  /v1/app/config /v1/app/downloads /v1/app/version?platform=
GET  /v1/plan-categories /v1/user/plans /v1/node-stats /v1/user/payment-methods
GET  /v1/announcements[/{id}] /v1/tutorials[/{id}] /v1/unlock-embed
POST /v1/login /register /forgot-password /reset-password /aff/click /user/enter
GET  /v1/health /v1/ping
```
需认证：
```
GET  /v1/user/balance /withdrawals /affiliate /my-services /orders
POST /v1/user/withdrawals /recharge /password /orders /orders/batch /user/coupons/quote /account/delete
GET  /v1/user/services/{uuid}/traffic
POST /v1/user/services/{uuid}/{upgrade,devices,reset-key,early-reset}
POST /v1/user/services/early-reset   (批量, body service_uuids[])
GET  /v1/user/orders/{out_trade_no}
POST /v1/user/orders/{out_trade_no}/payment
```
仅 APP 有：`POST /v1/session/refresh`、`POST /v1/whmcs/sso-login`、`GET /v1/app?flag=wassvpn`

## 订阅链路（核心）

```
1. POST /v1/login {email,password}
   → data.token                    （账号会话 token：/v1/session/refresh、/v1/whmcs/sso-login）
   → data.my_services[].access_token（service 级 bearer，只给 /v1/app）
2. GET /v1/app?flag=wassvpn  + Bearer <access_token>
   → { proxy: base64(RSA-2048 PKCS#1 v1.5 + zlib), subscribe_token, whm_hosting_id }
3. 订阅 = https://api.efanyunapi.com/clash/{whm_hosting_id}/{subscribe_token}
```

- `/v1/app` 认证行为：**无 token → 401「请先登录」；任意 Bearer（含随机串）→ 403「Access denied」**。第一层只检查 header 存在，第二层查 service access_token。
- access_token 是独立随机值，**不等于** service_id、subscribe_token、service uuid（全部实测）。
- 网关 `/clash/{id}/{token}` 对任何 id 返回 `403 核心拒绝认证，旧快照已失效`；`/clash/0/x` 返回 502；带 query 返回 `400 请求不符合接入或身份规则`。**无 id 存在性差异，无法枚举。**
- 网关 `/api/v1/*` 全路径统一 `401 {"ok":false,"error":"登录已失效，请重新登录","login":true}`（中间件，不泄露路由）。

**卡点**：没有 service 级 access_token 就进不去订阅。唯一来源是「有套餐的账号登录」。

## 已确认的死路（不要重复投入）

| 面 | 结论 |
|---|---|
| SQLi | login email 有格式校验；register email 接受 `a'@x.com` / `a';SELECT/**/pg_sleep(3)--@x.com` 但 INSERT 参数化（无延迟，pg_sleep 1/3/6 三组对照全 1.3s）；page/page_size 转 int；uuid 路由有格式约束（特殊字符 404）；coupon code 限 2-32 位字母数字连字符；aff 限 8 位 |
| IDOR | 订单/service/traffic/my-services 全按 user 隔离；account/delete 校验邮箱归属；sso-login 传 user_id 无效（ticket 绑定 token 账号） |
| 金额 | recharge/withdrawals 负数/0/小数位/超限全拦；下单 body 塞 amount/price/total 无效 |
| 参数绑定 | 跨套餐 cycle_uuid/device_uuid 全拦（「请选择周期/设备数」）；visible=0 周期不可购买 |
| 支付回调 | `/v1/payments/notify/{32hex}` 对所有伪造返回 400 `fail`；**hash 全局固定**（所有订单共用 `959b1bf7a080dfd763ed13efd108284f`），靠 out_trade_no 区分 |
| 验证码 | `/v1/reset-password` 第 10 次 → 429，**按 email 计数**（换 email 不受影响） |
| SSO ticket | 64 hex 随机、一次性、换 UA 无效 |
| 请求走私 | CL.TE / TE.CL → CF 400；TE.TE → 501 |
| 源站 | 主域+子域全 CNAME 到白标 CF；历史 DNS 的 5 个非 CF IP 经协议验证全是 CF 边缘（`Server: cloudflare`） |
| 静态泄露 | 全 SPA fallback，无 .git/.env/备份/sourcemap |

## 确认的配置级问题（可报但打不穿）

1. 登录单线程零限速（并发 >3 才 502，是保护不是洞）
2. 注册免邮箱验证 + 无限速（id 自增，2026-11-25 已到 379735）
3. 优惠券枚举零限速；**已确认有效券码：`efan24`=8折（两年付）、`efan36`=7折（三年付）**，大小写不敏感
4. token 无过期、无服务端登出端点（/v1/logout 404）
5. 未授权泄露：`/v1/user/plans` 14 套餐全量（uuid/周期价/设备加价档/升级链）、`/v1/user/payment-methods` 3 渠道+10% 费率、`/v1/node-stats` 15 台节点负载/内存/磁盘/uptime、`/v1/app/config` 网关地址
6. 注册 409「邮箱已存在」可批量枚举账号
7. CORS 反射任意 Origin + `allow-credentials:true`（认证走 header，暂不可利用）
8. 无 CSP/X-Frame-Options/HSTS
9. APK（Flutter，libapp.so）硬编码 GlitchTip DSN：`5efdb03ca3c64272afe3c696625e1d9d@92f302f6-af04-41e6-a1ac-a7132ee15f57.cn-glitchtip.com/26604`，实例存活、注册关闭

## 公开情报（有用）

- `github.com/iDestro/efan-linux` —— 完整 API/加密链路说明（login 双 token、/v1/app、RSA+zlib、x365 协议）
- `github.com/hackeris/efanrev` —— APK 逆向流程 + efanadp SOCKS 适配器
- 协议：x365（VLESS-like + REALITY + xhttp + multipath）

## 源站探测的正确姿势（含教训）

```bash
# 历史 DNS（webiplookup 免费页）拿到非 CF IP 后，必须用 --resolve 走代理验证
curl -s -k -x 127.0.0.1:7890 --resolve "api.efanyunapi.com:443:<IP>" https://api.efanyunapi.com/v1/app/config
```

**教训**：
- SOCKS5 握手成功 ≠ 端口开放。mihomo 对不可达目标也返回 `rep=0x00`，必须发真实协议载荷（Redis `PING`、ES GET、MySQL 握手、PG SSLRequest）才算数。
- 每次扫描**必须带对照组**（`192.0.2.1` 必死、真实主机必活），否则会把整段 IP 记成全端口开放。
- 白标 CF 边缘返回 `Server: cloudflare` + `CF-RAY: -`，看着像源站其实是代理。

## 下一步（有套餐号后）

1. `POST /v1/login` 拿 `my_services[].access_token`
2. `GET /v1/app?flag=wassvpn` 拿 subscribe_token/whm_hosting_id
3. 拼订阅 URL 验证可用性
4. 用该 access_token 试 `/v1/app` 是否只按 token 查 service（不校验 user）→ 若只按 token，则 access_token 泄露即横向
5. 测 `/v1/user/services/{uuid}/{reset-key,early-reset}` 的归属校验（reset-key 可能返回新 subscribe_token）
