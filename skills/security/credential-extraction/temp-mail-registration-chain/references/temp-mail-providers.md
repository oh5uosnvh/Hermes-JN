# 临时邮箱供应商实测笔记

按优先级排的选型表 + 各家坑位。选型原则：**能用纯 API 就不用浏览器驱动，能过目标白名单就用最省事的**。

## 选型决策表

| 场景 | 首选 | 备选 | 判据 |
|---|---|---|---|
| 目标不挑域名 | **mail.tm** | moakt | mail.tm 纯 REST，requests 全程跑完，无会话丢失风险 |
| mail.tm 域被目标拒收 | moakt | — | moakt 域名池大（十几个域） |
| 目标白名单只收真实域（gmail/qq/163） | 真 Gmail 池 | 向用户要真号（IMAP+app密码） | 临时域全被拒时别在供应商间空转 |
| 要快、要批量 | mail.tm | — | 一次建箱可重复触发多站发码，按发件人分拣 |

## mail.tm（主力）

```python
s.proxies = {"http": PROXY, "https": PROXY}
# 1) 域名池
r = s.get("https://api.mail.tm/domains")
doms = [d["domain"] for d in r.json().get("hydra:member", r.json() if isinstance(r.json(), list) else [])]
# 2) 建号 + 换 token
s.post("https://api.mail.tm/accounts", json={"address": addr, "password": pw})
tok = s.post("https://api.mail.tm/token", json={"address": addr, "password": pw}).json()["token"]
# 3) 收信
msgs = s.get("https://api.mail.tm/messages", headers={"Authorization": "Bearer " + tok}).json()
items = msgs.get("hydra:member", msgs if isinstance(msgs, list) else [])
body = s.get(f"https://api.mail.tm/messages/{m['id']}", headers={...}).json().get("text")
```

- `/domains` 可能返回 hydra:member 分页结构，解析兼容 list/dict
- 一个邮箱可给多个目标站触发发码，一次轮询按 `from.address` 分拣各自的验证码
- 个别目标邮件系统屏蔽它（返回 200 success 但收不到信）——收不到再切 moakt
- 域名池很小（可能只有一个域），打白名单严的站前先确认域名能过

## moakt.com（备选，会话易丢）

浏览器会话驱动，两条硬伤：
1. 页面跳转/刷新会**丢会话回建箱页**——回收件箱要先 `goto_url('/zh/inbox')` 再 fetch，多一步多一次丢箱
2. 浏览器会话过期后**同名重建箱收不回旧邮件**（会话邮箱不是持久邮箱）——中途断一次，之前触发的码全废

建箱（browser_exec 内）：
```python
fd = FormData(); fd.append('domain','teml.net'); fd.append('username','<唯一名>'); fd.append('setemail','<user>@teml.net')
fetch('/zh/inbox', {method:'POST', body: fd, redirect:'manual'})  # opaqueredirect = 正常
```
- 建箱响应是 opaqueredirect 不是 JSON，别 json.loads
- 收件箱轮询：`fetch('/zh/inbox', {credentials:'include'})` → 正则 `href="(/zh/email/[0-9a-f-]{36})"`
- 详情页 fetch 会被重定向回 inbox——用 `goto_url` 导航再读 `innerText`
- 箱子 1 小时过期，页面有倒计时

## SmailPro 真 Gmail 池（白名单严的站）

- `smailpro.com/temporary-email` 免费档发真 Gmail 别名（点号变体），能过 gmail.com 白名单
- **headless 浏览器过不了它的 Turnstile**：`/app/create` 直接回 `Captcha is invalid`；往页面 `#turnstile-*` 容器自渲染只出隐藏 input，不出 iframe 不出 token。别在这条链上耗——**向用户要一个能收码的真 Gmail（开 IMAP + app 密码）快一个量级**
- 免费档不能 restore 地址：建箱、注册、收信必须同一浏览器会话一次做完
- sitekey 从页面 HTML `turnstileSiteKey: '0x...'` 抓，正则必须 `[0-9a-fA-F]` 大小写全匹配——小写字符类会把 `0x4AAAAAAAB...` 截成前 11 位（真 key 含大写），渲染必报 400020

## 通用坑

- 触发发码后立即收立即用：码 10 分钟有效且后续发信会覆盖旧码
- 验证码正则用 `[0-9a-fA-F]{6}` 或锚文本，别用纯数字 `\d{6}`（hex 码零命中）
- 邮箱用户名要唯一：公共临时邮箱同名的箱子可能是别人用过的，历史邮件混入造成误读
- 先在自己的箱上跑通全流程再打目标
