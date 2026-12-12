---
name: cloudflare-challenge-bypass
version: 2.1.0
description: "Use when 目标挂 CF 盾/Turnstile，要浏览器过盾。"
author: 御风
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [cloudflare, turnstile, drissionpage, xvfb, antibot, browser, batch, mihomo]
    related_skills: [stealth-browser-launch, humanize-automation, proxy-subscription-harvesting]
---

# 通杀 CF 盾

目标：让自动化穿过 Cloudflare 的全屏挑战页与内嵌 Turnstile，拿到 token 或进入业务页，并能**稳定批量跑**。

工具链：**真 Chromium（headful + xvfb）+ DrissionPage + 代理池**。不需要魔改二进制。

> 本技能由 `cloudflare-challenge-bypass` v1.1 升级而来，合并了 2026-11 三机七站批量实战的全部经验。
> **最大新增：403 中文业务错误页误判（v1 未覆盖，是批量空转的头号原因）、原生 widget 点击法、一号一盾批量策略、性能与内存调优。**

---

## 0. 三条铁律（先看这个，能省 80% 时间）

1. **先分诊，别急着开浏览器。** `403 + Attention Required` 是防火墙规则拦截，过盾无效，只能换出口。四层阶梯（裸 curl → 全套头 → curl_cffi → 真 Chrome）某层通了就停。
2. **判定成功必须有硬证据。** 只凭 `title` 变化判成功，会把 **403 业务错误页**、**Chrome 错误页**、**522** 全误判成"过盾成功"。硬证据三选一：token 长度 > 100、业务元素出现、`cf_clearance` 存在。
3. **批量必须一号一盾一节点。** 复用同一批 token 会导致 `300031`；同一 IP 连续过盾会被累积降分（第一次给 token，第三次整段拉黑）。

---

## 1. 分诊：能不能过，先测出来

拿 curl 打一次，看**状态码 + 标题**：

| 响应 | 含义 | 能过 |
|---|---|---|
| `503` + `Just a moment...` / `请稍候…` | JS challenge（managed / Under Attack） | ✅ 本技能适用 |
| `200` + `Checking your Browser ...`（标题带 🐴，正文 `ui-uam-box`，~5KB） | **EdgeOne UAM**（腾讯），连 `/api/v1/*` 一起罩 | ✅ 浏览器自动过，见 §16 |
| `403` + `Attention Required! \| Cloudflare`（1020） | 防火墙规则拦截（按 IP/ASN/国家/UA） | ❌ 浏览器/指纹/UA 全无效，只能换出口 |
| `403` + `error code: 1022` | 源站禁止代理访问 | ❌ 同上 |
| **`403` + `禁止访问`（中文页）** | **源站/WAF 拒绝这个出口** | **❌ 换节点。这是批量空转头号原因，见 §7** |

判定阶梯（某层通过就停）：

```bash
U=https://target/api/v1/guest/comm/config
# ① 裸 curl
curl -sk -x http://127.0.0.1:7890 -o /dev/null -w '%{http_code}\n' "$U"
# ② 全套 Chrome header + --http2 --compressed
# ③ curl_cffi impersonate=chrome131/124/120/safari17_0 各试一次
# ④ 最后才上真 Chrome + xvfb
```

四层全 403 且 body 是 `Attention Required` → **不要启动过盾流程**。

**但「裸 curl 被挑战」≠「打不动」：先拿真浏览器对一次再下结论。** CF managed challenge 按**出口 IP/指纹**判定——datacenter/代理出口的 curl 常拿 `Just a moment...`（`cf-mitigated: challenge`），而 **Browser Use 的真浏览器（不同出口/干净指纹）可能直接 200 业务页**。判据：curl title=`Just a moment...` 但浏览器打开 title=正常站名、有登录表单 = 真浏览器能过。命中这条就**别去装 chromium 过盾**，改用**浏览器页面内 `fetch('/api/…')` 同源 XHR**——浏览器已带 cf_clearance，XHR 拿到的是真 JSON（同 §16 的页内 fetch 手法）。反之若浏览器也停在挑战页，才走 §5-§13 过盾。**别因为裸 curl 被挡就判站点/接口不存在**（实测同一站 curl 全挑战，浏览器直通、页内 fetch 能正常枚举接口）。

**免费出口探针：目标站自己的 `/cdn-cgi/trace`**（WAF 不管这个路径）：

```bash
curl -sk -x $PROXY "https://TARGET/cdn-cgi/trace" | grep -E '^(ip|colo)='
```

返回的 `ip=` 就是 CF 看到的客户端 IP，比第三方接口更直接，也不占目标站 WAF 配额。

**控制实验**（别把自测问题误报成站点问题）：同出口同浏览器，同时打一个已知是 challenge 的站做对照。两边都 challenge → 出口没问题；一边 challenge 一边 block → 目标站对这个 IP 段硬封。

---

## 2. 先挖直连面：盾不一定罩 API

