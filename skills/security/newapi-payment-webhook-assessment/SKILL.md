---
name: newapi-payment-webhook-assessment
description: "Use when 目标是 NewAPI/one-api 站，查充值回调伪造。"
version: 1.0.0
platforms: [linux]
tier: practical
---

# NewAPI 支付回调 / 未授权面评估

NewAPI(QuantumNous/new-api, 版本串 `v1.0.0-rc.xx.NNNN`) 的充值面：先判 **哪个 webhook 是 enabled**，再判签名是否可绕。
实测样本：`api.gemai.cc`（哈基米API站，rc.19.3520，￥计价，main-site `gemai.huchan.cn`）。

## 1) 30 秒摸清（全部未授权）

```bash
curl -s https://api.gemai.cc/api/status | python3 -m json.tool | grep -E 'version|price|quota_per_unit|stripe_unit_price|email_verification|turnstile|checkin|server_address|setup'
```
`/api/status` 是金矿：泄露 turnstile 开关、价格、`stripe_unit_price`、server_address（回调落地域名）。

端点探活（状态码即判据）：

| 端点 | disabled 时 | enabled+验签失败时 |
|---|---|---|
| `POST /api/stripe/webhook` | **403 + 0 字节** | 400 + 文案 |
| `POST /api/creem/webhook`、`/api/waffo/webhook` | **403 + 0 字节** | 400/200 |
| `POST /api/waffo-pancake/webhook/{prod,test}` | **403 `webhook disabled`** | 400/200 |
| `GET/POST /api/user/epay/notify` | `200 "fail"`（**和验签失败一模一样**） | `200 "success"` |
| `GET/POST /api/subscription/epay/notify` | `200 "fail"` | `200 "success"` |
| `/api/subscription/epay/return` | `302 → .../wallet?pay=fail` | `302 → pay=success` |

## 2) enablement gate（rc.19 起，`controller/payment_webhook_availability.go`）

- Stripe/Creem/Waffo: `payment_compliance_confirmed` + 密钥三元组全非空，否则 403。
- **Epay 的 empty-key 通杀已经没了**：`isEpayTopUpEnabled()` 要求 `PayAddress/EpayId/EpayKey` 全非空 **且** `len(PayMethods)>0`。空 key ⇒ webhook disabled ⇒ 空 key 伪造**必 fail**。别照抄老 one-api 的“易支付空密钥通杀”。
- 例外：`/api/subscription/epay/{notify,return}` **没有** enable gate，只要求 `GetEpayClient()!=nil`。

## 3) 唯一可靠的在线 oracle：topup notify 的“先回 success 后查单”

`controller/topup.go:EpayNotify` 验签通过后**先写 `success`**，再去 `GetTopUpByTradeNo`，订单不存在只记日志。
所以：**sign 正确 + 随便一个不存在的 `out_trade_no` ⇒ 返回 `success`**。这就是判断“是否启用 + key 是否弱”的免费 oracle；`/api/subscription/epay/notify` 不行（它订单失败就 fail）。

签名算法（go-epay）：`md5(参数按 key 升序、剔除 sign/sign_type/空值、用 k=v& 拼接 + 商户key)`，不 urlencode。
已实测 29 条弱 key（123456 / epay / admin / gemai / 域名变体 / random32hex 负控）在 gemai **全 fail** ⇒ 别再花时间猜 key，直接读 root `/api/option/`。

## 4) 真实阻塞：注册邮箱白名单

`GET /api/verification?email=` 先域名白名单（`domainPart == domain` 精确匹配），再一道**站方自定义**本地规则（文案 `该邮箱地址不符合管理员配置的邮箱规则`，不在任何上游 tag 里）。
- 允许样本：`163.com`；拒绝：gmail/126/sina/mail.ru/yandex/foxmail/mailinator/maildrop；`qq.com` 过白名单但被本地规则拒。
- 拿不到账号 ⇒ **无法端到端验证加额**。如实标 BLOCKED，不要写成“安全”。
- 发信端限速严（`请等待 N 秒`，N 递增），枚举域名时每次间隔 ≥12s，别连发。

## 5) 顺手查的未授权面（gemai 实测）

- `/.git` `/.env` `/*.map` 全部返回 **3033 字节 index.html**（SPA catch-all）⇒ 假阳性，看 body 长度对 `/` 判。
- `/api/uptime/status` 泄露 80+ 内部渠道名（满血A/Kiro/Copilot…）、`/api/perf-metrics/summary` 泄露模型延迟成功率。
- `/api/log/*` 组 CORS 是 `ACAO:*` + `ACAC:true`（互斥，浏览器会拒 ⇒ 低危，别拔高）。
- 多 A 记录时先挑活的：`--resolve host:443:IP` 逐 IP 打，gemai 的 104.194.8.233 / 104.238.222.11 全是 nginx 502，只有 192.6.83.16 正常；不 pin 会在 502 上浪费一堆样本。

## 6) 陷阱

- 计时差分判 enablement **无效**：4000 参数大 body 打 notify 与 stripe，中位数差 <10ms，jitter 700–1400ms。
- 站点可能是**带本地补丁的 fork**（版本号带构建号、出现上游没有的文案）⇒ 源码结论只能 candidate，实测为准。
- 公告里的“补偿公钥”通常已打码（`sk-Plg...Nw9d`），别当成泄露去追。
