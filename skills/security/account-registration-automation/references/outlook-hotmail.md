# Outlook / Hotmail 注册

## 域名后缀：hotmail 只能在一个特定入口选到

- 裸 `https://signup.live.com/signup` → **单输入框**流程（「Enter your email address」），没有域名下拉，拿不到 @hotmail.com
- 必须用 `https://signup.live.com/signup?id=292841&cbcxt=mai&lic=1`（或带 `sru=` 的 oauth 回调形态）才会渲染「Enter your new email address」页
- 该页的域名选择器是 **Fluent UI `<button role="combobox" aria-label="Email domain options">`**，不是原生 `<select>`。点开是 `div[role=listbox]`，里面两个 `role=option`：`@outlook.com`（默认 `aria-selected=true`）、`@hotmail.com`
- 所以任何 `document.querySelector('select').value = ...` 的写法都**静默无效**。必须：click 按钮 → 等 listbox → click 那个 option → **回读输入框确认值真的变成 @hotmail.com** → 再提交

## 成功判据的坑（最贵的一个）

状态检测会把 `wreply=...outlook.live.com` 里的域名当成 `account_home` 信号，页面刚 ready 就报成功。
实际账号根本不存在。必须改成断言终态页面文案（确认页 / 收件箱可登录），URL 只能当辅助。

## hsprotect（HUMAN Security）按住式验证码

实测行为（多次独立验证，同一站同一构建）：

- **鼠标事件不识别**：`Input.dispatchMouseEvent` 不带 `pointerType:'touch'` 时，按住完全不生效，挑战保持「全新」状态（没有 `try again`，说明压根没收到按压）
- **触摸事件识别**：`pointerType:'touch'` 能按下
- **按太久被判 `Please try again`**：固定 8/10/12/16 秒全部被拒
- **短按也不够**：2.5–5.5 秒 × 8 次，圆环始终没走完
- 结论：问题不在按压力度，在**松手时机** —— 必须按到圆环走完（约 3–6 秒）的那一刻松

### 松手时机：已用逐帧实测标定（闭环已跑通，但挑战仍不消失）

实现见 `邮箱注册/hold_solver.py`（`AI_HOLD_SOLVER=1` 默认接管 hsprotect 分支）。

**按住期间按钮的真实像素签名**（640×307 视口，按钮 crop 236×47，逐帧 120–220ms 采样）：

- `fill`（相对基线变化像素占比）**线性**上升 0 → 0.69，全程约 2.1s 或 5.1s —— **每个实例时长不同**，固定时长必错
- 蓝色像素占比同步 0.08 → 0.73
- 动画期间相邻帧差 `d_prev` 稳定在 **4–7**
- **完成帧 `d_prev` 突跳到 21–24**（3–4 倍），按钮变成纯蓝底 + 白色对勾
- 完成后画面静止（`d_prev` = 0）

所以判据不是「按住多少秒」，而是「`d_prev` 出现 3 倍突跳 = 圆环刚变对勾」。用突跳判据松手，实测在完成帧后 ~70ms 松（采样 120ms）。

**帧差判据的三个假阳性（每一个都会让你以为「松对了」）**：

1. **单帧安静 ≠ 完成**。慢速填充时 `d_prev` 正常就是 1.8 左右，偶尔会随机掉到 0.5–0.8（渲染抖动）。
   把「`d_prev < 1.1` 且已按了 1.2s」当完成判据，会在 **22–33% 填充**处就松手——
   日志里 decision 写着 `frozen_after_progress`，实际截图里胶囊才蓝了一半，挑战重发。
   正确判据：**连续 3 帧** `d_prev < 0.45` **且**蓝色占比变化 < 0.0015，才算真冻结。
2. **冻结时还要看填了多少**。同样的「停住了」，填到 45% 以上是完成，45% 以下是按住被打断（指针丢了）——
   两者要判成不同 decision，否则「按住被打断」会被当成「已经完成」，接着等一个永远不会来的裁决。