Turnstile 通常只罩页面渲染，AJAX 后端（`.ashx`、`/api/*`、`.axd`）经常不在盾后面。

1. 抓页面引用的全部 JS，正则抽接口路径
2. 带 `X-Requested-With` + `Referer` 直连探测
3. 返回 `200 + 业务 JSON` = 服务端无 token 校验，后续全链路 requests 直打

实测（nxonearth.com）：`/api/order.ashx?t=sendVCode` 直连返回 `{"result":true}`，零 token，盾是纸老虎。

**但反向也成立**：有些站（New API 系）签到接口**强制校验 Turnstile token**，纯 API 打不通，必须过盾。先测再定。

---

## 3. 两种形态（决定打法与节奏）

| 特征 | 全屏挑战 | 内嵌 Turnstile |
|---|---|---|
| 初始 title | `Just a moment...` / `请稍候…` | 正常站点标题 |
| widget 宽度 | **≈896px**（撑满） | **300~420px** |
| 成功判定 | 业务元素出现（`input[name=username]`） | `cf-turnstile-response.value` 长度 |
| 点击间隔 | 8s | 0.8~4.5s |
| 典型耗时 | 13~48s | **10~15s** |
| 点击次数 | 2~4 | 0~5 |

**点击坐标两形态通用**：容器 `left + 30~33px`，垂直居中。复选框永远在 widget 左侧固定位置。

---

## 4. 五个致命坑

### 坑 1：用 `run_js` / `evaluate` 高频探状态 → 挑战重置

Turnstile 监听 JS 执行上下文，高频注入被判自动化探测。

```python
# ✅ DrissionPage：DOM 查询，不执行 JS
inp = page.ele('@name=cf-turnstile-response', timeout=0.08)
tok = inp.value or ''

# ✅ Playwright
page.query_selector('input[name="cf-turnstile-response"]').input_value()

# ❌ 每次探测都注入 JS
st = page.run_js(PROBE_JS)     # ← challenge 直接重来
```

实测：同一节点，`run_js` 探针 → 3 次点击全失败；改 DOM 查询 → **首击 1.4s 后 token 出现**。

> 注意：`page.title` 是**属性不是方法**（DrissionPage）。写 `page.title()` 会 `TypeError: 'str' object is not callable`。

### 坑 2：用 `attr('value')` 读 token → 永远为空

token 是 JS 写的 **property**，不是 HTML attribute。

```python
tok = inp.value or ""          # ✅ property
tok = inp.attr('value') or "" # ❌ attribute，永远空
```

Playwright 用 `input.input_value()`，不是 `get_attribute('value')`。

### 坑 3：把外层大容器当复选框点 → 点空

`cf-turnstile-response` 往上爬父元素会命中多个候选：

| 容器尺寸 | 是什么 | 能点 |
|---|---|---|
| `960x176` | 整个挑战面板 | ❌ 点左上角=空白，触发重置 |
| **`896x69`** | **复选框所在行** | ✅ |

**正确**：候选里取**高度最小**的，且 `w>50 && h>20 && h<200`（批量实测 `h<120` 更稳）。

### 坑 4：用 CDP `Input.dispatchMouseEvent` 代替 `page.actions`

```python
page.actions.move_to((cx, cy))
time.sleep(random.uniform(0.1, 0.3))   # ★ 这句不能删
page.actions.click()
```

### 坑 5：`--success-xpath` 指到总是存在的元素 → 假阳性

传 `@name=cf-turnstile-response` 或 `body` 会让判定立刻 True。要么指向过盾后才出现的业务元素，要么传一个不存在的 xpath 强制走 token 判定。

---

## 5. 启动参数与指纹（Linux 自洽版）

```python
import os, time
os.environ["TZ"] = "Asia/Shanghai"     # ★ 必须在 Chromium 启动前设
time.tzset()

co = ChromiumOptions()
co.headless(False)                     # ★ 必须 headful
co.set_proxy("http://127.0.0.1:7890")
co.set_user_data_path(os.path.abspath("./dp_profile"))   # 复用 cf_clearance
for arg in [
    '--no-sandbox', '--disable-dev-shm-usage',
    '--disable-blink-features=AutomationControlled',   # 唯一需要的反检测开关
    '--window-size=1920,1080', '--lang=zh-CN',
    '--disable-background-timer-throttling', '--disable-renderer-backgrounding',
    '--use-angle=swiftshader', '--enable-unsafe-swiftshader',   # VPS 无 GPU
    '--force-color-profile=srgb',
    '--mute-audio', '--disable-extensions', '--no-first-run',
]:
    co.set_argument(arg)
```

**指纹原则**：

- **一致性 > 伪装**。Linux UA + Linux 渲染 + Linux platform 自洽能过；UA 改 Windows 而渲染仍是 Linux → 直接判伪造。
- **零 `defineProperty` 注入**。改 `navigator.platform` / `hardwareConcurrency` 会被检测到篡改痕迹。
- `hardwareConcurrency` 保持真实值（2 核也是真 Linux）。

