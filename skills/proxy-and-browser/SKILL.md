
---
name: proxy-and-browser
description: 出口与代理的使用纪律 + 浏览器自动化。专门解决「同一目标从不同出口看到完全相反结果」这类假阴性与假阳性：出口分流矩阵（本机直连 / 隔离环境 / 自建远程主机 / 代理池）、环境变量代理污染 TLS 的识别与显式关闭、302 只看最终落点的判据、代理池抓取→三层验活→分级→按需轮换、无头浏览器与 CDP 抓 SPA/截图/接口清单、验证码分诊四类与应对层级、多身份出口与环境隔离。适用：任何探测 / 验活 / 登录 / 下载 / 注册类任务「跑不通」「结果对不上」「整类同码」时的第一诊断入口。
whenToUse: 代理/出口/换IP/打不通/结果对不上 | 抓取/浏览器/验证码/指纹/隔离/轮换/登录态/无头 | socks5/http proxy/环境变量代理/trust_env/noproxy/302/SPA/headless/CDP/DOM/截图/抓接口/出口标签
role: ops
enabled: true
---

# 出口与代理纪律 + 浏览器自动化

一句话：**这类活 80% 的「失败」不是目标的问题，是出口和测量方式的问题。** 先把出口选对、把判据写死，再谈打不打得动。

边界：本技能只管「流量从哪个口出去、怎么验证出口没骗我、页面怎么渲染出来」。测绘语法、资产流水线、凭据分级、隧道分别归别的技能（见文末）。

---

## 流程方法

### 步骤 0：先给出出口标签（`EXIT_TAG`），再发第一个包

没有出口标签的结论一律无效。标签取值固定五种，写进每一条证据、每一次落库、每一份回报：

| `EXIT_TAG` | 含义 |
|---|---|
| `local` | 本机直连，未挂任何代理 |
| `local+proxy:[PROXY_URL]` | 本机经显式代理参数 |
| `vm` | 隔离环境（虚拟机 / 容器 / 沙箱），与宿主出口不同 |
| `remote:[EXIT_HOST]` | 自建远程主机（机房 IP） |
| `pool:[POOL_DIR]/<id>` | 代理池中某一条具体出口 |

**判据：任何「打不通 / 403 / 超时 / 整类 502」的结论，必须同时给出出口标签和至少一个反证出口。** 缺反证出口的只能写成「在 `EXIT_TAG` 下不可达」，不能写成「目标下线」。

### 步骤 1：出口分流矩阵（选错出口 = 白干）

| 出口 | 探测（端口/存活/指纹） | 验活（凭据/令牌） | 登录（后台/面板） | 下载（大文件/镜像/源码） | 注册（批量开户） |
|---|---|---|---|---|---|
| **本机直连** | 只单点低并发；目标与你在同一网络段时唯一正解 | 目标限「本国 IP 才通」时必用 | 会话要留本地时用 | 小文件、需与浏览器登录态同源时用 | 不建议（一机一口，第 3 个号就开始关联） |
| **隔离环境（VM/容器）** | **首选**：大批量扫描、需独立 TCP 栈与工具链 | 可用，但注意其出口可能仍是宿主 NAT（坑 11） | 可用（浏览器跑在隔离环境里） | 首选（脏文件不进主环境） | 可用，前提是每次重建快照 |
| **自建远程主机（机房 IP）** | 可用，但机房段常被整段拉黑，命中率低于住宅 | 目标只对「非本国 IP」开放时用 | 可用（固定 IP 便于白名单，也最容易被风控记住） | **首选**（带宽稳、可断点续传） | 差：机房 IP 注册通过率最低 |
| **代理池（HTTP/SOCKS5）** | 仅用于绕 per-IP 配额；发原始包的工具（masscan 类）**不支持代理** | 需 per-IP 限速时用 | 谨慎：多数免费出口已被目标标记 | 不建议（速度与完整性都不可控） | **唯一可行的大批量路线**，但必须一身份一出口 |
| **用户已登录的真实浏览器** | 只用于「必须登录才看得到」的面 | 确认凭据真能进后台 | **最真实**的登录判据来源 | 需登录态才能下的文件 | 不适用（真实身份不拿去批量注册） |

两条方向相反的硬规则（实测来源 `egress-and-measurement.md` §2 表）：**代码托管类的搜索 API 必须直连**（走代理 `SSL EOF` / `000`）；**代码托管类网页端、证书透明日志、代码搜索站必须走代理**。方向弄反的表现是「全 000 / 全 502」，不是「404」。

### 步骤 2：显式关闭环境代理（每个新入口都要关一次）

环境变量 `HTTP_PROXY` / `HTTPS_PROXY` / `ALL_PROXY` 一旦被客户端自动采纳，故障**不表现为 DNS 失败，而表现为超时 / 证书错误 / 握手失败**——这是把可用目标误判成下线的头号原因。实测（`b3-rules-constraints.md:96`，2026-11-30）：被默认采纳后，**854 台同类服务只 1 台判定命中，另一类 398/400 全返假 `502`**。

```python
import requests
s = requests.Session()
s.trust_env = False                               # ① 不读 HTTP_PROXY / HTTPS_PROXY / NO_PROXY
s.proxies = {"http": None, "https": None}         # ② 显式清空，防上层注入
s.headers.update({"Connection": "close"})         # ③ 不留 keep-alive，防连接表被占满
r = s.get("https://TARGET/", timeout=10, allow_redirects=False)
print(r.status_code, len(r.content), r.headers.get("Location"))
s.close()
```

```bash
curl -sS --noproxy '*'  --max-time 10 -o [RUNS_DIR]/page.html -w '%{http_code} %{size_download} %{redirect_url}\n' "https://TARGET/"
curl -sS --proxy "http://[PROXY_URL]"   --max-time 15 -o [RUNS_DIR]/page.html -w '%{http_code} %{size_download}\n' "https://TARGET/"
curl -sS --proxy "socks5h://[PROXY_URL]" --max-time 15 -o [RUNS_DIR]/page.html "https://TARGET/"
```

