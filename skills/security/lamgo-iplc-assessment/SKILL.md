---
name: lamgo-iplc-assessment
description: Use when target is lamgo.io / IPLC.APP airport.
version: 1.0.0
author: yufeng
license: internal
metadata:
  hermes:
    tags: [pentest, whmcs, airport, iplc, lamgo, serverstatus, invite-code]
    related_skills: [whmcs-assessment, airport-panel-attack-playbook, recon-playbook]
---

# lamgo.io / IPLC.APP 评估（2026-12-09 实测基线）

> 只读/非破坏测绘归档。真实域名保留便于 kickoff 匹配。目标：WHMCS 计费站 + 外挂邀请码/监控应用。

## When to Use
- 目标域名 `lamgo.io` / `IPLC.APP` / `IPLC.VIP` / `iplc.app` / `iplc.plus` / `card.lamgo.io`。
- 形态命中：WHMCS 计费站 + 外挂邀请码/监控应用（非 v2board 桥接）。

## 一、指纹基线（已确认）
- `lamgo.io` = **WHMCS 7.10.2**，自定义 **elyp** 主题（`/templates/elyp/`），`Server: nginx`，直连**无 CF**，`Set-Cookie: WHMCSy551iLvnhYt7=`。`/assets/js/whmcs.js` Last-Modified 2020-05-21。
- 6 A 记录轮询同一站（同 body/title/cert）：`82.139.242.195 36.255.220.26 68.166.252.72 140.235.10.72 199.15.79.112 154.23.244.70`；LE 证书 CN=lamgo.io（SAN 仅 lamgo.io）。
- 有效路径：`/clientarea.php`(登录/用户中心) `/register.php` `/cart.php` `/dologin.php`(登录POST) `/pwreset.php` `/index.php/store`。`/login`、`/index.php/login` 是 nginx 404。
- pid 11、12 有效产品：`/cart.php?a=add&pid=11|12` → 302 `cart.php?a=confproduct&i=0`。

## 二、没有 app API（别浪费时间找 /v1）
- `/user/`、`/v1/whmcs-user`、`/api/v1/guest/comm/config`、`/v1/*`、`/client/subscribe`、`/portal` → 全 **404 nginx**。
- `/modules/servers/v2board|sspanel|xboard/` 全 404（与对照 zzq1x9 同型）→ 非 v2board 桥接站。
- `api.lamgo.io / api.iplc.app/.vip/.plus / user/api/portal/sub/admin/app.lamgo.io` → DNS **NXDOMAIN**。
- `/v1/clients/`、`/v1/clients/1`、`/v1/admin/*` → 404（本站无“裸奔客户库”，无未授权 PII）。

## 三、唯一应用桥：OAuth SSO 消费端
- `GET /oauth/singlesignon.php` → **401** `WWW-Authenticate: Bearer realm="Service"` body `{}`；带任意 `?access_token=` → 401 `invalid_token`。
- = OAuth2 资源服务器式端点（外部 app 持 access_token 换 WHMCS 会话）。**但发 token 的后端基址未定位**（`/oauth/token|authorize|userinfo|.well-known` 全 404）。→ 要拿 app token 需先找到移动 App 内置的真实域名（未解）。

## 四、认证面
- **注册=邀请码制，非开放**：`register.php` 正文“要注册账户，请购买我们的产品”，无自助表单。邀请码在 **`card.lamgo.io`**：支付宝 **¥1.00**，`POST {csrf,email,pay_type=alipay}`，码与邮箱绑定 24h 单次；该应用自带 `/admin/login.php`（`POST {csrf,username,password}`，未爆破）。`register.php?invite=` 不接参数（码→注册落点未打通）。
- **登录无验证码、无限速**：`POST /dologin.php {token,username,password,rememberme}`，`recaptchaSiteKey=""`；3 次错误(假邮箱)均 302 `?incorrect=true`、~0.7-1.0s、无 429/锁定。失败提示统一，枚举 oracle 未确证（需真实存在账号对照，勿用真实客户邮箱）。
- **找回有图形验证码**：`/pwreset.php` 表单含 `<input name="code" maxlength="5">`（5 位图形）→ 找回口枚举被门挡。