**出口要求**：

```bash
curl -s -x http://127.0.0.1:7890 "http://ip-api.com/json/?fields=query,isp,as,type"
# type=hosting → 换节点；isp 含 HKT/Chunghwa/Broadband/Telecom → 家宽可用
# isp=Cloudflare 或 104.28.x.x → WARP 套壳，对 CF 站一律 403
```

- **全屏挑战（896px 擑满）机房 IP 基本无解**，等 90 秒也白等——交互层 + 大面板评分最严。
- **内嵌 Turnstile（300~420px）机房 IP 常能过**，不要因为出口 `type=hosting` 就跳过。实测 AWS 机房 IP 点原生 widget，3 次点击 20~30s 拿到 730 字符 token。先实测再下结论。
- **自动盾（无交互倒计时）机房 IP 能过**——交互层没了，评分只看指纹。
- 判错代价很高：把内嵌盾误判成「必死」会直接放弃一个本来能打穿的目标。分诊只判形态，不判能不能过。
- 机场订阅多半是 WARP 套壳：抽 10 个节点各查一次，全是 Cloudflare 就整份判死，别逐节点试。

---

## 6. 过盾主循环

```python
time.sleep(2)                                  # 首次等 CF 脚本加载
clicks, last_click = 0, 0.0
for sec in range(35):
    if page.ele(success_xpath, timeout=0.1):   # 业务元素出现 = 过了
        return True
    box = smallest_widget_box(page)            # 最小高度候选，h<120
    if box and time.time() - last_click > 8:   # 全屏盾 8s 冷却
        if clicks >= 3: return False
        cx = int(box.left) + 30 + random.randint(-2, 2)
        cy = int(box.top) + int(box.height/2) + random.randint(-2, 2)
        page.actions.move_to((cx, cy))
        time.sleep(random.uniform(0.1, 0.3))
        page.actions.click()
        clicks += 1; last_click = time.time()
    time.sleep(1)
```

**点击后观察状态**（轻量，见坑 1）：

| 点击后 | 含义 | 动作 |
|---|---|---|
| token 出现 | 成功 | 立刻返回 |
| 组件消失 `NO_WIDGET` | 被重置，挑战重来 | 等重建（~15s），**不要连点** |
| 仍是 BOX | 这一下没中 | 等满冷却补一次 |

### 判定三条路径

| path | 含义 |
|---|---|
| `token` | `cf-turnstile-response.value` 长度 > 100（真实 700~900） |
| `business_element` | 指定的 `--success-xpath` 出现 |
| `title_changed` | title 脱离盾页文案且无 widget |

**`title_changed` 单独不能作为成功证据**，必须再加一条硬证据（`cf_clearance` 存在 / body 拿到业务内容）。原因见 §7。

---

## 7. 【v2 新增·头号坑】403 中文业务错误页被误判成过盾成功

**这是三机批量实战中导致一台机器"全程报错"的根本原因，v1 完全没有覆盖。**

### 症状

```
[⏳] NO_WIDGET title='403 禁止访问' isShield=False
[+] 🟢 无盾/已跳转（title=403 禁止访问），耗时 4.2s     ← 误判！
[↩️] 过盾成功但未取到 token，重试
♻️ 建立会话（达到会话上限）                            ← 无限换节点空转
```

一台机器 5 小时内出现 **72 次**，全部空转。

### 机制

过盾判定走 `NO_WIDGET` 分支时，老代码只排除了 **Chrome 错误页**：

```python
if state == "NO_WIDGET":
    if elapsed > 3.0 and not title_is_shield(page):
        if page_is_error(page):        # ← 只认 chrome-error:// 和 ERR_xxx
            return False
        if not title_is_shield(page):
            return True                # ← 403 中文页在这里被放过
```

`403 禁止访问` 是**源站/WAF 的中文业务错误页**：
- 不是盾页 → `title_is_shield()` = False
- 不是 Chrome 错误页 → `page_is_error()` = False（它只匹配 `ERR_xxx`、`No internet`、`无法访问此网站`）

于是被判"过盾成功"，但随后取不到 token，进入无限重试。

### 修复

在二次确认前插入**页面类型判定**，识别业务错误页：

```python
# 页面类型分类器
def _page_kind(page):
    d = page.run_js(_PAGE_KIND_JS)
    if not d or d.get('err'): return 'dead'
    if d.get('ts') or d.get('chal'): return 'challenge'      # 有 turnstile 元素
    title, body = d.get('t') or '', d.get('body') or ''
    low = (title + ' ' + body).lower()
    if 'just a moment' in low or 'challenge-platform' in low: return 'challenge'
    for m in ('禁止访问', 'connection timed out', 'error 522', 'error 502',
              'error 504', 'error 520', 'web server is down',
              'origin is unreachable', 'bad gateway', 'host error'):
        if m in low: return 'error'
    if (d.get('len') or 0) < 200: return 'blank'
    return 'other'
```