- `socks5h://` 让 **DNS 也在代理侧解析**，`socks5://` 只转发连接；目标有地域 DNS 分片时必须用 `h`，否则解析到的 IP 与出口不匹配。
- 关闭边界：只允许**命令级参数**与**单进程环境变量前缀**（`HTTP_PROXY=http://[PROXY_URL] curl ...`）。绝不写系统代理、不写 shell 启动文件、不改 `~/.curlrc` / `~/.wgetrc` / 包管理器代理 / 代理链工具全局配置——会污染本机所有任务的出口，事后极难定位。

### 步骤 3：可达性判定 —— 关掉重定向，只认最终落点

**判「是否可达」与判「业务是否成立」是两件事，用两套客户端配置。**

```bash
# A. 判可达 / 判状态码：禁止跟随重定向
curl -sS --noproxy '*' --max-redirs 0 --max-time 10 -D [RUNS_DIR]/head.txt -o [RUNS_DIR]/body.txt -w '%{http_code}\n' "https://TARGET/ENDPOINT"
# B. 判业务落点：允许跟随，但必须记录整条跳转链
curl -sSL --noproxy '*' --max-time 15 -o [RUNS_DIR]/final.html -w '%{http_code} %{url_effective} %{num_redirects}\n' "https://TARGET/ENDPOINT"
```

判据：`%{http_code}` 是**首跳**状态码，`%{url_effective}` 是**最终落点**。`302` + 落点在 `/login` → 该接口**未授权**，不是「可用」；`200` + 落点在门户首页/统一错误页 → 接口**不存在或已下线**，不是「命中」。客户端默认跟随重定向时（`urllib`、多数 SDK 的 `allow_redirects=True`），「302 → 登录页」会被跟成 `200 登录页`，于是整批「未授权接口」全是假的。

### 步骤 4：代理池运营 —— 抓取 → 三层验活 → 分级 → 按需轮换

定位先摆正：**免费/廉价代理池的作用是「降低被封风险」，不是「隐藏身份」。** 关键目标优先用自有出口或自建远程主机；免费出口可能记录流量，**不得承载凭据、Cookie、上传的载荷**。

```bash
# 多源合并去重（源站结构会变，正则每次先抽样核对）
curl -sS --noproxy '*' --max-time 20 "https://[LIST_SOURCE_1]" \
  | grep -oE '([0-9]{1,3}\.){3}[0-9]{1,3}:[0-9]{2,5}' > [POOL_DIR]/raw.txt
curl -sS --noproxy '*' --max-time 20 "https://[LIST_SOURCE_2]" \
  | grep -oE '([0-9]{1,3}\.){3}[0-9]{1,3}:[0-9]{2,5}' >> [POOL_DIR]/raw.txt
sort -u [POOL_DIR]/raw.txt -o [POOL_DIR]/raw.txt && wc -l [POOL_DIR]/raw.txt
```

| 层 | 验什么 | 判据 | 常见假象 |
|---|---|---|---|
| L1 可用性 | TCP 能不能连上 | 连接成功且耗时 < 3 s | 出口开了后面全挂；对 UDP/QUIC 类通道 L1 **恒假死** |
| L2 可用 | 能否完成**一次真实业务请求** | 目标页返回预期结构（JSON 含业务字段 / HTML 含预期标题），不是「状态码 200」 | 代理自带错误页也是 200（`REMOTE_ADDR = ...`、`200:51` 这类固定短串） |
| L3 高质量 | 目标风控认不认这条出口 | 同一请求连发 3 次：无验证码、无 403、无「异常流量」页；延迟稳定 | L2 过、L3 立刻被挑战页拦 = 「能通但不可用」 |

```python
# 三层验活骨架：并发 ≤16，全带超时，全 Connection: close
import concurrent.futures as cf, requests
def probe(proxy_url, target):
    s = requests.Session(); s.trust_env = False
    s.proxies = {"http": proxy_url, "https": proxy_url}
    s.headers.update({"Connection": "close"})
    out = {"proxy": proxy_url, "l1": False, "l2": False, "l3": False, "note": ""}
    try:
        r = s.get(target, timeout=6, allow_redirects=False)   # 判活阶段不跟随
        out["l1"] = True
        body = r.content[:4096]
        out["l2"] = r.status_code in (200, 301, 302, 401, 403) and len(body) > 512
        if r.status_code in (403, 429) or b"captcha" in body.lower():
            out["note"] = "l3_challenged"
        else:
            out["l3"] = out["l2"]
    except Exception as e:
        out["note"] = type(e).__name__
    finally:
        s.close()
    return out
with cf.ThreadPoolExecutor(max_workers=16) as ex:
    for row in ex.map(lambda p: probe(p, "https://TARGET/"), open(f"[POOL_DIR]/raw.txt").read().split()):
        print(row)
```

分级与轮换：入池只收 `l2 and l3`，只有 `l1` 的进「待观察」不进轮换；**目标不设 per-IP 限速时直连更稳**，代理只在必须绕配额时启用；**同一目标连续 3 次被封（403/429/挑战页）就放弃该目标**，换目标而不是继续换代理。台账见「状态机与字段 schema」。

### 步骤 5：浏览器自动化 —— 三条通道按「要不要登录态」选

