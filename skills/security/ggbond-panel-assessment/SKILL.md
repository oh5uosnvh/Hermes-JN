---
name: ggbond-panel-assessment
description: "Use when 目标跑 GG Bond 自研代理面板。"
version: 1.0.0
author: 御风
license: MIT
metadata:
  hermes:
    tags: [pentest, airport, ggbond, selfhosted, panel]
    related_skills: [xboard-airport-pentest, cloudflare-challenge-bypass]
---

# GG Bond 自研面板评估

## 指纹

- 首页标题 `GG Bond — 简洁 · 美观 · 高性能`，footer `基于 GPL-3.0 开源`（但 GitHub 搜不到源码，闭源分发）
- 前端 **React + TanStack Router + rolldown**，chunk 形如 `/assets/index-<hash>.js`、`/assets/boot-<hash>.js`
- localStorage key `gg-auth`（存 JWT）/ `gg-ui`（主题）
- **不是** v2board/Xboard：`/api/v1/guest/comm/config` 返 `{"code":"not_found","message":"route not found"}`（48 字节）

## API 面（实测）

```
GET  /api/v1/guest/config         200  公开配置（app_url/register_enabled/captcha/invite_force）
GET  /api/v1/guest/plans          200  套餐列表（含 transfer_enable/speed_limit/prices）
POST /api/v1/passport/email/send-code  400 需 captcha
POST /api/v1/passport/register    400 需 captcha（字段名 captcha，必须 string）
POST /api/v1/passport/login       400 需 email+password+captcha
POST /api/v1/passport/passkey/login/begin  200  WebAuthn challenge
GET  /api/v1/user/{orders,plans,tickets,invite,stats}  401 authentication required
GET  /api/v1/admin/{users,settings,nodes,plans,orders,tickets}  401
GET  /api/v1/node                403 invalid API-KEY（X-API-KEY 头）
GET  /api/v1/client/subscribe     403 forbidden
```

错误格式统一 `{"code":"...","message":"..."}`；未匹配路由 `{"code":"not_found","message":"route not found"}`（48B）。

## 关键点

- **登录/注册全部要 Turnstile**（`guest/config` 的 `captcha.provider=turnstile` + `site_key`）。字段名是 `captcha`，值必须是 Turnstile token 字符串；传 `true` 会回 `must be a string`，传空/`test` 回 `captcha verification failed`。
- **`invite_force: true`** → 注册必须邀请码。
- **`/api/v1/client/subscribe` 恒 403 forbidden**（42B），与 token 格式、UA、Referer 都无关 —— 可能绑定了订阅专用域或 IP 白名单。
- **`/api/v1/node` 用 `X-API-KEY`**（不是 Authorization），空/test/全 0 uuid 全 `invalid API-KEY`。
- 鉴权头一律 `Authorization: Bearer <JWT>`；`Bearer null`/`undefined`/空 → `invalid or expired token`，无 `null`/`undefined` 字符串绕过。
- 裸路径 `/api/v1/`、`/api/v1/user`、`/api/v1/admin` 全 404，说明是精确路由（非前缀中间件）。

## 附属资产（同族常见）

- `sub.<域>` → **车车的订阅转换** v1.0.23（Vue2 + jQuery），后端 `back.<域>` = **SubConverter-Extended**
  - `/sub?target=clash&url=<订阅URL>` 可用，但 `url` 只当订阅源解析，**不触发 SSRF**（传内网地址返回默认配置，与真实订阅返回体大小差 300B）
  - `/version` 是 SubConverter-Extended 的 Web UI（10KB）
- `s.<域>` → **Uptime Kuma**（`/api/entry-page` 返 `{"type":"entryPage","entryPage":"dashboard"}`）
  - 已初始化（`/api/setup` 返 SPA 而非 setup 表单）
  - `/api/badge/<id>/uptime` 未授权可读，但只显示 uptime 百分比，**不含监控名**
  - `/api/status-page/*` 全 404（没配公开状态页）
