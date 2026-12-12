# 69yun69.com 接口字段全表（2026-12 实测）

## 账号/设置
- `/user/setting/profile` POST `user_name`,`email`(或 `email_name`+`email_suffix`),`email_code`
- `/user/setting/safe` POST `old_passwd`,`new_passwd`,`ret_passwd`
- `/user/setting/send_email_code` POST `email`
- `/user/setting/sublink` POST 空 body（reset）；`/user/setting/telegram` POST `type=unbind`
- `/user/sspwd` POST `sspwd`；`/user/mail` POST `mail=1|0`；`/user/changetheme` POST `type`
- `/user/gacheck` POST `code`；`/user/gaset` POST `enable=0`,`passwd`；`/user/kill` POST `passwd`
- `/user/checkin` POST 无参；`/user/authcode` POST 无参 → 主题授权 `key:"Bob"`

## 代理
- `/user/agent/take_total` POST `type`(1=转余额,2),`total`
- `/user/agent/take_account_setting` POST `type`(支付宝/USDT-ERC20/USDT-TRC20),`acc`
- `/user/agent/adduser` POST `email`,`email_suffix`
- `/user/agent/view/<id>` POST `mode=edit_user`,`name`,`email`,`password`,`enable`,`email_suffix`;
  `mode=buy_shop`→`shopid`; `mode=reset_link`
- `/user/agent_data/delete` DELETE `id`
- `/user/agent_data/table/{agent_user,agent_take_log,amount_records}` GET

## 节点/套餐/邀请/工单
- `/user/node_filter` POST `filter_mode`(all|nodes_class|nodes_id),`nodes_class_the`,`nodes_class_value[]`,`nodes_id[]`,`filter_sort`,`filter_mininame`
- `/user/relay` POST `source_node`,`dist_node`,`port`,`priority`; PUT 同；DELETE `id`; GET `?json=1`
- `/user/packageconversion` POST `id`（报价）→ `id`+`ok=ok`（执行）
- `/user/advance_feset_flow` POST `mode=get|set`
- `/user/bought/renew` POST `id`,`enable=1|0`
- `/user/buy_invite` POST `num`；`/user/custom_invite` POST `customcode`；`/user/inviteurl_reset` GET
- `/user/ticket` POST `content`,`title` → 返回 `tid`；`/user/ticket/<id>` PUT/POST `content`,`status`
- `/user/ajax_data/delete` DELETE `mode`,`name`,`id`
- `/user/account_check` / `/user/shared_account/report` POST `type`,`key`

## 支付/商店（shop.js）
- `/user/coupon_check` POST `coupon`,`shop`,`renew_bought_id` → `{name,credit,total,money,need}`
- `/user/buy_confirm` POST `shop`,`activate_mode`,`renew_bought_id`
- `/user/payment/purchase` POST `price`,`type`(pay_alipay|pay_wxpay|pay_crypto),`client`(web|wap|nano),`shopid`,`shopauto`,`shopcoupon`,`renew_bought_id`,`activate_mode`
- `/payment/status` POST `tradeno`,`checkshop=1`
- `/user/buy_traffic_package` POST `shop`
- 死路由(302)：`shop_kill_add`,`shop_run_kill`,`ticket/<id>/view`

## 实测结论
| 测试 | 结果 |
|---|---|
| take_account_setting + user_name/email/money/is_admin/class | 昵称未变 → 非 MA |
| take_total total=0/-1 | `提现金额需大于0元` → 不能反向充值 |
| payment/purchase price=0.01 | 网关仍 money=72.31 → 服务端重算 |
| ajax_data/delete 22 种 mode + id=999999 | 全 `删除失败`，无差异 |
| ajax_data/table/* filter[ip] SQLi | 与无 filter 一致 → filter 被忽略 |
| agent_data/table/*、agent/view/1..1000 | 200 空 body → 静默拒绝 |
| packageconversion | 全局关闭 |
| ticket PUT id=1 content=空 | `非法输入`（校验先于 find）；id=999999 + content=abc → `工单不存在` |

## 账号
- 测试号 q1796554149b@outlook.com / Abcd1234（zkpwn，无套餐、余额 0、非代理）
- 第二个 q1796554334c@outlook.com / Zzz123456
