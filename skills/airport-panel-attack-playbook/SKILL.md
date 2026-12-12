---
name: airport-panel-attack-playbook
description: Use when 机场/代理面板批量拿订阅或WHMCS支付回调。
version: 1.0.0
author: yufeng
license: internal
metadata:
  hermes:
    tags: [airport, v2board, xboard, whmcs, subscription, payment-callback, idor, type-juggling]
    related_skills: [airport-mass-harvest, v2board-staff-auth-bypass, whmcs-assessment, ez-encrypt-middleware-bypass, whmcs-alipay-callback-bypass]
---

# 机场/代理面板 & WHMCS 计费站 授权打法手册

> 仅限书面授权的渗透/红队/自有资产复核。所有域名/站名/数据用代号，不落真实值。限速抽样、可回滚、不外泄真实用户数据/哈希/uuid/订阅链接、不发起真实资金。

## When to Use
- 目标跑 V2board / Xboard / 自研白标代理面板，要拿订阅/用户/节点。
- 目标跑 WHMCS 计费站，要测支付回调/越权/业务逻辑。
- 需要对一批面板做"识别血统→选打法→批量收割"。

## 判定证据与误报控制（先读）
- 结论以"原始请求→响应/对照实验"为据；本技能为方法论，实测证据单独留档。
- 避免绝对化：403/109、404、"反代藏源"等均为"通常/需对照验证后再定性"。
- 四态：观测/候选/确认/未测；勿把候选写成确认。

## 一、先判血统（再选打法）
- `GET /api/v1/guest/comm/config` 200 JSON → v2board/Xboard(Laravel)。看 `version`（可能谎报）。
- 前端 SPA 且 `/api/*` 全返 index.html → API 在别域：读 `/config.json` 的 `api_base`、扒前端 JS。
- 响应头 `Server: Netlify/Vercel` + `Via: Caddy` → 前端 SaaS 静态，真源被反代隐藏。
- `X-IV`/`EZ_CONFIG`/`API_MIDDLEWARE_KEY` → EZ 加密网关（只加密请求路径，AES-CBC 双重 base64，见 ez-encrypt-middleware-bypass 技能）。
- WHMCS：`set-cookie: WHMCSxxx=`/`server_session_xxx`；`/assets/js/whmcs.js` 的 `last-modified` 作版本锚点；发票页 `<select name="gateway">` 看网关。

## 二、技法① auth_data 注入（旧 V2board 拿全表）
- 探：`/api/v1/staff/user/getUserInfoById?auth_data[is_staff]=1&id=1`；`/api/v1/user/info?auth_data[id]=1`。
- 命中：200 且 body 含 `"email"`/bcrypt。死路：403+109B `未登录`（Xboard Sanctum）、staff 404。

## 三、技法② 整数 token 枚举（/client/subscribe 拿订阅+流量）
- `POST /api/v1/client/subscribe` body `{"token":<整数>,"_method":"GET"}` 或 GET `?token=<整数>`。
- UA 决定返回：`Surfboard/2.2.0`→规则模板+`#!MANAGED-CONFIG <订阅URL>`；`clash.meta`→完整YAML+响应头 `Subscription-Userinfo`(upload/download/total/expire)。
- `403 token is error`→非整数语义(走③/④)；`200 len=0`→无套餐；`200+proxies`→命中。
- 技巧：出口轮换(单IP限速假阴性)；订阅网关常独立(直连502需走代理+clash.meta)。

## 四、技法③ Xboard/Sanctum 硬化识别（死路判定）
- auth_data 注入→403/109；整数token→token is error；admin/staff→404；.env/日志→404/502；loginWithMailLink→404。多为死路，转④/⑤或放弃黑盒。

## 五、技法④ 整数 token 类型混淆越权（重点）
- 原理：`User::where('token',<int>)` + token列VARCHAR + PDO按INT绑定 → MySQL隐式转数字 → `WHERE token=26` 命中"token十进制前缀=26"的用户；旧Laravel `getInputSource()` 先判 isJson 再看 method → `GET + Content-Type:application/json` 的 JSON body 能被 input('token') 读到；打 `/client/app/getConfig`（绕 /client/subscribe 整路径拦截）与 `/client/subscribe`。
- 探：`GET <api>/api/v1/client/app/getConfig`，Header `User-Agent: clash.meta`,`Content-Type: application/json`，body `{"token":<整数>}`。200+配置含 `password:<uuid>`=命中。同法打 `/client/subscribe` 得 `Subscription-Userinfo`(流量)。
- 拿全：uuid(password)、节点(proxies)、流量(SU头，仅subscribe-int可用的站)、档位(按total分≤50G/100G/200G/300G/500G/1T/>1T)。
- **防假阳性**：只认"有真uuid"的200、不同整数不同uuid；空壳站(任意整数同一份uuid=None)不算。
- 坑：新版Laravel对GET只读query→`token is null`(需非GET读body路由或intval cast点)；路由GET-only(PUT/PATCH→405,Allow:GET,HEAD)；CDN吞GET body。