- `soga.<域>` → Vercel 部署（404 格式 `NOT_FOUNDsyd1::`）
- `links-resend.<域>` → Resend 邮件服务（400）

## 打法顺序

1. `GET /api/v1/guest/config` + `/guest/plans` —— 30 秒拿全部公开面（注册开关/邀请码要求/captcha 类型/套餐额度）
2. 判 captcha 类型：`turnstile` → **机房 IP 也能过**，别信「交互盾必死」（实测见下）
3. 若 `invite_force: true` → 需要委托人给邀请码，否则注册无门
4. 枚举 `/api/v1/{user,admin,node}/*` 确认鉴权统一（401/403 分型）
5. 同族子域用 certspotter（crt.sh 常 502）：`https://api.certspotter.com/v1/issuances?domain=<域>&include_subdomains=true&expand=dns_names`
6. passive DNS 查历史 IP（mnemonic.no），但这类站源站常在 AWS Global Accelerator 后面，历史 A 记录不一定是源站

## Turnstile 实测（推翻「机房 IP 必死」）

`b.vme50.live` 的 Turnstile 在 **AWS 机房 IP** 上**能过**：

- 环境：`xvfb-run` + DrissionPage + headful Chromium + `--disable-blink-features=AutomationControlled`
- 页面无 iframe（closed shadow DOM），从 `[name=cf-turnstile-response]` 的祖先链算坐标（`w 200-450, h 45-120` 那一层，点 `x+33, y+h/2`）
- **3 次点击 / 20-30 秒**拿到 730 字符 token
- 结论：**不是所有 Turnstile 都拦机房 IP**，先实测再下结论。技能 `cloudflare-challenge-bypass` 里「交互盾机房 IP 100% 过不去」只对部分站点成立。

**Turnstile token 一次性**：同一个 token 第二次提交立刻 `captcha verification failed`。要连续测多个值，每次都得重新过盾（20-30s/次）。

## 注册链的四个坑（实测）

```
[✓] Turnstile          机房IP + headful + 原生widget = 730字符token
[✓] captcha 字段名     就叫 captcha，值必须是 string（传 true → must be a string）
[✓] 邮箱白名单         不强制！mailinator.com / euploading.com 都能过 send-code 校验
[✗] 邮件投递           send-code 返 {"data":true} 但 mail.tm / mailinator 都收不到 → SMTP 没配或队列没跑
[✗] 邀请码             invite_force=true，且校验顺序在 email_code 之前
```

**校验顺序（关键）**：`register` 依次校验 `captcha → invite_code → email_code`。传假邀请码时返回 `{"errors":{"invite_code":["invalid invite code"]}}`，**不会**先报验证码错。所以没有邀请码时，连验证码那关都到不了。

**send-code 返 true 不等于发信**：两个临时邮箱（mail.tm / mailinator）等了 100 秒都没收到，但接口一直 `{"data":true}`。判定依据要换成「收件箱里真有信」，不能只看接口返回值。

## 完整 API 面（从前端 chunk 抽出，62 条）

```
GET  /api/v1/guest/config                 200
GET  /api/v1/guest/plans                  200
GET  /api/v1/guest/rulesets/catalog       200  规则集目录（ACL4SSR 等）
POST /api/v1/passport/email/send-code     400/200  captcha 后发码（但 SMTP 未配，收不到）
POST /api/v1/passport/register            400   captcha -> invite_code -> email_code
POST /api/v1/passport/login               400   captcha（格式校验在前）
POST /api/v1/passport/login/token         400/401 **不需 captcha**，只要 token 有效
POST /api/v1/passport/login/mfa           400   需 mfa_token + code
POST /api/v1/passport/forgot              400   **不需 captcha**，需 email_code + password
POST /api/v1/passport/passkey/login/begin 200   WebAuthn challenge
POST /api/v1/passport/passkey/login/finish
GET  /api/v1/user/me|stats|nodes|notices|plans|orders|tickets|invite|knowledge
     |rulesets/catalog|rule-profiles|payment-methods|security|telegram|traffic-logs
     |subscription|subscription/preview|subscription/age|subscription/access-log   全 401
POST /api/v1/user/{commission/transfer,commission/withdraw,coupons/check,invite/codes,
     logout,password,security/totp/*,security/passkeys/*,subscription/reset,
     subscription/rotate-token,orders,orders/{id}/cancel,orders/{id}/checkout,
     rule-profiles,telegram/bind-code,tickets/{id}/reply,tickets/{id}/close}   全 401
GET  /api/v1/node                        403  invalid API-KEY
GET  /api/v1/client/subscribe            403  forbidden（应用层，非 nginx）
```