## 五、基础设施外挂面（本目标重点）
- top-1000 仅 80/443 直出（+部分邮件端口 filtered、82.139.242.195 上 53）。
- **140.235.10.72:8080 = 公开“云监控” ServerStatus（cppla/ServerStatus 中文版 v2.0.0）**：`/` 云监控页面；`/api/health` → 200 泄露 `configPath:/app/config/config.json`、`pid`、`uptime`、`agent.address:35601`；`/api/config`、`/api/servers`、`/api/monitors` → 401 `invalid or missing admin token`（读节点/流量需 Bearer admin token，UI token 存 localStorage.serverstatusAdminToken）。**不爆破 token**。
- 同 IP **1080/tcp = SOCKS5 需认证**（握手回 `05 ff`，no-auth 被拒，非开放代理）；**35601/tcp** = agent 上报端口(可 connect 非 HTTP)。
- **82.139.242.195:53 = DNS** 但拒绝任意查询（version.bind reset，非开放解析）。

## 六、子域/兄弟域
- lamgo.io 唯一子域 **card.lamgo.io**（CF 104.21.52.196）；其余字典爆破全 NXDOMAIN。
- 别名/门户：`iplc.app`(服务入口,链接→lamgo.io/clientarea & iplc.plus)、`iplc.plus`/`iplc.vip`/`go.iplc.plus` → 301 lamgo.io。
- 候选兄弟/他主体：`iplc.com`（CF challenge，cert SAN 含 office/sales/feedback.iplc.com）、`lamgo.com`（AWS Global Accelerator 停放 /lander）、`lamgo.net`（CF 522）、`eziplc.com`(EzIPLC 云服务器)、`geckoiplc.org`(FreeGecko)。归属均未证实。

## 八、card.lamgo.io 发卡微应用（2026-12-09 深挖，只读）
- 栈：CF 前置（`Server: cloudflare`）+ 独立 PHP 主机（**不在** lamgo 6 源站 IP，那 6 台对 card Host 返 404）。PHP≥7.0 推断（CF 隐藏精确版本，无 phpinfo/X-Powered-By）。应用本身**无 WAF**（无 403 拦截页）。
- **源码泄露（确认）**：`GET /index.php.bak`(3859B)、`/notify.php.bak`(2516B) 以 `application/octet-stream` 原样下载（`.bak` 未映射 PHP→当静态吐）。**无密钥/DB 口令**（配置由 `cfg()` 运行时读 DB）。`result.php.bak`/`admin/*.bak`/`.git/.env/composer/www.zip/config.php*` 全 404；`app/` 在 webroot 外不可读。
- 表 `orders`：order_no,email,amount,pay_type,status,client_ip,view_token(存 sha256),gateway_trade_no,pay_url,qrcode,urlscheme,code_cipher,code_iv,paid_at。
- 端点：`/`(GET购买表单/POST下单+csrf+限频3/h/IP) → 302 /result.php?t=<48hex view>`；`/result.php`(只认 view_token，篡改即404，**无 IDOR**)；`/notify.php`(验签回调)；`/admin/{login,index,codes,settings,logout}.php`（除 login 外全 302→login，**无未授权后台页**）。`/api/`→403(空目录)。
- 业务逻辑：价格=服务端 `cfg('product_price')`，**客户端不可篡改**；邀请码仅支付后结果页显示（AES 存 code_cipher / sha256 存 code_hash），未付不显示、无列表接口、**不可枚举**。
- `notify.php`：`!$key || !hash_equals(epay_sign(data,key),strtolower(sign))` → 403；+pid 校验 +`money`number_format严格相等 +幂等事务。**fail-closed（非只判非空）**，6 组负向全 403。
- 结果页上游二维码域本轮为 `sqsqsq.fhezyk.com/index/zfb/zfbpay`（第三方，超范围）。限频 `client_ip()` 实现未泄露（REMOTE_ADDR vs CF-Connecting-IP 未定→限频是否可 XFF 绕过为候选/未测）。
- 产物：`/root/apks/batch/hunt/lamgo/card/{findings.md,raw/}`；脚本 raw/probe1..7.py 可复跑。

## 六点五、主题/模块/LFI 深度结论（2026-12-09 追加，带证据）
- **绝对根路径 = `/www/wwwroot/whmcs/`** [确认]。来源: `GET /modules/servers/cpanel/hooks.php`（及 plesk、addons/mailchimp/hooks.php）→ `Fatal error: Call to undefined function add_hook() in /www/wwwroot/whmcs/modules/servers/cpanel/hooks.php:0`。
- **elyp 主题=标准 WHMCS 移植，无利用点** [确认]。`.tpl` 全可直读（`application/octet-stream`）：主主题 19 个（header/footer/login/homepage/clientarea*/viewinvoice/pwreset/knowledgebase/downloads/contact + includes/{head,pageheader,alert,verifyemail,linkedaccounts,sidebar}.tpl + elyp/includes/whmcs-header.tpl）；第二套订单模板 `/templates/orderforms/elyp_cart/`（products/configureproduct/viewcart/checkout/domainoptions/domainregister/common）。全量扫描 **零硬编码 api key/支付密钥/notify_url/iframe**；外部域仅 maxcdn、gravatar。`{}/templates/elyp/index.php` 与 `orderforms/elyp_cart/index.php` 仅 302→../../index.php 空壳。
- **服务器模块全为官方内置** [确认]：仅 `cpanel/directadmin/plesk/interworx/whmsonic/tcadmin`（对照组 zzq1x9zz→404）。**27 个机场候选名(iplc/lamgo/airport/v2board/xboard/sspanel/v2ray/xray/clash/trojan/solusvm/virtualizor/pterodactyl…) 全 404** → 无自研模块、无可读订阅 client.tpl。产品 pid 11/12=IPLC 专线（¥488/688/1176），派发走通用 WHMCS（clientareaproductdetails.tpl 里 subscription/uuid/clash=0，serverdata=24、customfield=5）。
- **未认证 LFI/穿越=负** [确认]。WAF 对所有 `../` 一律 403(304B)；`templatefile/language/theme` 参数被忽略(回基线页)；`php://filter` 不被 include；`rp=/etc/passwd`→404；`dl.php?type=d|a` 需登录(回登录页)。`/includes/api.php`→403 `Invalid IP <真实REMOTE_ADDR>`(两次回显不同真实IP，XFF无效)。已对 2021-02-26 通用文件读取面全测负。
- **PHPMailer 6.0.7**（`/vendor/phpmailer/phpmailer/VERSION` 可读）→ CVE-2016-10033/CVE-2020-36326 不适用。`/vendor/` 403、`composer/installed.json` 404（vendor 不可枚举）。
- **2021-02-26 文件访问补丁已逆向**：本站 7.10.2 未打，但补丁只改 `vendor/whmcs/whmcs-foundation/lib/File/Storage.php` 一处——`createFilesystem()` 外包 try/catch（StorageException+logActivity），**无任何路径穿越守卫**（8.12.1 仍无）→ 错误处理修复，**不是任意文件读取**。活体佐证：`/configuration.php`→200/0B（执行不吐源码）、`/vendor/.../Storage.php`→0B、`/includes/thumbnail.php`→1×1 空白 GIF、`/includes/api/getticketattachment.php` 直访问→`Fatal error: Class 'App' not found in /www/wwwroot/whmcs/...`（仅泄绝对路径）。→ 此路拖不了库。详见 `whmcs-assessment/references/security-patch-reversing.md`。