3. **平台期的 `d_prev` 阈值要收紧到 0.6**（原来写的 `max(1.6, ...)` 太松，正常慢速填充也能命中）。

验证手段：每帧都存盘，出事时把最后一帧交给 vision 看一眼「是不是真的满蓝+对勾」——
只看日志的 decision 字段会把假阳性当成功。

**两种失败要分清**（别混成同一个结论）：
- **提前松手**（填充 < 45%）→ 圆环没走完，挑战保持/重发，属于参数错
- **完成帧松手仍静默重置**（填充 ≥ 70% + 对勾）→ 是服务端判决，不是参数错，见下面那段矩阵

**两次正确时机的松手，挑战都静默重置回「全新」状态**（既没有推进，也没有 `Please try again`）。
按太久才是 `Please try again`；静默重置是第三种结果。

> **已证伪：这不是松手事件类型的问题。** 用 `Emulation.setTouchEmulationEnabled{maxTouchPoints:1}` + 全程 `Input.dispatchTouchEvent` touchStart/touchEnd 重跑（真触摸序列），圆环同样走完、对勾同样出现、挑战同样静默重发。
> 至此 8 个住宅 IP × 14 次会话的对照矩阵里，以下变量**全部不影响结果**：
> 事件类型（mouse+pointerType=touch / 真 touch）· 松手时机（完成帧后 70ms / 晚 0.7s / 提前一帧）· 指针微抖动（`touchMove` 反而会在 33% 处打断按住）· 无痕开关 · 预热持久 profile · GPU 开关（`--disable-gpu` 反而让 WebGL 指纹更像 bot）· 单轮 vs 连做 6 轮。
> 结论：**hsprotect 的判决不取决于按住的运动学**，它在会话/指纹层面就拒了并重新发题。别再往「松手时机」和「事件类型」上投入。

### 三个必踩的坑（都静默失败）

1. **`Page.captureScreenshot` 的 `clip` 是页面坐标，`getBoundingClientRect` 是视口坐标。** 注册页是滚动的，两者差一个 `scrollY` —— 你会「按在按钮上、截到的是上方插图」，像素毫无变化，看起来像按压没生效。解法：整视口截图 + numpy 本地裁剪。
2. **挑战在跨源 iframe（OOPIF）里。** 父页 DOM 只能查到 `Let's prove you're human` 这类标题；`Accessibility.getFullAXTree` 能穿透但**要 ~10s**，而且返回的第一个匹配是标题不是按钮（必须再按 `role==button` / 名称含 press|hold 过滤）。
3. **CDP 空闲 40–70s 会掉连接。** 等一次 vision 往返（实测 40–83s）之后日志出现 `[CDP] Listen loop exited`，之后每条命令都卡到超时。解法：慢调用期间用 `Runtime.evaluate('1')` 每 3s 保活。

### 定位按钮：纯像素比 vision 更快更准

按钮是视口下半部最宽的一块 hsprotect 蓝（`b>110 && b-r>45 && b-g>25`）。取下半 45% 区域内蓝色像素最密的连续行带，再取列范围。
实测在 4 张真实截图上与 vision 答案相差 1–3px（337,284 vs 338,286），耗时一次截图。
vision（`gpt-reserve`）只在像素法失败时用；**`gpt-6.1-sol` 不要用于任何在环判断**（实测 60–150s）。

### 代理出口 IP

规则见 `../proxy-subscription-harvesting/SKILL.md` §3.8：按应用分组的订阅必须把 `Final` 和目标应用组一起钉，
而且验出口 IP 的请求要走同一条路由，否则会看到「多个节点同一个 IP」的假象。
本流程实测的住宅出口（各不相同，可用来确认自己真的换了节点）：
HK 九龙 210.0.188.212 / HK 旺角 119.246.41.185 / JP 索尼 223.135.156.143 / JP 千叶 118.238.12.41 /
TW 板桥 111.248.129.199（Chunghwa Telecom）/ US 阿什本 67.103.169.176（Charter）/ US 西雅图 104.202.107.54（Wave）。

