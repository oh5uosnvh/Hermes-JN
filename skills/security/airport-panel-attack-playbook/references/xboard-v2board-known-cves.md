# Xboard / V2Board 已知 CVE 与全站用户拉取口（动手前先查）

> 判"硬化/死路"之前，先按本清单把已知 CVE 和官理端接口各测一遍。以下为通用情报，具体站点需实测确认版本/开关，不得臆断命中。

## 1. CVE-2026-39912 —— 登录魔法链令牌泄露 → 任意账号接管(含管理员)
- 影响：V2Board 1.6.1–1.7.4、Xboard ≤0.1.9（Xboard 从 V2Board fork 继承同 bug）。
- 触发：`login_with_mail_link_enable` 开启时，`POST /api/v1/passport/auth/loginWithMailLink` body `{"email":"<已注册邮箱>"}`，**响应体直接回 magic link（含 token）**，而不是只发邮件。
- 利用两步：1) 从响应取 magic link 抠出 `token`；2) `GET /api/v1/passport/auth/token2Login?token=<token>` 换回 Bearer → 接管该邮箱账号，**邮箱是管理员则拿到 admin 全权限**。
- 前置：功能开 + 知道目标邮箱。返 404/fail：多为功能未开或路径/body 变体不对，**先确认开关再判死**（"已注册 vs 未注册邮箱"对照：响应不同=接口在，可当邮箱枚举 oracle；都 fail 多半功能关）。
- PoC 参考：GitHub `Chocapikk/CVE-2026-39912`。修复：MailLinkService 由 `return [true,$link]` 改 `return [true,true]`。
- 拿 admin 邮箱线索：公告/Telegram/`app_description`/常见 `admin@ root@ support@`、或先用本接口做已注册邮箱枚举。

## 2. Xboard 管理端 V2 Admin API（拿到 staff/admin token 后拉全站）
- 全站用户分页：`GET /api/v2/admin/user/fetch?current=1&pageSize=100`（支持 `filter`/`sort`，`filter[字段]=gt:值` 等运算符）。
- 全量导出：`GET /api/v2/admin/user/dumpCSV`（流式 CSV，适合整表拖）。
- 前缀是 **`/api/v2/admin/*`**，不是 `/api/v1`。若入口(如 EZ 网关)只注入 `api/v1` 且不归一化 `..`，则**打不到 api/v2**——需直连后端主机/别的能到 v2 的入口，或管理员 token 走对的网关。
- 其它常见 admin 路由：`/api/v2/admin/user/{fetch,dumpCSV,update,generate,ban,sendMail}`、`/api/v2/admin/{plan,order,server,stat,giftcard}/*`，拿 token 后按控制器名 fuzz。

## 3. 「未登录按 id 取用户」类未授权面（v2board PR#381 思路）
- 模式：早期/白标 fork 存在**未鉴权端点按 id 直接回用户对象**（email/uuid/token）。若命中可按 id 连续枚举 = 全站。
- 测法：对 `user`/`passport`/`staff` 下形如 `getUserInfoById?id=`、`user/info?id=`、`fetch?id=` 的端点，**不带 Authorization** 打 1..N，看是否回他人 `email`/`token`/`uuid`（回本人/401 才排除；回别人=确认）。现代 Xboard 多为会话绑定返回本人，别据单次误判。

## 4. 判版本 / 判开关
- 版本常谎报/隐藏：看 `guest/comm/config` 的 `app_description`、前端 bundle、响应头，别只信 `/version`。
- 开关类特性从 `guest/comm/config` 字段读：`is_email_verify`、`is_captcha`、`captcha_type`、`turnstile_site_key`、`recaptcha_site_key`。开关关着的洞先别判"不存在"，记录条件。