| 通道 | 什么时候用 | 代价 |
|---|---|---|
| 无头浏览器命令行（dump-dom / screenshot / print-to-pdf） | 只要渲染后内容、截图、PDF；无需点击 | 无交互、无等待逻辑，靠 `--virtual-time-budget` 兜 |
| CDP 驱动（`--remote-debugging-port` + WebSocket） | 要执行 JS、注入、读 Cookie、操作多标签页 | 要自己管端口与标签页 |
| 用户真实浏览器（扩展 + 本地守护进程） | 必须带**真实登录态**、要过只有真人才过的交互 | 需图形会话、无头不可用；合成事件对验证码/银行控件无效 |

```bash
FLAGS="--headless=new --no-sandbox --disable-gpu --disable-dev-shm-usage --virtual-time-budget=8000 --no-proxy-server"
chrome $FLAGS --dump-dom "https://TARGET/" > [RUNS_DIR]/page.html
chrome $FLAGS --window-size=1440,900 --screenshot="[RUNS_DIR]/shot-$(date +%s).png" "https://TARGET/"
chrome $FLAGS --print-to-pdf="[RUNS_DIR]/page.pdf" "https://TARGET/"
chrome $FLAGS --user-data-dir="[RUNS_DIR]/prof-01" --dump-dom "https://TARGET/"    # 复用登录态
chrome --headless=new --remote-debugging-port=9223 --user-data-dir="[RUNS_DIR]/prof-01" "https://TARGET/" &
curl -sS --noproxy '*' http://127.0.0.1:9223/json | python3 -m json.tool          # 能列标签页才算通
```

`--virtual-time-budget=8000` 是「等 SPA 渲染」的可靠手段（8 s 为实测下限，慢站给 15000）；`--no-proxy-server` **必须显式加**（无头浏览器继承系统代理，境内目标经代理直接 502）；`--user-data-dir` 指到独立目录 = 独立 Cookie 罐，**一个身份一个目录**；`--no-sandbox` 只用于一次性演练环境。CDP 里取 `type == "page"` 的 `webSocketDebuggerUrl` 连上后可用 `Runtime.evaluate` 跑任意 JS（读 `document.body.innerText`、`performance.getEntriesByType("resource")`、`Network.getAllCookies`）。

有交互的通道（会话句柄 `-s=<name>`，`--persistent --profile` 才是持久登录态）：

```bash
npx --yes @playwright/cli@latest -s=recon1 open --browser chromium "https://TARGET/"
npx --yes @playwright/cli@latest -s=recon1 snapshot
npx --yes @playwright/cli@latest -s=recon1 eval "() => document.title"
npx --yes @playwright/cli@latest -s=recon1 click "@e5"
npx --yes @playwright/cli@latest -s=recon1 fill "@e7" "USER_PLACEHOLDER"
npx --yes @playwright/cli@latest -s=recon1 screenshot --path "[RUNS_DIR]/pw.png"
```

抓接口清单（渲染后 DOM + 页面引用的全部 JS，双路抽取再合并去重）：

```bash
RE='["'"'"'](/(api|rest|v[0-9]|admin|user|order|upload|file)[A-Za-z0-9_\-/{}.:]{0,80})["'"'"']'
grep -oE "$RE" [RUNS_DIR]/page.html | tr -d '"'"'"'"' | sort -u >  [RUNS_DIR]/ifaces.txt
grep -oE 'src="[^"]+\.js[^"]*"' [RUNS_DIR]/page.html | cut -d'"' -f2 | sort -u > [RUNS_DIR]/js.txt
while read -r u; do curl -sS --noproxy '*' --max-time 20 "$u" >> [RUNS_DIR]/js-all.js; done < [RUNS_DIR]/js.txt
grep -oE "$RE" [RUNS_DIR]/js-all.js | tr -d '"'"'"'"' | sort -u >> [RUNS_DIR]/ifaces.txt
sort -u [RUNS_DIR]/ifaces.txt -o [RUNS_DIR]/ifaces.txt
```

### 步骤 6：浏览器侧 vs API 侧 —— 不一致时以「会话内实测」为准

1. **浏览器侧**：真实登录态下点到那个页面，截图 + 抓渲染后 DOM，记下「能看到什么、按钮是否可点、请求带了哪些头」。
2. **API 侧**：把浏览器发出的请求原样重放（同 URL、同方法、同 Content-Type、同 Cookie/Token），只删掉一个变量（如权限头）。
3. **对照**：两侧都成功 → 服务端无鉴权；浏览器拦 / API 通 → 客户端限制、服务端漏检（高价值）；浏览器通 / API 403 → 多半漏了浏览器自动带的头或 CSRF 令牌，补齐再判。
4. **落盘**：原始请求 + 原始响应 + 最终落点 + 出口标签，四项都记，否则无法复现。

判据：**以会话内实测为准，不以文档、不以「页面上看起来没入口」为准。** 两侧差异本身就是要在报告里写清的证据。

### 步骤 7：验证码 / 人机验证 —— 先分诊，再选层级

| 类型 | 识别信号 | 隐藏字段 | 应对层级（由便宜到贵） |
|---|---|---|---|
| 图形验证码 | `<img>` 指向 captcha 接口，4–6 位字符 | 随表单字段 | ① 本地视觉模型识图（图片放大 4 倍）② 打码平台兜底 |
| Cloudflare Turnstile | iframe 指向 `challenges.cloudflare.com` | `input[name="cf-turnstile-response"]` | ① 换干净出口（很多站点只对脏 IP 出挑战）② 打码平台取 token 后 CDP 注入 |
| hCaptcha | 资源域 `newassets.hcaptcha.com` | `textarea[name="h-captcha-response"]` | 同上；不可见模式带 `invisible=1` |
| reCAPTCHA v2/v3 | 资源域 `www.google.com/recaptcha` | `g-recaptcha-response` | v3 带 `version=v3` 与 `action` |

sitekey 取法：`[data-sitekey]` 属性、iframe `src` 里的 `k=` / `sitekey=`，或 CDP 里 `[...document.querySelectorAll('[data-sitekey]')]`。注入必须用原生 setter（否则 React/Vue 提交时字段被清空）：