抽 API 面的方法：`curl https://<域>/` 拿 `/assets/*.js` 列表 → 全下 → `grep -ohE 'R\.(get|post|put|delete|patch)\(\`[^\`]+\`' *.js | sort -u`。rolldown 打包会把所有路由集中到 `app-*.js` + `routes-*.js`。

## 已排除的攻击面（实测无效，别重复试）

| 手法 | 结果 |
|---|---|
| SQLi via email 字段 | `a'+@qq.com` 过格式校验但返回 `invalid email or password` → 参数化查询 |
| JWT alg:none / 弱密钥 | 63 个 token 全 401 |
| 参数类型混淆 | `["a@qq.com"]` → `must be a string`，无 500 |
| Host 头绕过订阅 403 | `Host: localhost/127.0.0.1/internal` → nginx 403（151B），有 vhost 白名单 |
| XFF/CF-Connecting-IP 伪造 | 403 不变 |
| API-KEY 弱口令（18 个） | 全 `invalid API-KEY` |
| SubConverter SSRF | `url=127.0.0.1` 返默认配置（15492B），`file:///etc/passwd` 返 `No nodes were found!` —— 盲 SSRF，无法回显 |
| SubConverter upload | `/upload` 等 5 路径全 404 |
| Uptime Kuma socket.io | 握手成功但立刻 `42["loginRequired"]` |
| `/api/v2`、`/graphql`、`/internal` | 全 SPA fallback（2118B） |

## forgot 验证码爆破的限速

`POST /api/v1/passport/forgot {email, email_code, password}` **不需 captcha**，但：
- 验证码 6 位（4 位试 20 个无命中）
- **限速 20 次 / 60 秒，维度是 IP**（换邮箱不换 IP 照样限）
- 100 万组合 ÷ 20/分钟 = 34 天单 IP；要打必须上代理池 + 多 IP 并发
- 验证码有效期未知（大概率 5-10 分钟），所以实际不可爆破

## 源站

`vme50.live` / `p-p.men` 全走 Cloudflare（NS `carter.ns.cloudflare.com`），邮件走 Cloudflare Email Routing（`amir.mx.cloudflare.net`），证书 `*.vme50.live` Let's Encrypt。passive DNS 历史 A 记录是 AWS Global Accelerator（13.248.x / 76.223.x），**不是源站**。无独立源站 IP 可打。

## 结论模板

标准 Web 面（无凭据）能拿到：公开配置、套餐列表、同族资产清单。拿不到 users 表，因为：
- 所有 `/user/*` `/admin/*` 需 Bearer JWT
- 注册要 Turnstile（机房 IP 必死）+ 邀请码
- 订阅接口 403，节点接口要 API-KEY

需要委托人提供：**邀请码** 或 **一个普通用户账号**，才能测越权面（`/user/orders`、`/user/tickets` 的 IDOR）。

## 实测记录

- 2026-12-04 `b.p-p.men` / `b.vme50.live`（DH车车一号）：Pro Max 1500GB ¥1070/年，register_enabled=true + invite_force=true + turnstile，`s.vme50.live` Uptime Kuma（badge 1-17 有监控项），`sub.vme50.live` 订阅转换 + `back.vme50.live` SubConverter-Extended，`soga.vme50.live` Vercel，`links-resend.vme50.live` Resend。同族 `p-p.men` 有 b/sub/s/back 四个子域，均 CF。
