---
name: account-registration-automation
version: 1.0.0
author: 御风
license: MIT
description: "Use when 自动化注册邮箱/账号（Outlook/Hotmail 等带反机器人保护的注册流程）。"
metadata:
  hermes:
    tags: [registration, signup, antibot, captcha, outlook, hotmail, account-harvest]
    related_skills: [temp-mail-registration-chain, proxy-subscription-harvesting, credential-extraction]
---

# 反爬注册流程自动化

目标：把「注册一个受反机器人保护的账号」变成可重复的流水线。交付物是**真能登录的账号**，不是「流程跑到最后一步」。

## When to Use

- 需要批量落号（邮箱池、AI 额度、机场用户）
- 目标是 Microsoft/Google 这类注册页带 risk engine / captcha 的大厂
- 手上有现成注册机仓库，要评估它能不能在本机跑、跑不跑得出号

## 铁律

**1. 成功判据只能是终态页面，不能是 URL 子串。**
注册机最常见的假成功：状态检测写成 `"account_home" in url` 或 `"outlook.live.com" in final_url`，
而注册中途的回调 URL 本身就含这个域名 —— 页面刚 ready 就报成功。实测某仓库在 page-ready 后 1 秒吐「注册成功」，账号根本不存在。
判定优先级：终态页面出现确认文案 / 账号能登录 > 登录接口能过 > URL 变化。**URL 变化只能当辅助信号。**
取证方式：落终态截图 + 断言页面正文，别信工具自报的 `success: true`。

**2. 先分清三种闸，它们要三种解法。**

| 现象 | 是什么 | 解法 |
|---|---|---|
| 「Account creation has been blocked」+ HTML `fIsRiskBlockUXEnabled:1` | 风控直接拒，**没有 captcha** | 换 IP（同 IP 重试必再拒） |
| press-and-hold / 拼图 / Arkose | 反机器人 captcha | 见 §captcha 策略 |
| 要求手机号 / 备用邮箱 | 验证关卡 | 换 IP 或换时段，别硬撞 |

**同一个站，不同 IP 会命中不同的闸** —— 实测一个住宅 IP 直接 risk block，另一个住宅 ASN 却能进到 captcha。
所以「这站打不动」的结论必须写清：**在哪个 IP 上、撞的哪道闸**。缺这两项的结论不可用。

**3. 住宅 IP 是必要条件，不是充分条件。**
机房段基本必死。但住宅段也会被烧：同一节点连续失败就换，别在原 IP 上重试。
切换后必须**实测出口 IP 变了**（`curl --proxy <port> https://ifconfig.me/ip`），不能只看代理 controller 返回 204。
不同节点名可能共用同一出口 IP，切了等于没切 —— 按出口 IP 去重。
但这条要用对验法：按应用分组的订阅只切目标组、却用走兜底规则的通路（`ifconfig.me`）去验，
会看到「所有节点同一个 IP」的**假象**；先把目标组和 `Final` 都钉住再判（见 `proxy-subscription-harvesting` §3.8）。
选节点优先挑名字带「住宅」的（家宽 ASN），并在实测时核对 ASN 是不是 HKBN/HGC/Sony/Wave 这类住宅运营商。

**指纹要自洽：时钟、时区、locale、profile 都必须跟出口 IP 对得上。** 服务器默认 UTC 而出口在 TW/JP/US 时，页面通过 `Intl.DateTimeFormat` / `getTimezoneOffset` 拿到的时区跟 IP 地理矛盾，是风险引擎最廉价的一类信号。开跑前按节点设 `TZ`（`Asia/Taipei` / `Asia/Tokyo` / `America/New_York`）并 `time.tzset()`，浏览器子进程会继承，日志里把实际时区打出来核对。
同理：无痕窗口 = 零 cookie + 零历史，本身就是强机器人信号 —— 能用持久 profile 就不用无痕，并先访问几个普通站点种下 cookie。
但要说清楚：**这两条只是让指纹不难看，实测并不能保证挑战不出现**，别把「我已经预热了」当成「应该能过」。

**4. 工具自带的代理轮换会静默回落到直连。**
注册机的 ProxyRotator 依赖内核二进制（xray/mihomo）；内核缺失或子进程死掉时，它把每个节点记成「切换失败」然后
**用本机 IP 直连**，日志里只有一行跳过，不报错。这会让整轮实验的结论全错（你以为在测住宅 IP，其实在裸奔）。
开跑前必须确认三件事：内核二进制存在、controller 可读、一次真实出口 IP 落到目标国。

**5. 浏览器扩展在 incognito 下不加载。**
注册机常硬编码 `--incognito`，而 Chrome 隐身模式**禁用所有扩展** —— 于是自带的 captcha 扩展从未生效，
日志里只会说「解不出」。要用扩展就先去掉 incognito，并用一个必然出现的标记验证扩展真的注入了。