```js
const el = document.querySelector('input[name="cf-turnstile-response"]');
const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
set.call(el, TOKEN);
el.dispatchEvent(new Event('input',  { bubbles: true }));
el.dispatchEvent(new Event('change', { bubbles: true }));
```

实测数字（`captcha-solver-inject/SKILL.md` L38–L49、L97）：图片放大 4 倍后识图准确率 **~90%**（放大前「经常错」）；多数站点 token **60 s 过期、同码约 6 次有效**；打码平台 token **~120 s**；Turnstile 单次约 **$0.001~0.003**。纪律：token 一次性，**注入后立刻提交**；**别急着 `reset()`**（部分实现会清掉刚写入的值，先 set + dispatch 并回读确认，卡住才 reset）；**token 不写日志**（按 token 计费，泄露等于送人）。

### 步骤 8：身份与环境隔离（原则 + 判据，不绑工具品牌）

1. **一个身份 = 一个出口 + 一个浏览器 profile + 一个 Cookie 罐**；任何两处复用都会形成可判定的关联边（同 IP 多账号、同指纹多账号、同 Cookie 罐多账号）。
2. **出口按 ASN / /24 段分层轮换，不按单 IP 抖动**：同一 /24 里换 5 个 IP，在风控眼里仍是同一来源。
3. **环境指纹要比出口更慢地变**：时区、语言、字体集、分辨率、UA 主版本保持一致；只有该变的才变。指纹与出口同时剧烈变化 = 最典型的自动化特征。
4. **同一身份的操作节奏保持人类尺度**：动作之间留间隔；批量动作在同一出口上串行，不并发。

| 观测 | 含义 | 处置 |
|---|---|---|
| 新身份首次请求就被挑战 | 出口已被目标标记（L3 不合格） | 换出口层级，不是换单 IP |
| 多个身份在同一出口上先后被冻结 | 出口与身份已绑定 | 该出口退役，相关身份全部降级为「不可信」 |
| 同出口不同 profile 都触发同一验证码 | 目标按 IP 出挑战 | 优先解决出口，不用解验证码硬顶 |
| 换了出口仍同一天内被封 | 指纹在关联 | 冻结该组身份，重建环境模板 |

### 步骤 9：收口复验（每条结论过一遍）

① 这条结论的 `EXIT_TAG` 是什么？② 判据是结构性的（JSON + 业务字段）还是「状态码 200」？后者作废。③ 客户端会不会自动跟 302？跟了的话 `url_effective` 落在哪？④ 空响应/超时重试取证了吗（高丢包站点常有 30%~40% 空体）？⑤ 有没有第二个出口的反证？没有就写「在 X 出口下不可达」。⑥ 库里有没有旧判据写进去的假命中（该置 `false-positive` 的置掉）？

---

## 成功经验

1. **「会变的字段自证」是排除假回包最省力的手段**：响应里只要有一个稳定递增的量（`uptime`、`totalRequests`、`last_active`、`Date`、`X-Request-Id`、业务计数器），连采三轮看是否单调变化，即可一次性排除静态模板 / CDN 缓存 / 链路注入。实测样本：`uptime` 1184054 → 1184223 → 1184267 判为活进程；三轮完全一致按缓存/桩处理（`egress-and-measurement.md` §2.3）。
2. **阳性对照是通用假阴性消除器**：批量任务先塞一条**已知成功**的样本走同一通道。对照 200 → 其余判定可信；对照也失败 → 先修通道，不许判目标死。实测：已知有效的令牌在 5 个出口逐一返 200，才敢把 75 个候选的 401 判成「真被吊销」（`b3-rules-constraints.md:85`）。
3. **「整类同码」= 先怀疑自己**：整批 502 / 整批超时 / 整批拒绝时，抽 3 台用最裸手段（`--noproxy '*'` + 裸 curl）复测；结果不一致就是己方出口问题（`b3-rules-constraints.md:97`）。
4. **出口筛选可用一个廉价端点批量做**：对每个候选出口打一个只需「链路通、未被地域封锁」的鉴权端点，`401` 即说明通。实测 60 个候选节点探同一端点，**33 个返 401 = 可用出口**（`a2a-grammar-and-keys.md:140`）。
5. **接口清单双路抽取**比只抓 DOM 多出 30%~50% 路径（路径多来自打包后的 JS 常量）。正则见步骤 5。
6. **结构性判据模板可直接抄**：`命中 = 响应体是 JSON 且含业务字段（auth_data / "success":true / data 数组非空）`；`不是命中 = 200 + 空体 / 200 + 代理错误页 / 502 + 空体`（`egress-and-measurement.md` §2.2）。
7. **无头抓登录态**：`--user-data-dir` 指向固定目录，首次界面登录一次，之后同目录打开即已登录，省掉每次重放 Cookie。
8. **先抽接口再截图**：接口逐条 `curl` 对比鉴权差异比在页面上点更快出结论；截图只用于报告留证。
9. **落库节奏前置**：长任务前 5 分钟先产出「查库 → 验证 → 落库」完整闭环再扩大。实测子智能体常在 5–10 分钟内被强制终止且无收尾消息（`egress-and-measurement.md` §9），不先落库等于整轮白跑。

---

## 失败经验与坑

> 每条：**现象 → 根因 → 正确做法**。带「实测」的是真跑翻过的。

**坑 1｜环境变量代理污染 TLS** 现象：整批请求超时 / 证书错误 / 握手失败，ping 与 DNS 都正常，于是判定「目标下线」。根因：客户端默认 `trust_env=True` 把 `HTTP_PROXY` / `HTTPS_PROXY` 采纳为 TLS 隧道出口，握手在代理侧失败；**故障不表现为 DNS 解析失败**，故极易误判（实测 2026-11-30：854 台同类服务只 1 台判定命中，另一类 398/400 全返假 502，`b3-rules-constraints.md:96`）。
→ 正确做法：脚本头两行 `trust_env=False` + `proxies={"http":None,"https":None}`；curl 一律 `--noproxy '*'`；**每换一个入口（隔离环境 / 子进程 / 后台作业 / 浏览器）都重新关一次**，环境变量会被继承。