```python
# 判定处
if not title_is_shield(page):
    kind = _page_kind(page)
    if kind == 'error':
        log(f"  [-] 页面是错误页（{title}）→ 换节点")
        _node_strike(node, tag, "错误页403/522", hard=True)   # 硬记过，快速拉黑
        return False
    # 才判成功
```

**`hard=True` 很关键**：这种节点确实不可用，直接拉黑比反复重试高效。

### 诊断口诀

批量跑起来后，先统计标题分布：

```bash
grep -o "title=.[^）]*" log.txt | sed "s/title=.//" | sort | uniq -c | sort -rn
```

实测一台机器：
```
288 户中心 - FlowerCloud      ← 真过盾
181 Just a moment...          ← 盾页（正常）
 72 403 禁止访问              ← 全部空转
  2 522: Connection timed out
```

**过盾成功率其实不低（288 次），但 72 次误判把整台机器卡死。**

---

## 8. 【v2 新增】原生 widget 在 closed shadow DOM 里怎么点

### 症状

- 页面截图**能看到** "Verify you are human" 复选框
- 但 `document.querySelector('iframe')` 返回 0
- `page.get_frames()` 也是 0
- 穿透 shadow root 递归查也找不到

Turnstile 渲染在 **closed shadow root**，JS 完全访问不到。

### 解法：从隐藏 input 的祖先链算坐标

隐藏 input `[name=cf-turnstile-response]` 在**普通 DOM** 里，可以拿到它所有祖先的几何：

```python
def _widget_box(page):
    boxes = page.run_js("""
        var el = document.querySelector('[name=cf-turnstile-response]');
        if (!el) return null;
        var out = [], cur = el;
        for (var i = 0; i < 10 && cur; i++) {
            var b = cur.getBoundingClientRect();
            out.push({x: Math.round(b.left), y: Math.round(b.top),
                      w: Math.round(b.width), h: Math.round(b.height)});
            cur = cur.parentElement;
        }
        return out;
    """)
    for b in (boxes or []):
        if 200 < b["w"] < 450 and 45 < b["h"] < 110:
            return b
    return None
```

实测祖先链（beizhi.dedyn.io）：
```
<INPUT>  0x0                ← 隐藏 input
<DIV>    416x72 @(752,515)  ← ★ 这就是 widget 容器
<DIV>    416x72 @(752,515)
<DIV>    416x72 @(752,515)  class=mt-2
<FORM>   416x362 @(752,311)
<DIV>    416x506 @(752,215)
```

复选框位置 = `(容器.x + 33, 容器.y + 容器.h/2)`。

**坑：容器高度会变成 0。** 渲染延迟时祖先链里出现 `416x0`，此时用兜底坐标（从截图目测的固定位置，如 `(785,537)`）。所以每次点击后要**重新定位一次**：

```python
for attempt in range(4):
    if tok_len(page) > 100: return tok_val(page)
    box = _widget_box(page)
    if box: cx, cy = box["x"]+33, box["y"]+box["h"]//2
    else:   cx, cy = FALLBACK_X, FALLBACK_Y
    page.actions.move_to((cx, cy)); page.actions.click()
    for _ in range(12):
        time.sleep(1)
        if tok_len(page) > 100: return tok_val(page)
```

---

## 9. 【v2 新增】不要自渲染 widget（会和原生冲突）

v1 推荐"站点自带 widget 不渲染时自渲染一个"。**但如果页面本身已经有 widget，自渲染会导致 `300031`。**

### 症状

```
turnstile 错误: 300031
```

成功率从 16/16 掉到 7/16（44%）。

### 机制

页面已有 Turnstile 实例时，再 `turnstile.render()` 第二个 widget，两者抢同一个 sitekey 会话，CF 返回 `300031`（invalid or expired token / 会话冲突）。

### 决策树

```
页面有 [name=cf-turnstile-response] 隐藏 input 吗？
├── 有 → 点原生 widget（§8），不要自渲染
└── 没有 → 才考虑自渲染
    └── 但要注意：自渲染出的 widget 在某些站点也点不出 token（实测 0/4）
        → 优先找别的路子（换页面、换站点路径）
```

**自渲染只在"站点自己的容器完全空着、window.turnstile 存在"时用**，且不要和页面已有的 widget 共存。

---

## 10. 【v2 新增】批量：一号一盾一节点

### 为什么不能复用 token

| 方案 | 结果 |
|---|---|
| 复用同一批 token 签多个号 | ❌ `300031` |
| 自渲染 widget（复用） | ❌ 44% |
| 自渲染 widget（每号新建） | ❌ `300031` / 卡住 |
| **点原生 widget（每号新建浏览器）** | ✅ **16/16** |

