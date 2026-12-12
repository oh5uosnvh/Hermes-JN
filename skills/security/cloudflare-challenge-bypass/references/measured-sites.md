# 实测站点记录（2026-11-08）

环境：Linux VPS + Chromium headful + xvfb + DrissionPage 4.1.1.4
脚本：`scripts/cf_kill.py`（click-max=5，reset 等待 10s）
节点：家宽（HKT 香港 / 中华电信 台湾）

## 六站六过

| # | 站点 | 形态 | 结果 | 耗时 | 点击 | 判定路径 | 节点 |
|---|---|---|---|---|---|---|---|
| 1 | `www.amytele.co/clientarea.php` | 全屏 | ✅ | 34.0s | 3 | business_element | 🇭🇰 B1008 |
| 2 | `xn--9kqz23b19z.com/#/login`（良心云）| 内嵌 | ✅ | **5.7s** | **0** | title_changed | 🇭🇰 B1008 |
| 3 | `linkcube.org/clientarea.php` | 全屏 | ✅ | 48.0s | 4 | business_element | 🇭🇰 B1008 |
| 4 | `panel.meslcloud.com/#/login` | 内嵌 SPA | ✅ | **2.7s** | **0** | title_changed | 🇭🇰 B1008 |
| 5 | `api-flowercloud.com/clientarea.php` | 全屏 | ✅ | 29.3s | 3 | business_element | 🇹🇼 B1019 |
| 6 | `nxonearth.com/signinbyemail.aspx`（奶昔）| 内嵌 | ✅ | 21.6s | 2 | token | 🇹🇼 B1019 |
| 7 | `linkcube.org/clientarea.php` | 全屏 | ✅ | 33.1s | 3 | business_element | 🇹🇼 B1019 |

## 关键观察

- **零点击自动过盾**（良心云 5.7s、meslcloud 2.7s）：家宽 IP + Linux 指纹完善（TZ + WebGL）后，CF 直接放行，连复选框都不需要点
- **同一站点不同节点耗时差一倍**：linkcube 香港家宽 48s/4击，台湾家宽 33.1s/3击
- **全屏站需要 3~4 次点击**才过，内嵌站 0~3 次
- 机房 IP（AWS 香港/新加坡/日本 ×6）：全部 90s 超时，无一例外

## efanccyun.org（机房 IP + 自动盾）

| 项 | 实测 |
|---|---|
| 盾形态 | 自动盾（无交互倒计时过盾，token 可复用）|
| 出口 | 机房 IP（mihomo 新加坡电信02）✅ 过 |
| 耗时 | 15~20s，0 点击 |
| token | cf_clearance 444 字符 |
| 复用 | 独立进程复用登录 8 次全 200（跨 6 分钟）；有效期实测撑满 3 小时 |
| 节点行为 | 新加坡电信02 稳定；香港/台湾电信01、香港移联01 被源站掐 520 |

结论：**自动盾（无交互）机房 IP 能过，与交互盾「机房必死」不冲突**——交互层没了，评分只看指纹。交付脚本 `/root/apks/efan-cf-login.py`（--pass-shield 过盾一次，默认复用）。

## 失败的对照实验（均在同一环境）

| 做法 | 结果 | 原因 |
|---|---|---|
| 机房 IP ×6 节点 | 全超时 | CF 对数据中心 ASN 评分极低 |
| UA 改 Windows + 渲染仍 Linux | 全失败 | 指纹不一致被判伪造 |
| 全量 `defineProperty` 注入 | 全失败 | 属性篡改痕迹被检测 |
| `run_js` 每 0.5s 探状态 | 点击后组件必重置 | JS 注入干扰 challenge |
| `attr('value')` 读 token | 3 击全失败 | token 是 property 不是 attribute |
| CDP `dispatchMouseEvent` 点击 | 点击无反应 | 缺输入链路，不被认 |

---

# v2 批量实战记录（2026-11-20）

环境：三台 AWS VPS（2×1936MB + 1×939MB）+ Chromium 154/155/156 + xvfb + DrissionPage 4.1.1.4 + mihomo
出口：机场节点（新加坡/日本/香港/台湾，含机房 IP）