**坑 2｜「关了还是不行」** 现象：加了 `--noproxy` 仍走代理；根因：`NO_PROXY` 只对部分客户端生效，某些客户端优先读 `ALL_PROXY`，容器/子进程继承另一套变量；→ 三个变量一起清，并用 `curl -v` 看实际连接的对端地址是不是代理端口——**看连接目标，不看自己有没有设参数**。
**坑 3｜只看状态码不看最终落点** 现象：批量扫出上百个「200 可用接口」；根因：客户端自动跟随重定向，`302 → /login` 被跟成 `200 登录页`，或 `200` 落在门户首页/统一错误页；→ 判状态码用 `--max-redirs 0` / `allow_redirects=False`，判业务必须同时看 `%{url_effective}` 与 `%{num_redirects}` 并写进证据。
**坑 4｜代理错误页也是 200** 现象：首轮报「21 条命中」，复核后 20 条是代理自带错误页；根因：判据写成「状态码 200 就算」，而代理失败页与网关自定义页都返 200，正文是 `REMOTE_ADDR = ...` / `200:51` 这类固定短串；→ 结构性判据，**新判据先在 5 条样本上人工看 body 再上量**，已按错判据入库的回溯置 `false-positive`。
**坑 5｜TCP 连得上 ≠ 代理可用** 现象：验活脚本「status==200 才留」，池里 300 条，能完成业务请求的不到 1/10；根因：只做 L1，没做 L2（业务结构）与 L3（风控档位），代理错误页、目标重定向页都能让 L1 变绿；→ 三层分开记录，入池只收 `l2 and l3`；**对 UDP/QUIC 类通道 L1 恒假死**（TCP 探针 0/23 有效），必须换协议层探针。
**坑 6｜一个 401，两种相反含义** 现象：验出口的脚本把可用出口判死，验凭据的脚本把活网关判「无效」；根因：验凭据时 `401` = 网关活着但凭据不对，验出口时 `401` = 出口能到目标；→ 按用途分脚本、分判据字典，不要一个函数两头用（`a2a-grammar-and-keys.md:141`、`b3-rules-constraints.md:825`）。
**坑 7｜境内目标走境外代理** 现象：目标全返 502 / 505，换回直连立刻正常；根因：拿到的是代理自己生成的假响应，不是目标响应；→ 境内目标直连或走境内出口，境外目标才走境外出口，方向弄反的表现是「整类 502」。

**坑 8｜带代理的命令行引号与重定向跨平台差异** 现象：同一条 `--proxy` 命令在 Linux 能跑，在 Windows 里参数被截断或报「无法解析」。根因：bash 的单引号是硬引用；Windows 的 cmd 不认单引号（当字面字符），且 `&` `|` `^` `%` 无论引号内外都有额外预处理；PowerShell 还会先解析 `$` 与反引号。
→ 正确做法：代理串一律用**双引号**并整体加引号；含 `&`、`%`、`$` 的串写进配置文件由客户端读取（`curl -K proxy.cfg`），不要内联。

```bash
# Linux / macOS
curl -sS --proxy "http://[PROXY_URL]" --max-time 15 "https://TARGET/" -o [RUNS_DIR]/out.html
```

```bat
rem Windows (cmd / PowerShell)
curl -sS --proxy "http://[PROXY_URL]" --max-time 15 "https://TARGET/" -o [RUNS_DIR]/out.html
rem 含 & 或 % 时改用配置文件：curl -K proxy.cfg
```

重定向语义两平台相同（`>` 覆盖、`>>` 追加）；真正差异是**空设备名与换行**——跨平台脚本不要依赖空设备，统一 `-o` 落文件；读文本按 `utf-8` + `errors='replace'` 兜底。

**坑 9｜改全局代理配置** 现象：任务跑完其它任务全部异常，或重启后一切照旧错；根因：代理被写进系统代理 / shell 启动文件 / 包管理器配置 / 代理链工具全局配置，污染是全局且持久的；→ 只用命令级参数；代理链工具必须 `-f` 指向 `[RUNS_DIR]` 下的临时配置、用完删除；不写路由表、不改 DNS 配置、不动系统网络。
**坑 10｜代理链工具只代理 TCP** 现象：Kerberos 认证、部分反弹连接全部失败；根因：这类工具只接管 TCP，UDP 走原路；→ UDP 相关协议改用端口映射型隧道，「TCP 通、UDP 全灭」时先想到这条。
**坑 11｜隔离环境的出口仍是宿主 NAT** 现象：以为换到隔离环境就换了出口，实测出口 IP 一模一样；根因：NAT 下虚拟机出网流量经宿主网络栈，**与宿主共享同一临时端口池与同一公网出口**；→ 要真换出口用桥接或独立公网出口，NAT 模式下 VM 内扫描同样消耗宿主连接表。

**坑 12｜无上限并发把通道打崩** 现象：跑着跑着所有请求随机失败，报「缓冲区空间不足 / 队列已满」。根因：短连接打满本机连接表（实测涨到 28,863 条，其中虚拟化进程名下 12,963 条），之后**所有程序**都建不了新连接。
→ 正确做法：单进程并发 ≤16、同目标 ≤16、全进程合计 ≤100、每秒新建 ≤200；连续跑 30 分钟插 60 秒冷却；批量目标每片 ≤200 个、片间 sleep 30。抓页面三件套：`Connection: close`、`with sess.get(...) as r:`、线程退出 `sess.close()`。