## 六、技法⑤ 订阅生成器/节点资产测绘
- 从有效订阅解析 proxies 的 server/port/type → 节点域/IP/端口段；对节点机做端口+服务指纹(仅授权资产)。
- 前端Netlify/Vercel→真源经反代隐藏；crt.sh 枚举子域找 test/conf/a/d 弱化实例。

## 七、技法⑥ WHMCS 支付回调验签缺失（充值+购买套餐两类）
- 指纹：自研无限额网关(如 alipaywhmcs)验签常写成"判非空"。回调 `/modules/gateways/callback/<gw>_callback.php`，GET探针返 `400 fail`=存在只收POST。
- 漏洞三句：①sign只判非空(填fake过,空被拒=写成了 if(!empty(sign)) 非 rsaCheckV1)；②total_amount与发票**含手续费应付额**严格比对(填本金必fail,从biz_content抄)；③须提交完整~28字段notify(缺则fail,最大坑)。
- 四实验定位：A齐全+fake+对金额→success；B sign空→fail；C金额错→fail；D缺字段→fail。
- 28字段集(全提交)：notify_time/notify_type/notify_id/app_id/charset/version/sign_type/sign/trade_no/out_trade_no/trade_status/total_amount/receipt_amount/invoice_amount/buyer_pay_amount/point_amount/refund_fee/subject/gmt_create/gmt_payment/gmt_refund/gmt_close/fund_bill_list/seller_id/buyer_id/buyer_logon_id/passback_params/voucher_detail_list。必对4个：sign(非空)、total_amount(=应付)、out_trade_no(=发票号)、app_id(=站点)。
- 三验：200+`success` / viewinvoice出现"已付款" / clientarea余额增。
- **两类都要测**：充值(addfunds)回调→余额增；购买套餐(checkout/plan)回调→订单已付+套餐开通，重点测权益重复发放/状态机跳过；分别建回归用例。
- 幂等缺陷：已付发票可能重复入账(不稳定,勿依赖)。
- 修复：接回 `AlipaySignature::rsaCheckV1($params,$alipayPublicKey,$signType)`；app_id/seller_id一致性；total按分比对DB应付额；发票已付直接success不重复入账+trade_no唯一；失败告警。

## 八、多元化
- 六面并行：认证(auth_data/批量赋值/JWT)、订阅(整数/类型混淆/网关IDOR)、越权(订单/工单/订阅对象ID)、业务逻辑(0元购/券/转账/状态机)、支付(回调验签/金额/幂等)、会话。
- 按血统版本：旧V2board(auth_data✅,整数✅)；Xboard Sanctum(403/109,auth_data❌)；自研SPA视实现；EZ网关需先破AES。
- 组合链：破加密网关→后端API→类型混淆→订阅/uuid→节点测绘→支付回调→账务。

## 九、工程化（批量）
- 出口轮换；UA切换(clash.meta出节点/流量,Surfboard出模板+订阅URL)。
- **并发超订大坑**：2核≈4站×12线程(160线程打2核近无进度)。
- 断点续跑(.prog/.done+已见uuid去重)；多机round-robin分片；按订阅链接/uuid去重。
- 交付：`index.tsv`(uuid/token/来源/节点/上传/下载/总量/到期/档位)+`configs/<档位>.conf`(每档位一份样本,勿每uuid一份)。

## 十、判定/检测特征（蓝队）
- auth_data[...]异常参数+staff读全表；连续数字token+多UA/多出口+无429；数字token+JSON GET body+跨用户200；alipay回调非常规sign(长度非典型/fake)+同IP高频+余额异常无对应账单。

## 十一、常见坑总表
并发超订卡死→按核定并发；单IP限速→出口轮换；空壳默认页当命中→只认真uuid；GET+JSONbody新版Laravel不生效→换读body方法/cast点；支付金额填本金→填含手续费应付额；回调缺字段判为封→补全28字段；硬化当漏洞→403/109/404即死路。