## 花云批量（api-flowercloud.com，全屏盾）

| 机器 | 内存 | 进度 | 过盾成功/失败 | 单号耗时 |
|---|---|---|---|---|
| 3.27.153.140 | 1936MB | 16649 条 | 1445/1136 | 9~13s |
| 43.203.254.41 | 1936MB | 10562 条 | 1046/1029 | 9~13s |
| 3.106.166.17 | 939MB | 11 条 | 0/9 | **永远失败** |

**939MB 机器的失败原因（重要）**：
- Chrome 单实例占 **941MB > 总内存 939MB**，物理装不下
- 症状：负载 2.33~4.26，`page.actions.click()` 阻塞 20~34 秒，35 秒超时窗口内点不完 2 次
- 排查过程：先误判为节点问题/yaml 问题/DNS 问题/`/tmp` 空间问题，**最后用 `free -m` + `/proc/loadavg` 才定位**
- 结论：**1GB 机器跑 Chrome 过盾物理不可能**，任何参数调优都无效

## beizhi.dedyn.io 批量（内嵌 Turnstile，New API）

| 轮次 | 方案 | 结果 |
|---|---|---|
| 1 | 复用同一批 token | ❌ 300031，7/16 |
| 2 | 自渲染 widget（复用） | ❌ 44% |
| 3 | 自渲染 widget（每号新建） | ❌ 300031 / 卡住 |
| 4 | cf_shield 通杀逻辑 | ❌ 误判"无盾"直接返回 |
| 5 | **点原生 widget + 一号一盾一节点** | ✅ **16/16** |

单号耗时拆解（方案 5）：
```
浏览器启动 0.6s | 导航 2.8s | 过盾 10.0s | 总计 13.4s
```

## 403 中文错误页误判（头号坑）

43.203.254.41 上 5 小时内标题分布：

```
288 户中心 - FlowerCloud      ← 真过盾成功
181 Just a moment...          ← 盾页（正常流程）
 72 403 禁止访问              ← 全部被误判为过盾成功，空转
  2 522: Connection timed out
```

过盾成功率其实不低（288 次），但 72 次误判把整台机器卡死。

修复后：`403 误判 0 次`，正常跑 170+ 条。

## Chrome 组件缓存吃内存

3.27 跑 5 天累积 1102 个 `com.google.Chrome.chrome_chrome_url_fetcher_.*` 目录（每个 9.2MB crx3）：

| 指标 | 清理前 | 清理后 |
|---|---|---|
| `/tmp` | 548M | 1.8M |
| swap | 481MB | 26MB |
| 可用内存 | 720MB | 1197MB |

## Turnstile 取 token 参数对比

| 配置 | 平均耗时 | 成功 |
|---|---|---|
| 等 1.2s / 2.5s 点 | 15.7s | 3/3 |
| 不等 / 2.0s 点 | 13.7s | 3/3 |
| 不等 / 1.2s 点 | 13.9s | 3/3 |
| **不等 / 0.8s 点** | **13.4s** | **3/3** |

## 原生 widget 祖先链实测（beizhi.dedyn.io）

```
<INPUT>  0x0                ← 隐藏 input（普通 DOM，可访问）
<DIV>    416x72 @(752,515)  ← ★ widget 容器（closed shadow DOM 渲染在里面）
<DIV>    416x72 @(752,515)
<DIV>    416x72 @(752,515)  class=mt-2
<FORM>   416x362 @(752,311)
<DIV>    416x506 @(752,215)
```

- `document.querySelector('iframe')` → 0
- `page.get_frames()` → 0
- 穿透 shadow root 递归查 → 0
- **只有隐藏 input 的祖先链能拿到几何**
- 容器高度会变 0（渲染延迟），需兜底坐标 `(785,537)`

## CloakBrowser 评估

[gorouter-turnstile-checkin](https://github.com/kppq66/gorouter-turnstile-checkin) 用 CloakBrowser（源码级反检测 Chromium）。

- 装上可运行（v0.7.3），但**需要 license**
- 免费版只有 **1 个并发会话**，不适合多账号批量
- 值得借鉴的思路：访问**首页**而非登录页，避开原生 widget 冲突