**坑 13｜无头浏览器偷偷走系统代理** 现象：命令行 curl 正常，无头浏览器全部 502 / 超时。根因：浏览器读系统/环境代理设置，不读你 curl 的参数。
→ 正确做法：显式 `--no-proxy-server`（或 `--proxy-server=` 指定）；真实浏览器通道同理，先确认它的代理设置。
**坑 14｜把「任意路径都返回同一份 HTML」当页面正常** 现象：抓 20 个路径内容长度全一样，误判成「站点存在且是 SPA」。根因：SPA 兜底路由 / 软 404 / WAF 挑战页都会对任意路径返回同一份 HTML。
→ 正确做法：**随机路径对照**——请求一个必然不存在的随机串，与目标路径的渲染后 DOM 比对（长度、标题、关键节点、`<script>` 列表）；一致即兜底页，该路径不算存在。
**坑 15｜浏览器侧与 API 侧结论混用** 现象：页面上没入口就写「功能不存在」；API 返 200 就写「越权成功」。根因：没做对照，也没做二次读取。
→ 正确做法：两侧各测一遍并记录差异；`200` 只是线索，必须再发一次**独立读取**（换会话/换身份）证明状态真变了或有数据真出来了。
**坑 16｜登录态靠 Cookie 手抄** 现象：手工粘 Cookie 后请求时好时坏，隔一会儿全 401。根因：Cookie 有 `HttpOnly` / `SameSite` / 短时效，手抄会漏字段、会过期。
→ 正确做法：用 `--user-data-dir` 持久 profile，或经 CDP `Network.getAllCookies` 整包导出并带时间戳；**导出物按凭据处理**，不写日志、不进资产库。
**坑 17｜验证码注入后字段变空** 现象：注入回显 `{injected:1}`，提交时后端说「请完成验证」。根因：React/Vue 受控组件监听原生 setter，直接 `el.value = token` 不触发框架 onChange，提交时被内部 state 覆盖回空。
→ 正确做法：原生 setter + `input`/`change` 双事件；注入后立刻回读 `el.value` 确认还在；token 有 60 s 级时效，注入后马上提交。
**坑 18｜急着 reset 验证码组件** 现象：第一次注入成功，reset 后 token 消失，反复失败。根因：部分实现 `reset()` 会清空已写入的响应字段。
→ 正确做法：先 set + dispatch 并确认字段仍在，确实卡住才 reset 重注入。
**坑 19｜工具同名陷阱** 现象：命令能跑但参数全不认。根因：系统里存在同名不同实现的二进制（典型：同名 HTTP 客户端库 CLI 与扫描器，参数体系完全不同）。
→ 正确做法：调用前用 `command -v` / `where` 确认路径与来源；跨工具统一用带发行方前缀的名字或绝对路径调用。
**坑 20｜用裸关键词做统计** 现象：统计出 2108 条「文件不存在」，抽原文发现 93% 是正常输出里恰好含这几个字。根因：匹配的是「报错词汇」而不是「报错形态」。
→ 正确做法：匹配结构化签名（`Traceback (most recent call last)`、`XxxError:`、`not recognized as an`）；统计前先抽 20 条原文看形态；**数量级差 ≥10 倍即口径错了**（2108 vs 139，`egress-and-measurement.md` §7）。

**坑 21｜空响应直接当结论** 现象：一批请求 30%~40% 返回空体，于是判「该用户不存在 / 该接口无效」。根因：高丢包链路、目标限流、代理截断都会产生空体。
→ 正确做法：空体一律**重试取证**（≥2 次，间隔递增），仍空才记 `EMPTY_OR_MALFORMED_RESPONSE` 并注明出口标签。

**坑 22｜单点真实就采信整站** 现象：某 IP 上一个服务确实真，于是把同 IP 其它端口/路径的响应全部当真；根因：把「环境真实性」当成了「资产真实性」，构造环境常混一个真服务抬可信度；→ 同一 IP 的每个资产独立判定，一个真响应只证明它自己。
**坑 23｜免费代理承载敏感流量** 现象：登录成功、上传成功，之后账号被封、会话被劫；根因：免费出口可能记录或改写流量，凭据与 Cookie 全程可见；→ 凭据、Cookie、上传载荷一律走自有出口或自建主机，免费池只用于「不需要身份」的探测与下载。
**坑 24｜用代理池打凭据爆破** 现象：撞了 30 个号，全站账号集体锁定；根因：代理掩盖来源，掩盖不了「同一目标短时间大量失败」这一行为特征，且多数面板有账号级锁定；→ 爆破前先确认锁定策略（几次失败锁定、锁多久），把阈值写进脚本上限，**触发前主动停手**，代理池在这里只分摊 per-IP 配额，不绕过账号策略。

---

## 语法扩散 —— 分流与判据的扩散方法

不是「更多 payload」，是**换维度**：一个出口跑不通时按三个正交维度各换一次，而不是在同一维度上反复重试。

### 维度一：换出口（客户端与判据不变）

固定命令、固定判据，只换 `EXIT_TAG`，按「最便宜 → 最贵」：① `local` 与 `local+proxy` 互换（验证方向是否反了）→ ② `vm`（独立网络栈与工具链）→ ③ `remote`（换 ASN，不只换 IP）→ ④ 最后才上 `pool`（引入不可控变量最多）。

```bash
for p in "" "http://[PROXY_URL_1]" "socks5h://[PROXY_URL_2]"; do
  if [ -z "$p" ]; then
    curl -sS --noproxy '*'  --max-time 12 -o [RUNS_DIR]/b.$$ -w "direct %{http_code} %{size_download}\n" "https://TARGET/"
  else
    curl -sS --proxy "$p"   --max-time 12 -o [RUNS_DIR]/b.$$ -w "$p %{http_code} %{size_download}\n" "https://TARGET/"
  fi
done
```