Turnstile token 在服务端校验时与**会话/IP**绑定，跨账号复用会被拒。

### 标准流程

每个账号独立走：

```
1. 切换一个新代理节点（不与上一个重复）
2. 新建干净 Chrome（独立 profile，端口随机）
3. 打开目标页，点原生 widget 拿 token
4. 用该 token 调业务 API
5. 关浏览器 + 删 profile 目录
```

节点池管理：

```python
class NodePool:
    def switch(self):
        avail = [n for n in self.nodes if n not in self.used]
        if not avail:
            self.used = set(self.nodes[-5:])      # 保留最近 5 个不用
            avail = [n for n in self.nodes if n not in self.used] or self.nodes
        top = avail[:max(1, int(len(avail) * 0.4))]   # 前 40% 里随机，兼顾速度与分散
        node = random.choice(top)
        PUT /proxies/<group> {"name": node}
        self.used.add(node)
```

### 失败重试

**全部跑完后再统一重试一轮**，不要在单号上死磕（会拖慢整体）。

---

## 11. 【v2 新增】性能调优（单号 13.4s）

### 实测基准（beizhi.dedyn.io，内嵌 Turnstile）

```
浏览器启动 0.6s | 导航 2.8s | 过盾 10.0s | 总计 13.4s
```

**浏览器启动只要 0.6 秒，不是瓶颈。过盾 10 秒是 Turnstile 自己的验证耗时，压不下去。**

### 参数对比实测

| 配置 | 平均耗时 | 成功 |
|---|---|---|
| 等 1.2s / 2.5s 点 | 15.7s | 3/3 |
| 不等 / 2.0s 点 | 13.7s | 3/3 |
| 不等 / 1.2s 点 | 13.9s | 3/3 |
| **不等 / 0.8s 点** | **13.4s** | **3/3** |

**最优：导航后不等，0.3 秒就开始点，之后每 0.8 秒一次。**

### 慢的原因（旧版 60~120s/号）

1. 取 token 等 **40 秒超时**才放弃
2. 失败后进重试轮，再等 40 秒
3. 点击间隔 2.5s，经常错过窗口

改成高频点击后，通常 **3~5 次点击**就出 token。

### 关键代码

```python
def get_token(page, max_wait=30):
    t0 = time.time(); last_click = 0.0
    while time.time() - t0 < max_wait:
        if tok_len(page) > 100:
            return tok_val(page)
        now = time.time() - t0
        if now >= 0.3 and (now - last_click) >= 0.8:   # ★ 高频
            box = _widget_box(page)
            cx, cy = (box["x"]+33, box["y"]+box["h"]//2) if box else (FALLBACK_X, FALLBACK_Y)
            page.actions.move_to((cx+random.randint(-2,2), cy+random.randint(-2,2)))
            time.sleep(0.1)
            page.actions.click()
            last_click = now
        time.sleep(0.2)
    return tok_val(page) if tok_len(page) > 100 else ""
```

---

## 12. 【v2 新增】内存治理（小内存 VPS 必读）

### Chrome 组件缓存无限堆积

```
/tmp/com.google.Chrome.chrome_chrome_url_fetcher_.*/
    hfnkpimlhhgieaddgfemjhofmfblmnib_*.crx3    ← 每个 9.2MB
```

Chrome **每次启动都重新下载同一个 9.2MB 组件扩展包，且从不清理**。跑 5 天累积 **1102 个目录 ≈ 350MB**，全在 tmpfs（内存盘）里，直接吃掉内存。

实测影响：

| 指标 | 清理前 | 清理后 |
|---|---|---|
| `/tmp` | 548M | **1.8M** |
| swap | 481MB | **26MB** |
| 可用内存 | 720MB | **1197MB** |

**清理代码**（每轮回收顺手清，只清空闲的）：

```python
for d in glob.glob("/tmp/com.google.Chrome.*"):
    if os.path.exists(os.path.join(d, "SingletonSocket")):
        continue                    # 正在用的 Chrome，跳过
    shutil.rmtree(d, ignore_errors=True) if os.path.isdir(d) else os.unlink(d)
```

### 内存需求基线

**Chrome 单实例约 900~1200MB**，这是硬开销：

| 机器内存 | 能否跑 |
|---|---|
| 939MB | ❌ 装不下（Chrome 941MB > 总内存），必然疯狂 swap、负载 4.26、点击阻塞 20~30s |
| 1936MB | ✅ 正常，负载 1.1 左右 |

**1GB 机器跑 Chrome 过盾是物理不可能**，不是参数问题。调 `--max-old-space-size` 只能省 100~150MB，不够。

### tmpfs 陷阱

`/tmp` 若是 tmpfs，**占用即内存**。检查：

```bash
df -h /tmp          # 470M → 太小；969M → 正常
mount | grep /tmp
```

`/tmp` 只有 470MB 时 Chrome profile 撑满会阻塞所有写操作，点击要等 34 秒。改成磁盘目录：