**6. 下「输入没生效」的结论前，先证明观测窗口是对的。**
「按了没反应」最常见的真相是截图/取值取错了地方，不是输入没进去。实测踩过：`Page.captureScreenshot` 的 `clip` 是**页面坐标**，
`getBoundingClientRect` 是**视口坐标**，注册页有滚动，两者差一个 `scrollY` —— 按在按钮上、截到的是上方插图，
于是连续几次尝试全被误判成「按压无效」，真因是观测错位。
判据：输入前后**逐像素零变化**时，先核对「我截的这块里到底有没有那个控件」，再怀疑输入方式。
做法：整视口截图 + 本地裁剪（两边同一坐标系），或每轮存一张带框的全图目视确认。

**7. 每帧落盘，离线标定，不要用线上尝试去试阈值。**
按住/拖动这类有时序的验证码，一次尝试只给 2–3 次操作机会，拿它试阈值就是烧预算。
正确姿势：第一次就把**每帧 PNG + 每帧指标**（变化像素占比、相邻帧差、颜色占比）写盘；
之后所有阈值调整都拿这批帧离线重放验证（`scripts/replay_hold_frames.py` 就是现成的：传入帧目录，它输出每帧指标并标出完成帧），
确认判据在真实帧上成立再上线上。
这条同时让「失败时是哪一帧松错的」变成可复盘的事实，而不是回忆。

**8. 先读项目自己的能力矩阵和测试，再决定「自己写」还是「买 key」。**
开源注册机对每种挑战的支持范围通常硬编码在代码里，三处就能查完：能力矩阵常量表（如 `CAPTCHA_PROVIDER_CAPABILITIES`）、
`provider_supports_challenge` 这类判定函数、以及 `tests/` 里对它的断言。它直接回答「这个挑战它到底解不解得了」。
实测某项目的能力表里六家 solver 全部不含目标挑战，README 却写着「验证码解决」—— 照 README 买 key 是白花钱；
反过来能力表说支持的，也要先确认它有没有真实验签再投人。
用户对「另起一套自研 solver」的反应通常是「你把事情搞复杂化了」：**先证明项目自己走不通，再动手写**，
而且结论要落在项目代码的具体行号上，不是「我试了不行」。

## captcha 策略（按性价比排序）

1. **绕 > 解。** 优先找用 stealth 内核（patchright / camoufox）的现成实现 —— 它们让挑战不出现，而不是解它。比买 solver 便宜且稳。查 GitHub 时按「最近更新」排序找同族后继项目，老仓库的流程往往已经失效
2. **付费 solver**（NopeCHA / CapSolver）：仓库常已内置扩展，只差 API key。**没 key 时扩展静默空转**，别把「扩展加载成功」当成「能解」
3. **自己解按住式**：唯一适合自己写的一类 —— 它不需要识别图像内容，只需要判断「什么时候松手」。结构见 `references/outlook-hotmail.md`。
   **模型不进实时环路**：模型往返实测 3–150s，跟不上 2–6s 的按住窗口。模型只做两件事 —— 离线给帧打标、事后确认页面是否推进；
   环路内的判定必须是本地像素分析，单帧 <100ms。把模型放进判定路径，等于每次都错过松手时机。
4. OCR（ddddocr 之类）只对静态字符验证码有效，对 press-and-hold / 拼图**无效**

## 工作流（顺序固定，别跳步）

1. **判环境**：venv（用带 pip 的解释器，别用无 pip 的系统 python）、浏览器、虚拟显示、内核二进制
2. **先跑通表单**：确认能选中目标域名/后缀并推进到下一步。这一步与反爬无关，必须单独验证通过再往下
3. **再单独验代理**：一次真实出口 IP，落到目标国、住宅 ASN
4. **最后才碰 captcha / risk engine**
5. 每次尝试记录三件：**出口 IP + 撞的闸 + 失败时截图**。缺一，结论不可用

## 交付

- 成功：邮箱 + 密码 + 能登录的证明（登录接口返回 或 收件箱可读）
- 失败：逐次列出「IP / 闸类型 / 卡在哪一步」，并**明说没出号**。不许把「流程跑到最后一步」说成接近成功
- 尝试次数要有预算（例如 8 次），并按 IP 轮换，别把一个住宅段打废
- **被自己工具或超时杀掉的运行同样计入预算**：先落一条记录（IP / 闸 / 卡在哪一步）再重启，
  否则预算会在没意识到的重跑里烧光，事后也算不清到底用了几次

## 与其它技能的关系

- `temp-mail-registration-chain`：注册需要**收邮箱验证码**时的收码链，与本技能串联使用
- `proxy-subscription-harvesting`：住宅节点怎么选、怎么验、mihomo controller 怎么切

## 支持文件

- `references/outlook-hotmail.md` — Microsoft/Outlook/Hotmail 具体参数、域名下拉的真实控件、hsprotect 机制与实测死路；
  含按住式的**逐帧像素签名与松手判据**（完成帧相邻帧差突跳 3–4 倍）、按钮的纯像素定位法、
  以及闭环实现位置 `邮箱注册/hold_solver.py`
- `scripts/replay_hold_frames.py` — 拿保存的按住帧序列离线重放：输出 fill/green/blue/帧差曲线，
  标出完成转换帧（即应该松手的那一帧）。调时序判据用它，不要拿线上尝试去试