## 九、认证客户区再评估（2026-12-09，给入有效 WHMCS cookie）
- 有效客户 cookie `WHMCSy551iLvnhYt7` 可直接进客户区（无需登录）。账号示例 李明/beipiaodeyu@163.com，服务 6825/11155(逾期暂停)、30670(在用 IPLC内网专线-Silver ¥488)。
- **`mysub.cc` = 同一个 WHMCS 实例**（根页面 elyp 主题 + 同 `WHMCSy551iLvnhYt7` cookie）。
- **CVE-2026-29204 clientarea addonId IDOR（CVSS9.1，7.4.0–8.12 命中 7.10.2）本机不可利用**：站点不卖产品附加服务（cart 仅 pid11/12 无 configoption、`action=addons`→302 回首页、本账号 0 addon）；`productdetails&id=30670&modop=custom&addonId={1,100,5000}` 全部返回同尺寸 23199b（addonId 被忽略，camelCase 才走~16s慢路径仍无数据）；`productdetails&id=<非本人>`(含 modop=custom) 全 302→products（归属校验在）。→ 无 addon 记录可枚举，拖不了他人。
- 已确认为 9.x-only、不中 7.10.2：CVE-2026-82981(未认证购物车SQLi，9.0.0<9.0.10/9.1.0<9.1.2)、CVE-2026-67399(未认证RCE，8/9.x)。别在 7.10.2 上硬套。
- **viewinvoice / contacts IDOR 均负**：非本人 `viewinvoice.php?id=N`→通用~11.2KB未找到页(本人真实16.6KB)；`action=contacts&contactid=N`→302。`/includes/api.php`→403 `Invalid IP <真实出口>`(IP白名单，XFF无效)；`/feeds/*` 仅 domainpricing 公开。
- **订阅中台真身 `mysub.cc`**（同 WHMCS），端点 `GET /subscribe/{service_id}/{token}/{proto}/`。token 配对全 proto 生效（错id→product not found / 错token→verification failed / 对→YAML）。**无订阅 IDOR/令牌绕过**。
- **唯一真实泄露：三态存在性 oracle**——错误消息区分“该 service_id 有无有效订阅”；抽样 30655–30704(50连续) 命中 14 个(28%)。可枚举全量活跃订阅 service_id 客户群（拿不到 token/PII）。
- **自研模块 `legendsock` 不是只有 stub**（前结论已推翻）：`legendsock.php`→"Hey, bitches!" 是防探测 stub，但前端模板 `templates/mxime/assets/javascripts/main.js` 暴露完整 AJAX 路由 `POST index.php?m=mxime&action={getNodes,createSubscribe,resetSubscribe,changePasswd,changeProtocol,trafficNotice,getTrafficNotice,setupGuideComplete}`（body `{pid}`，无 CSRF，带 `X-Requested-With`）。`getNodes pid=<本人服务>`→`{"status":"success","data":"anytls://wenming751@cnx1..."}`（含节点凭证，19KB）；他人 pid/无 cookie/无订阅服务→`The product was not found ... belongs to you`（**归属校验在**）。写入类 action 同样校验（本人 30670 可过、他人 30671→belongs to you）；`changeProtocol.gid`/`setupGuideComplete` 会触发裸 SQL 报错并**回显 DB 名 `lciplc` 及原始 SQL**（潜在注入，但目标表 `mod_mxime_setupguide` 不存在→不可利用）。
- 结论：7.10.2 拖不到全量用户库；能拖库的 CVE 是 8/9.x，7.x 唯一命中(29204)需 addon 而本站无。产物 `/root/apks/batch/hunt/lamgo/session_2026-12-09_clientarea.md`。