```bash
umount /tmp && mkdir -p /tmp && chmod 1777 /tmp
# 永久化：写 systemd unit 在 basic.target 之前执行
```

### 内存不足时的错误表现

容易误判成"过盾代码有问题"，实际是内存：

```
点击 → 34 秒后才下一次点击 → 35 秒超时
负载 2.33~4.26（2 核机器）
```

`page.actions.click()` 阻塞 20~30s = renderer 被 swap 出去了。看 `free -m` 和 `/proc/loadavg` 就能确认。

---

## 13. 过盾后导出 cf_clearance 复用

**真正的收益是把 `cf_clearance` 拿出来给 requests/curl 复用**，之后所有请求都不用开浏览器。

```python
ua = page.run_js("return navigator.userAgent")
cd = {d["name"]: d["value"] for d in page.cookies(all_domains=False)}
json.dump({"ua": ua, "cookies": cd, "ts": int(time.time())}, open("cf_session.json", "w"))
```

**三条硬约束（踩了就是 403）**：

1. **出口 IP 必须固定**。cf_clearance 绑定客户端 IP，轮询订阅每次换 IP → 立刻失效。做法：mihomo 加 `type: select` 固定出口组，API 选定节点。
2. **UA 必须与过盾时逐字节一致**（直接用 `page.cookies()` 拿到的 UA，别自己拼）。
3. **cookie 要在同一浏览器会话里读**。关掉再开同一 profile 往往读不到（Chrome 退出时未必落盘 Cookies DB）。

**有效期实测：一次过盾撑满 3 小时**（35 次复用登录全成功）。

**现成框架优先当库用，别手写点击循环**：用户给的『通杀架构』bundle 里 `cf_shield.py` 可直接 import——`cfg={"proxy":proxy,"tag":tag}`，配 `ensure_xvfb()` + `warmup_target(url,proxy)` + `page=create_browser(cfg)`，再 `pass_cf_shield(page,tag,success_xpath=None)`（None 时按密码框/token/标题自动判定；全屏站实测 6~9s、1 击过）。过盾后按本节导 cf_clearance+UA，用同一固定出口的 requests 直连即 200，不必每页重开浏览器。

---

## 站点自带风控层包住 Turnstile

有些站不把 `cf-turnstile-response` 直接交给业务接口，而是先换一个**自家签发的通行证**。识别信号：页面加载了 20~30KB 的 `*-behavior-*.js` / `*-risk-*.js`，里面同时出现 `turnstile.render` 和一个 `verify*` 路径。

实测形态（自研面板）：

```
POST /backend-api/passport/comm/verifyTurnstile
Content-Type: application/x-www-form-urlencoded
X-SXZ-Telemetry: <base64url(JSON)>
body: cf_turnstile_response=<token>&device_fp=<device_id>
→ {"data":{"pass_token":"...","exp":<unix>}}

后续受保护请求带：
X-SXZ-Pass: <pass_token>
X-SXZ-Telemetry: <base64url(JSON)>
```

风控脚本会把行为字段塞进 telemetry，其中自动化检测最致命：

| 检查点 | 内容 |
|---|---|
| `navigator.webdriver` | 直接判自动化 |
| UA 关键字 | `HeadlessChrome` / `PhantomJS` / `Playwright` / `Puppeteer` |
| 全局变量 | `window.__playwright`、`window.__pw_manual`、`window._phantom`、`window.callPhantom` |
| 老式注入 | `window.domAutomation`、`window.domAutomationController` |
| CDP 残留 | `window` 上任何 `cdc_` 前缀属性 |

**打法**：headful + xvfb + `--disable-blink-features=AutomationControlled` 过盾拿 `cf_turnstile_response`，再按脚本里抓到的字段名拼 telemetry 和 verify 请求。**不要用 curl 直接怼业务接口** —— 被拦时返 `403 + 146B nginx HTML`，看着像 WAF，实际是这个风控层在拦，方向会跑偏。

### 通用判据：403 响应体尺寸区分拦截层

| 403 响应体 | 拦截层 | 处理 |
|---|---|---|
| `146B` nginx `<h1>403 Forbidden</h1>` | 网关 / 风控规则 | 路径变形、补风控头、换出口 |
| `99B` 自家 JSON（如「登录状态已失效」） | 应用层鉴权 | 需要凭据，改路径无用 |

同一站点两种 403 会同时存在，按路径分别归类，别一刀切。

**路径末尾加 `?` 可以绕过按精确路径匹配的规则**：`POST /backend-api/passport/auth/login?` 从 `403` 变 `500 邮箱或密码错误`（规则没命中，请求到了应用），而 `register?` / `sendEmailVerify?` 仍 403（规则更严）。逐条试，能过哪条算哪条。

## 14. 排查速查表