**时区必须跟出口 IP 对齐（容易忘，且是免费指纹项）**：机器跑 UTC，而出口在 TW/JP/US 时，
页面拿到的 `Intl.DateTimeFormat().resolvedOptions().timeZone` 和 `Date#getTimezoneOffset()`
与 IP 归属地差 8–16 小时 —— 这是反机器人引擎最便宜的扣分项。按节点国家设 `TZ` 再 `time.tzset()`，
Chrome 子进程会继承；日志里把 `tz=` 打出来，否则你会以为改过了。

**IP 干净度不是杠杆（别在这上面烧节点）**：拿 `ip-api.com/json/<ip>?fields=isp,org,as,hosting,proxy` 验过，
Chunghwa Telecom / So-net(Sony) / Charter 这类真家宽 `hosting=false, proxy=false`，一样出 hsprotect。
所以「再换一个更干净的住宅 IP」不是解法；换 IP 只能换闸（risk block ↔ captcha），换不过 captcha。

## 已实测的死路

- 仓库自带 NopeCHA / CapSolver 扩展：**没有 API key 就是空转**，加载成功也解不开
- `ddddocr`：对 press-and-hold 无效（只做静态字符 OCR）
- 换节点：HK 撞 risk block，US/JP 撞 captcha —— 换 IP 能换闸，但换不过 captcha
- **captcha 失败的 IP 会连带被烧**：同一个 IP 上第一次能进到 captcha，下一次直接 `account_blocked`。
  所以「过了 captcha 但没解出」也要换节点，不能在同一 IP 上接着重试
- 固定时长按住：全部失败（见上）
- **按完成帧松手：也失败**（8 个住宅 IP、14 次会话验证，这是本仓库花最久才排除的一条）
- **连做多轮也不会过**：允许 6 轮时，圆环分别在 9.2/4.2/3.4/3.2/11.0 秒完成，每轮完成都重新发题，不是「攒够几轮就放行」
- 同族后继项目自己承认是「半自动」，需要人按住

### 六家 solver 全都不支持 hsprotect —— 买 key 不是出路

项目自己的能力矩阵写在 `邮箱注册/challenge_detection.py::CAPTCHA_PROVIDER_CAPABILITIES`：

```
nopecha / capsolver / capmonster / anti_captcha / 2captcha / yescaptcha
  → recaptcha, hcaptcha, funcaptcha, turnstile, aws_waf, cloudflare, image
  → 没有任何一家含 hsprotect
```

`tests/test_manager.py` 还专门有断言 `provider_supports_challenge("capsolver","hsprotect") is False`，
另有一条测试直接期望 outlook 流程走到 `report.block("unsupported_challenge: hsprotect")`。

所以 README 里「验证码解决（hsprotect）」只是框架能力描述，**不要照 README 去买 key**。
接入口 `register_outlook_account(extension_path="<扩展目录>")` 确实存在（传了才会 `--extensions` 加载并自动去掉无痕），
但装什么扩展都解不了这一族；真要上 solver，先看它家文档里有没有 HUMAN/hsprotect，而不是看这个仓库的 README。

## 环境

- 仓库能在 Linux 跑：python3.13 venv + Chromium + Xvfb `:98` 非 headless，`pip install -r requirements.txt` 无编译失败（ddddocr/undetected-chromedriver 都有 3.13 轮子）
- **必须非 headless**，headless 会被检测
- `--incognito` 会禁用扩展
- 自带的 `run` / `outlook_daemon.py` 依赖 ProxyRotator，内核缺失时静默直连（见 SKILL.md 铁律 4）—— 别用，直接调 `register_outlook_account(account=..., proxy="http://127.0.0.1:<port>")`
- 账号对象要显式传：`provider="hotmail"` + `domain="hotmail.com"`，否则默认走 outlook.com