## 七、坑
- 别一上来按 whmcs-assessment §8.5(`api.<品牌>.com` + `/v1/login→sso-login`) 找客户库——本站**没有** `/v1` 面，会空跑。
- `/resources/sql/install/tblconfiguration.data.sql` → 200 32352B，内容是 WHMCS 默认配置（无密钥），别当泄露卖点；`/.git/config`、`/.env` → 403（宝塔式，存在但不可读）。
- `lamgo.com`/`api.lamgo.com` 是停放域（AWS GA，TLS unrecognized name），不是品牌 API，别深究。

## 十、第二轮深挖（枚举/IDOR 全负，收口 2026-12-09）
- **addonId IDOR 实锤负**：`clientarea.php?action=productdetails&id=30670&modop=custom&addonId=N`，`N=0`→742729B 正常页，`N=1..24`→**全部同一 23199B 空壳**（addonId≥1 走 addon 分支但无实例），附加服务 tab 仅“修改密码”、cart 仅 pid11/12 → 站点 0 addon，CVE-2026-29204 不可利用。注意参数是 camelCase `addonId`，小写 `addonid` 会被忽略。
- **订阅 token 枚举不可行**：`/subscribe/{id}/{token}/{proto}/` 只认精确 10 位 base62（前缀/扩位/大小写全 verification failed，无 oracle）；端点无限速（12 连发无 429）但 62^10 ≈ 8.4e17 不可枚举；尾随空格被 trim 仍匹配（MySQL PAD SPACE 味，纯信息级）。
- **UUID 枚举无面**：`/v1/login|whmcs-user|clients/`、`/api/v1/*` 全 404，`api.lamgo.io` NXDOMAIN；无 uuid→数据端点。
- **客户区自定义页 IDOR 全负**：`upgrade.php?type=configoptions|package&id=<外>`→302/`clientarea.php`；`index.php?m=renewal&action=renew&sid=<外>`→“查找不到您的产品”；`index.php?m=trafficToCredit&id=<外>`→回首页。
- **relay `/subscribe/` 非 SQLi**：id 为 intval 强转（`30655 OR 1=1#`→intval 30655→not found）；token/proto 单引号→500 但布尔 payload 亦 500（无数据/无延时）→属输入处理，非可利用。
- **其它信息级**：`dl.php?type=d&id=1`→规则文件泄内网 `150.158.45.103:55553`（仅 id=1，非 IDOR）；`/includes/api.php`→`Invalid IP <出口>`（REMOTE_ADDR 白名单，XFF 无效）。
- **总计**：客户层硬化，无已知路径拿客户库/PII/全量 token；能交付的仅 relay 存在性 oracle（枚举活跃订阅 service_id 客户群 ~28–32%）+ 本账号完整节点凭证 + 上述低危信息项。