判读：只有一个出口失败 → 该出口被目标区别对待（封禁/地域/风控），结论写成「在 X 出口下不可达」；全部失败但 DNS 正常 → 去维度二。

### 维度二：换客户端（出口与判据不变）

同一出口、同一 URL，三种客户端各打一次：`curl`（最裸，不吃任何配置）→ Python `requests`（显式 `trust_env=False`）→ 无头浏览器（渲染后 DOM）。不一致时：`curl` 通 Python 不通 → 脚本层代理/超时/证书配置（坑 1、坑 2）；两者都通浏览器不通 → 浏览器代理设置或渲染等待（坑 13、坑 14）；三者都 200 但内容不同 → 存在按 UA/语言差异化响应，三份 body 都留下比对。

### 维度三：换判据（出口与客户端不变）

判据四级阶梯，逐级升级直到结论稳定：① **状态码**（最弱，`200` 什么都不说明）→ ② **最终落点**（是否跳到登录页/错误页）→ ③ **结构字段**（JSON 含业务字段 / HTML 含预期标题 / 响应头含目标独有的头）→ ④ **自证量**（含会变的字段，连采三轮单调变化）。任一级出现矛盾以更高级为准；**四级都没过不许下「可用」的结论**。

### 一条判据跨出口复验的模板

```bash
for tag in local proxy remote; do
  case $tag in
    local)  C="curl -sS --noproxy '*'" ;;
    proxy)  C="curl -sS --proxy http://[PROXY_URL]" ;;
    remote) C="curl -sS --proxy socks5h://[PROXY_URL_2]" ;;
  esac
  $C --max-time 15 -D "[RUNS_DIR]/h.$tag" -o "[RUNS_DIR]/b.$tag" "https://TARGET/ENDPOINT"
  printf '%s %s\n' "$tag" "$(wc -c < "[RUNS_DIR]/b.$tag")"
done
sha1sum [RUNS_DIR]/b.local [RUNS_DIR]/b.proxy [RUNS_DIR]/b.remote
```

| 三出口结果 | 结论 |
|---|---|
| 一致（同结构字段、同语义） | 目标是这个事实，可写结论 |
| 一异二同 | 该出口被污染或被区别对待；以二同为准，并记录该出口异常 |
| 全不同 | 判据本身不成立（多半是动态页/随机令牌），回维度三升级判据 |
| 全空体 | 通道问题（坑 21），不许判目标死 |

### 扩散到新场景的三种改法

① **换协议**：`http://` 换 `socks5h://`（DNS 走代理），有地域 DNS 分片时必须 `h`。② **换目标类型**：把判活靶从网站首页换成一个**只验链路**的端点（会返 401 的鉴权接口最省事），避免把业务状态混进可达性判定。③ **换身份载体**：把「出口」从单 IP 升级为「出口 + profile + 时区/语言」，判据随之升级为「同出口不同 profile 是否触发同一挑战」。

---

## 判据与阈值总表

| # | 判据 | 阈值 · 含义 |
|---|---|---|
| 1 | 出口标签覆盖率 | 每条结论 100% 带 `EXIT_TAG`；缺标签的结论作废 |
| 2 | 「不可达」结论的最低证据 | 1 个出口 + 1 个反证出口；只有单出口时只能写「在 X 出口下不可达」 |
| 3 | 环境代理关闭 | `trust_env=False` + `proxies={http:None,https:None}` + `--noproxy '*'`，三处入口各关一次 |
| 4 | 判状态码时跟随重定向 | 必须关（`--max-redirs 0` / `allow_redirects=False`）；跟随时必须记 `url_effective` |
| 5 | 新判据上量前抽样 | ≥5 条人工看 body（实测口径：首轮 21 条命中里 20 条是假页） |
| 6 | 命中判据 | JSON + 业务字段；`200 + 空体` / `200 + 代理错误页` / `502 + 空体` 一律不算 |
| 7 | 代理池入池门槛 | `l2 and l3` 才入轮换队列；只有 `l1` 进「待观察」 |
| 8 | 验活超时 | 单请求 6 s（池）/ 10–15 s（业务）；每条命令必带超时 |
| 9 | 连续被封放弃阈值 | 同一目标连续 3 次 403/429/挑战页 → 放弃该目标 |
| 10 | 并发预算 | 单进程 ≤16，同目标 ≤16，合计 ≤100，每秒新建 ≤200 |
| 11 | 运行节奏 | 单进程连续 30 分钟 → 插 60 秒冷却；批量每片 ≤200 个目标，片间 sleep 30 |
| 13 | 连接表告警 | 连接数 ≥2500 降速；≥8000 视为必崩线，立即停手 |
| 14 | 空响应处置 | 重试 ≥2 次（间隔递增）后仍空才记「空体」，并注明出口 |
| 15 | 浏览器渲染等待 | `--virtual-time-budget` 8000 ms 起（慢站 15000） |
| 16 | SPA 兜底对照 | 随机路径 vs 目标路径，渲染后 DOM 长度/标题/`<script>` 列表比对，一致即判兜底 |
| 17 | 验证码 token 时效 | 多数站点 60 s / 同码约 6 次；打码平台 token ~120 s；注入后立即提交 |
| 18 | 图形验证码放大倍数 | 4 倍（实测准确率 → ~90%） |
| 19 | 计数口径校验 | 数量级差 ≥10 倍即判口径错误，回抽样重写签名 |
| 20 | 身份隔离粒度 | 1 身份 = 1 出口 + 1 profile + 1 Cookie 罐；出口按 ASN / /24 段轮换 |

---

## 状态机与字段 schema

### 代理池条目状态机