| 症状 | 原因 | 解法 |
|---|---|---|
| token 永远为空 | 用 `attr('value')` | 改 `.value`（property） |
| 点击后组件立刻重置 | `run_js` 高频探测 | 改 DOM 查询 |
| 点多少次都不出 token | 点在 960x176 面板上 | 取最小高度候选，`h<120` |
| `300031` | 自渲染 widget 与原生冲突 | 只点原生 widget |
| `403 禁止访问` 被当过盾成功 | `title_changed` 假阳性 | 加 `_page_kind()` 拦截（§7） |
| 无限换节点空转 | 同上 | 同上，`hard=True` 快速拉黑 |
| 点击阻塞 20~30s | 内存不足 swap | 加内存 / 清 `/tmp` |
| 负载 4+ | Chrome 缓存堆积 | 清 `com.google.Chrome.*` |
| 全屏盾机房 IP 90s 超时 | 全屏挑战对机房 IP 基本无解 | 换家宽/住宅出口；**内嵌 Turnstile 仍可试** |
| 过盾成功但业务 520 | 源站 WAF 拒这个出口 | 换节点重新过盾 |
| `page.title()` TypeError | DrissionPage 的 title 是属性 | 写 `page.title` |
| `AttributeError: wait_for_load` | DrissionPage 没这方法 | 用 `time.sleep()` |

---

## 15. 快速开始

```bash
# 1. 环境
apt install -y chromium xvfb python3-pip
pip install --break-system-packages DrissionPage pyvirtualdisplay

# 2. 分诊（先做这个！）
xvfb-run -a python3 cf_triage.py "https://target/clientarea.php"
# PASS / CHALLENGE → 继续；BLOCK → 换出口，别开浏览器

# 3. 过盾
xvfb-run -a python3 cf_kill.py "https://target/clientarea.php" --success-xpath "@name=username"
xvfb-run -a python3 cf_kill.py "https://panel.target.com/#/login" --success-xpath nonexistent
# 退出码 0 = 成功
```

---

## 16. EdgeOne（腾讯）UAM：不用点，但要“在页内发请求”

腾讯 EdgeOne 的 UAM 页与 CF 完全不同：`200` + `<title>Checking your Browser ...</title>` + `class="ui-uam-box"`，约 5KB，**连 `/api/v1/*` 也一并返回这页**（不是只罩 HTML）。特征是自动跳转——不需要点任何 widget，真浏览器打开后 5~10 秒自己进业务页。

**关键区别：过了盾也不等于 curl 能用。** 过盾后拿到的 cookie（如 `fl_ua_key`）**绑定浏览器指纹/TLS**，拿去 curl 重放（哪怕补齐整套 Chrome header、sec-ch-ua、sec-fetch-*）依旧回盾页。所以不要走“过盾 → 导 cf_clearance → requests 复用”那条老路，这里行不通。

**正确姿势：让请求从已过盾的页面上下文发出。**

```js
// 页面已过盾后，同源 fetch 自动带上有效凭证
await (await fetch('/api/v1/guest/comm/config',{headers:{Accept:'application/json'}})).text()
```

登录、拉用户信息、批量探测全部照此办理；业务 API 返回的是真 JSON，不再被盾拦。

**两个必踩的坑：**

- **`js()` 有 ~5 秒硬超时（`Runtime.evaluate timed out after 5s`）**。一次 `await` 多条请求必超时。改成“启动异步任务 + 轮询”：
  ```js
  // 第一次调用：只启动，立刻返回
  (()=>{window.__out={};(async()=>{for(const p of PATHS){try{const r=await fetch(p);window.__out[p]=r.status+'|'+(await r.text()).slice(0,120)}catch(e){window.__out[p]='ERR'}}window.__out.done=1})();return 'go'})()
  // 隔 10~20 秒再读
  JSON.stringify(window.__out)
  ```
- **请求一密就被“网络层封 IP”，不是 429/403**。表现为 `curl: (7) Failed to connect` / 浏览器 `Failed to fetch` / 所有路径（含首页）`000`，持续 15~30 分钟。此时换出口（VPS/代理）立刻恢复——**先确认是不是全站都连不上，再判断“盾过不去”**。

**登录凭据不要往表单里打**：页面上下文里直接 `fetch` 登录接口拿 JWT（`data.auth_data`），再用它调 `/user/*`；比找输入框、点按钮稳得多，也不受 SPA 路由影响。

**盾后面往往有侧门**：主站全站 UAM 时，`getSubscribe`/`resetSecurity` 返回的**订阅子域常不挂 UAM**（另一套边缘），可用 curl 裸打拉订阅。见 `xboard-airport-pentest` §6.5。

## 17. Peekabo（Photon-Edge）PoW 盾：纯 HTTP 能算开，不用浏览器

不是 EdgeOne，也不是 CF。识别：响应头 `Server: Photon-Edge`，挑战页 5.2KB 左右，页脚 `Protected By Peekabo`，IP 段 23.147.164.0/24（AS402075）。挑战是**纯前端 PoW**：GET 拿 nonce → 算 sum → POST 回去换 `fl_ua_key` cookie。**不校验浏览器指纹，requests 就能过**。

