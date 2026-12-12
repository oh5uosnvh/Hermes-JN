# Xboard/V2board MGate 支付回调伪造 + 开号/交付

> 授权评估用。示例一律 <host>/<panel> 脱敏，不落真实机场名/域名/凭据。

## 漏洞与版本分界
- MGate 插件 `mgate_app_secret` 为空时，服务端用空密钥做 MD5 验签；且旧码不校验 `configuredMethod` → 用 **EPay 支付记录 uuid** 伪装成 MGate 回调即可把订单置 paid / 余额入账。
- 修复 commit `322193c`（cedar2025/Xboard）。**判定：目标构建日期 < 2026-10-22 有洞；≥ 2026-10-22 已修。**
- 版本读取：首页 `window.settings` 里 `version: '<YYYYMMDD>-<hash>'`（键常无引号、值常单引号）。正则 `version['\"]?\s*[:=]\s*['\"]?(\d{8})-[0-9a-fA-F]+`（只认双引号会漏读→误判 version=None）。

## 注册门槛分流（先 GET /api/v1/guest/comm/config）
`data.{is_email_verify, is_captcha, captcha_type, is_invite_force, email_whitelist_suffix}`
- emv=0 且 is_captcha=false → 直接 `POST /api/v1/passport/auth/register {email,password}`
- emv=1 且无 captcha 且无 invite → 邮箱码注册（走接码池，见下）
- is_captcha / is_invite_force / email_whitelist_suffix 不含可用邮箱域 → 本路不通，**登记名单待人工开号**（有机器人验证/邀请码的也一律登记，用户会自己开号）。
- 坑：`emv=0` flag 不可靠，很多 emv=0 实际仍被邮箱码/邀请/图形/关注册拦；以注册返回为准，别信 flag。

## 接码（邮箱验证码）流程
- 接码面板 API（后台类）：`POST /login {u,p}`→cookie；`GET /api/pool`→`{emails}`；`GET /api/inbox?email=`→`{messages:[{date,from,subject,code}]}`；`GET /api/code?email=` 兜底取最新码；`GET /api/select?email=` 标记。
- 步骤：取一个**未用过**且域名在白名单内的邮箱 → `POST /api/v1/passport/comm/sendEmailVerify {email}` → 等 ~10s → 从 inbox 取**该站最新**验证码（按收件时间/发件域匹配，别拿历史促销码）→ `POST /api/v1/passport/auth/register {email,password,email_code}`。
- 失败处理：`邮箱已被使用`=该邮箱已注册→换新邮箱；同 IP 连发触发`注册频率`/人机→换出口或按间隔冷却。

## 购买 + 伪造主链
1. `POST /api/v1/passport/auth/login {email,password}` → `data.auth_data`（或 token）。之后 `Authorization: <auth_data>`（实测**无需 Bearer 前缀**）。
2. `GET /api/v1/guest/plan/fetch` → 选 plan_id + period。period 键名即价格字段名：`month_price/quarter_price/half_year_price/year_price/two_year_price/three_year_price/onetime_price`（价单位=分）。
3. `POST /api/v1/user/order/save {plan_id, period}` → `data.trade_no`。
4. `GET /api/v1/user/order/getPaymentMethod` → 选 `payment=EPay` 的 id（**无 EPay=网关不符，不可伪造，绝不回退其他网关**）。
5. `POST /api/v1/user/order/checkout {trade_no, method:<epay_id>}` → `data`=支付URL；解析 `/notify/EPay/<uuid>?money=<金额>` 取 uuid + money。
6. `POST /api/v1/guest/payment/notify/MGate/<uuid>`（表单）：`out_trade_no=<trade_no>&trade_no=<随机>&money=<money>&trade_status=TRADE_SUCCESS&sign=<sig>`，`sig = md5(urlencode(sorted(params)) + "")`（空密钥）。
- **三态判据**：`200` 且 body 含 `success`=成功；`422 verify error`=已修复；`500 fail`=网关非 MGate / 记录不存在（不可伪造）。
- **时长叠加**：同套餐重复「建单+支付」即续期叠加。所以「买够 N 年」=若该套餐无 two/three_year 档，就 `year_price` 买 N 次（季付×8≈2年、月付×24≈2年）。
- 验证：`GET /api/v1/user/info` → `expired_at`、`transfer_enable`；**`u/d`(已用) 与 `subscribe_url` 在 `GET /api/v1/user/getSubscribe`（info 里没有 u/d，别从 info 取）**。

## PayAsYouGo 按量计费充值变体（自研/payg 插件站）
- `POST /api/v1/user/payg/recharge {amount:"<X.00>", payment_id:<epay_id>}` → `data.trade_no`
- `POST /api/v1/user/payg/checkout {trade_no}` → 支付URL（取 uuid/money）→ 同法伪造 MGate 回调
- 复核：`GET /api/v1/user/payg/overview` → `balance` 入账（充值前/后比对 DELTA）。

## 开号/交付约定（用户硬要求）
- 一号一节点/一号一套餐，绝不混装；同套餐重复购买=续期叠加（仍是本人一号续费）。
- 账号：邮箱=随机字母数字、无符号；密码=像真人 10–14 位（拼音名+月日/有寓意数字），**绝不能等于或由邮箱派生**；禁用测试口令。
- 交付 TXT：每站 `机场名称:网址` 起，每号一行 `邮箱:密码｜套餐｜流量:已用X.XXGB/YGB｜到期YYYY-MM-DD｜订阅:url`；站点间空 3 行。
- 批量间隔=**同站号与号之间**（跨站不等）；未指定按 5min 默认并说明。

## 批量排产器（可续跑）
- 后台 order-runner：读 `results.jsonl` 统计每站已完成账号数 → 对每站 `range(done+1..n)`；同站第 2 个号起先 `sleep(间隔)` 再开；每号：接码注册→买 `times` 次+伪造→verify→append 结果→重写交付TXT。
- 接码取邮箱要全局 mark-used 防复用；白名单站按 allowed 域选邮箱；`persist_on_release` 后台 + notify；日志/结果/交付表三文件分开，边跑边更新交付表。