```text
DISCOVERED ──解析成功──> CANDIDATE ──TCP 通──> TCP_OK ──业务请求结构对──> HTTP_OK
     │ 解析失败             │ TCP 不通             │ 结构不符/空体              │ 风控挑战
     ▼                       ▼                      ▼                          ▼
 PARSE_ERROR              DEAD            EMPTY_OR_MALFORMED            RATE_LIMITED
                                                                             │ 冷却后复测通过
                                                                             ▼
                                                       QUALIFIED ──> IN_ROTATION ──连续失败──> RETIRED
```

纪律：`TCP_OK → HTTP_OK` 必须有一次**真实业务请求**的结构判据，不允许「任意 200」跳级；`RATE_LIMITED` 是**可恢复态**不是死亡（冷却 10 分钟复测，仍挑战才降 `DEAD`）；`QUALIFIED` 只说明这条出口自身合格，**入轮换还要看目标是否真需要 per-IP 轮换**；`RETIRED` 保留审计记录不删除，同一地址再次被发现时从 `CANDIDATE` 重走。

### 代理池台账字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` / `protocol` | string / enum | `id = <protocol>-<host>-<port>` 稳定键；`http` / `https` / `socks5` / `socks5h` |
| `addr` / `exit_tag` | string | `[PROXY_URL]` 占位或实际 `host:port`；`pool:[POOL_DIR]/<id>` |
| `l1_tcp` / `l1_ms` | bool / int | 连通性与握手耗时（ms） |
| `l2_biz` / `l3_quality` | bool / enum | 业务结构是否成立；`ok` / `challenged` / `blocked` / `unknown` |
| `state` | enum | 状态机取值 |
| `reason_code` | string | `TCP_REFUSED` / `TLS_HANDSHAKE_FAILED` / `EMPTY_BODY` / `CHALLENGE_PAGE` / `RATE_LIMITED` / `PROXY_ERROR_PAGE` |
| `first_seen` / `last_ok` | ISO8601 | 首见时间与最近一次 L2 通过时间 |
| `success` / `fail` | int | 累计成功/失败次数（用于排序与退役） |
| `asn` / `country` | string | 出口归属，**按 ASN / /24 判断是否「同一来源」** |
| `target_scope` | list | 这条出口对哪些目标验证通过（同一出口对不同目标质量不同） |
| `note` | string | 必写「在哪一步因什么失败」 |

### 出口标签 schema（所有证据共用）

| 字段 | 取值 | 必填 |
|---|---|---|
| `exit_tag` | 见步骤 0 五种 | 是 |
| `client` | `curl` / `python` / `browser` / `cdp` | 是 |
| `follow_redirect` | `true` / `false` | 是（判状态码场景必须 `false`） |
| `final_url` | 最终落点 | 跟随重定向时必填 |
| `http_status` / `bytes` | 首跳状态码 / 响应字节数 | 是 |
| `judge_level` | `status` / `final_url` / `structure` / `self_proof` | 是（对应判据阶梯） |
| `counter_evidence` | 反证出口的 `exit_tag` | 「不可达」结论必填 |

### 浏览器会话字段

`profile_dir`（独立目录，一身份一个）、`session_id`（会话句柄）、`cdp_port`（`/json` 能列标签页才算通）、`render_budget_ms`（`--virtual-time-budget` 实际值）、`logged_in`（**按实测页面元素判定，不按 Cookie 存在判定**）、`artifacts`（截图/DOM/PDF 落盘路径）。

---

## 矛盾与过时

1. **「TCP connect 判活」只能当 L1。** 与另一处的实测结论存在张力：对 UDP/QUIC 类通道 TCP 探针 **0/23 全假死**，对前置 CDN 节点 **245/245 全假活**。结论：TCP 只做第一层筛，不许单独作为「可用」判据（`a3-subscription-panel-ops.md:392`）。
2. **免费代理池的「匿名」定位已修正**：原文措辞易被读成「隐藏身份」，正确口径是「降低被封风险」，且不得承载凭据类流量（`cn-proxy-pool.md` §1/§4）。
3. **同一个 `401` 有两种相反语义**（验凭据 vs 验出口）；已知某脚本仍把 401 一律判 `DEAD`，属缺陷，须按用途分脚本（`a2a-grammar-and-keys.md:825`）。
4. **「状态码 200 即命中」已证伪**，替换为结构性判据；旧台账里按 200 记的命中应回溯复核。
5. **旧文里的真实出口地址与本地端口已全部占位化**为 `[PROXY_URL]` / `[EXIT_HOST]` / `[POOL_DIR]`；照抄旧地址会打到别人的机器或已失效的中转。
6. **`--no-sandbox` 适用范围收窄**：仅用于一次性演练环境；带登录态的真实浏览器通道不要加。
7. **「子智能体 5–10 分钟被强制终止」依赖具体运行环境**；若当前环境不再掐会话，「先落库再扩大」仍作为效率纪律保留。

---

## 相关技能

- `egress-and-measurement` —— 同题；那份给分流矩阵与事故数字，本文给可执行流程与状态机。冲突以本文的判据阶梯为准。
- `cn-proxy-pool` —— 国内免费代理池的抓取源与铁规则禁止表；本文只保留方法与纪律，源站与正则需现场核对。
- `browser-automation` —— 无头浏览器与交互通道的命令细节；本文压成「按要不要登录态选通道」的决策表。
- `captcha-solver-inject` —— 打码平台脚本与 CDP 注入实现；本文只给分诊表与层级选择。
- `kimi-webbridge` —— 驱动用户真实浏览器的具体通道；本文只把它列为「必须真实登录态」时的第三选择。
- **不在本技能范围**：测绘语法与表达式扩散 → `recon-grammar`；资产铺面流水线（子域→存活→指纹→URL 收集）→ `recon-pipeline`；凭据/令牌验活分级 → `credential-pool-ops`；隧道与内网横向 → `tunnel-and-lateral`。