**唯一硬约束：兑换 POST 必须复用发挑战的那条 TCP/TLS 连接。** 分次 curl 永远 `{"ok":false}`；必须 `requests.Session`（keep-alive）在同一会话里 GET→POST→GET。

```python
s = requests.Session()
r = s.get(url)                 # 拿 nonce / 挑战参数
# 按挑战页 JS 算出 sum，POST 回去（同一 session，别新建连接）
s.post(url, data={...})        # → {"ok":true} + Set-Cookie: fl_ua_key
r = s.get(url)                 # → 业务 JSON（含 /api/v1/*）
```

**节奏**：Peekabo 按源 IP 黑洞——约 40 个请求后整段 `Network is unreachable`，约 10 分钟自愈。慢打、别并发；连不上时先确认是不是全站都连不上，再判断“盾过不去”。

**证书 SAN 是免费资产**：一张 LE 证书常带同面板的全部域名（主域 + .cyou/.click/.me/.sbs 之类），逐个实测；有的域名会换盾（比如其中一个直接挂 CF），可当备用通道。

**盾后面可能还有一层**：Peekabo 的 200 响应里带 `Cf-Ray`/`NEL` 说明后面还套了 Cloudflare，源站 IP 基本挖不到——别在找源站上耗时间，直接打盾。

与 §16 的区别：EdgeOne 的 cookie 绑浏览器指纹、只能页内 fetch；Peekabo 是纯 HTTP 可解的 PoW，**优先试这条路**，能省掉整个浏览器栈。

## 18. 【v2.1】批置名单分诊：page 挂盾 ≠ API 挂盾（头号效率规）

按「首页挂 CF」圈出的批量名单，**大部分站根本不用开浏览器**。实测 101 个「带 CF」站：2/3 的 `/api/v1/guest/comm/config` 裸 curl 直连 200 业务 JSON —— CF 只罩页面渲染，不罩 API 面体。

**每站先裸 curl 分诊，再选通道：**

| 裸 curl comm/config 结果 | 通道 |
|---|---|
| `200 + 业务 JSON` | `api_direct` —— requests 直打全链，不进浏览器分支 |
| `403 + Attention Required` | `block` —— 过盾无效，归档 |
| `503 / Just a moment / 请稍候` | `challenge` —— 才走浏览器过盾 + 页内 fetch |

决策点在分诊代码里写死，不靠人工判断：`triage()` 返回 `api / challenge / block`，主循环按返回值路由。这直接影响吞吐：api_direct 站 ~20s/站，浏览器站 ~130s/站。

**通道没被验证 ≠ 通道可用，要在报告里分开记**：浏览器过盾+页内 fetch 的完整链路（§16 手法 + §8 点击 + 注册链）就位但未被实战样本覆盖时，明确标「未测」，不要在汇报里把已就位代码写成已验证产出。

## 支持文件

- `scripts/cf_kill.py` — 通杀版主脚本（全屏/内嵌一把梭，IP 预检、形态判定、状态机、JSON 事件流）
- `scripts/cf_linux.py` — 精简版
- `scripts/cf_triage.py` — 分诊器（block/challenge 判定阶梯）
- `scripts/cf_batch.py` — **【v2 新增】批量框架**（一号一盾一节点、节点池、失败重试、原生 widget 点击、统计推送）
- `references/measured-sites.md` — 实测记录

---

## 实测记录汇总

### v1 七站（2026-11-08，家宽 IP）

| 站点 | 形态 | 耗时 | 点击 | 判定 |
|---|---|---|---|---|
| amytele.co | 全屏 | 34.0s | 3 | business_element |
| 良心云 | 内嵌 | **5.7s** | **0** | title_changed |
| linkcube.org | 全屏 | 48.0s | 4 | business_element |
| meslcloud.com | 内嵌 SPA | **2.7s** | **0** | title_changed |
| api-flowercloud.com | 全屏 | 29.3s | 3 | business_element |
| nxonearth.com | 内嵌 | 21.6s | 2 | token |

### v2 批量实战（2026-11-20，机房 IP + 三机并发）

| 场景 | 结果 |
|---|---|
| 花云三机批量（各 1.3M 账号队列） | 单号 9~13s，过盾 1329/1051、1046/1029 |
| beizhi 16 号全量签到 | **16/16**，单号 **13.4s**，总计 3.6 分钟 |
| 403 误判修复前 | 72 次空转，机器"全程报错" |
| 403 误判修复后 | 0 次误判，正常跑 170+ 条 |

**关键结论**：
- 内嵌 Turnstile 对机房 IP 容忍度高于全屏挑战
- 单号 13.4s 是当前最优（浏览器 0.6s + 导航 2.8s + 过盾 10s）
- 一号一盾一节点是批量唯一可行策略
