# Cap 验证码 & 自定义 v3 白标面板 侦察打法

> 适用：目标 SPA 前壳、API 不是标准 `/api/v1`、登录/注册/找回都卡验证码；`/guest/comm/config` 里 `captcha_enabled=true` 且 `captcha_endpoint` 指向 `/cap`、`captcha_site_key` 是一串 hex。仅限授权测试。

## 1. 先找真实的 API base（不在 /api/v1）
- 抓首页 HTML 的 `<script src>` 全部 JS chunk，在里面搜 `https?://[^'" ]+/api` 常量——v2board 魔改/白标常写死 `var f='https://<域>/api/v3'`（不在 config.js）。
- **端点要通读全部 chunk**（懒加载 chunk 里才有 dashboard/订阅/节点生成路由），别只看首屏。常见：`/guest/comm/config`、`/guest/plan/fetch`、`/auth/login`、`/auth/refresh-token`、`/passport/auth/{register,forget,resetPassword,loginWithVerifyCode,sendLoginVerifyCode}`、`/user/{info,plan/fetch,comm/config}`。
- 未授权面通常只有 `/guest/*`；`/user/*`、`/client/*` 需 Bearer。`/passport/auth/login` 在自定义版常 404，登录走 `/auth/login`（POST）。
- **受保护懒加载 chunk 常只靠可伪造的客户端 cookie 门控**：dashboard 等 chunk 匿名请求返 404，但带上站点自己(set-cookie 里下发)的客户端 cookie(如 `_s=1`)即返 200——说明门禁在前端 cookie 而非服务端鉴权。直接带该 cookie 把受保护 chunk 全下载，按 Vite `import` 递归，即可还原**完整登录后 API 表(46+ 端点)与逐字请求体字段**，不必真登录。这是拿隐藏订阅/管理/越权端点最快的侦察步；拿到端点表后再用低权 token 逐个实测 IDOR/批量赋值(见第 4 节)。

## 2. Cap 验证码识别（tiagozip/cap, trycap.dev）
- `/cap` 根是 Cap 的**管理登录页**（admin_key 密码，内联 JS 有 loginUrl），**不是** widget。
- 多租户按 siteKey 挂载：`POST https://<host>/cap/<siteKey>/challenge {}` → 200 `{token(JWT), format:2, challenges:[...], expires}`；`POST /cap/<siteKey>/redeem {token, solutions:[...]}` → redeem token。`POST /cap/challenge`（不带 siteKey）= 500，别在这上面耗。
- redeem token 就是登录/注册的 `captcha_token` 字段值。

## 3. format2 求解
- `challenges[].protocol` 两种：
  - `rsw`：payload `{N(hex), x(hex), t}` → 解 = `x^(2^t) mod N`（幂模；Python `pow(x, 1<<t, N)`，t~1e5 秒级可算，实测 1.6s）。
  - `instrumentation`：payload `{blob: base64}`，但 blob **不是裸 wasm**（魔数非 `\x00asm`，是混淆/加密的），只认 Cap 官方客户端解。
- 实测：只交 rsw solution → redeem 报 `403 Invalid solution` / `400 Invalid solutions`；instrumentation 必须给正确 proof。
- **正解（已实测，全离线 Node，无需浏览器）**：instrumentation 的 `blob` 是 **deflateRaw 压缩的混淆 JS**（`zlib.inflateRawSync` 解开，不是裸 wasm）。解压后是纯算术：脚本算 4 个整数 state 并 `post {i,state,ts}`，`i` 来自 `_T[<idx>]`、idx 从 `nonce:\s*_?\w*?\[(\d+)\]` 正则取，只依赖 `navigator.userAgent` 真假。把该算术函数放进 Node（垫最小 DOM shim：document.createElement/body、Elem.children/parentNode/style/innerText/appendChild/removeChild、navigator.userAgent 真值）跑出 state；solution = `{ instr: { i, state, ts:Date.now() } }`，与 rsw solution **按 challenges 顺序放进同一数组**提交 redeem。完整可复算脚本见独立技能 `cap-format2-offline-solve`(scripts/kitty_flow.js)。官方 `@cap.js/widget` 也含 wasm 解码但依赖浏览器全局(navigator/Worker)，node 直跑报错——puppeteer 仅作兜底，别一上来就走浏览器。
- 拿到 captcha_token 后：`POST /api/v3/auth/login {email,password,captcha_token}`；注册 `POST /api/v3/passport/auth/register {email,password,invite_code,captcha_token}`。
- 备选：Cap 管理页 `/cap` 默认/弱 admin_key、challenge 重放、require 开关缺陷。

## 4. 纪律（关键）
- 登录/注册强 captcha **不等于“打不到”**。按上面先解；解不动就找操作者给一个账号（真人过码一两秒），或派副手并行解。**别只发两条请求返 422/空白页就宣布失败**——那是没解，不是没洞。
- 无头浏览器对这类站常被吐空白页（反 headless），优先 node/puppeteer 带真实内核，而非默认无头。
- 拿到账号后从内部打：`/user/*` IDOR、整数 token 类型混淆、找订阅/节点生成端点。**但别假定这些成立**——先从报错定后端语言：`Failed to deserialize the JSON body into the target type: missing field \`x\`` = **Rust serde(Actix/Axum)**，非 Laravel/PHP，**PDO `WHERE token=<int>` 整数类型混淆、auth_data 注入都不适用**。这类自定义 Rust v3 面板实测常见：`/user/info?id|user_id|email` **会话绑定**（全返本人=IDOR 不成立）；**没有** `/client/subscribe` 式未授权整数订阅口（订阅/uuid 类路径多数直接 404）；JWT 为 HS256（先试弱密钥，强密钥则改造成本高）；`admin/staff` 路由 404（数据层锁在管理端）；订阅链要套餐付费激活后才出。结论：**有登录态 ≠ 能拿全站**——快速验证会话绑定+端点存在性即可，别在裸号上长时间盲试；要么拿 admin/DB，要么转业务逻辑（`order/save {plan_id,period}` 建单→`checkout {trade_no,method}` 测金额篡改/0元购）才有意义。
