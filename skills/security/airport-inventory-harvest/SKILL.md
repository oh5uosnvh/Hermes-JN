---
name: airport-inventory-harvest
description: "Use when 收集机场/VPN 站点名录：从收录站与榜单抽域名，探活，抓页面显示的品牌名，出错表。"
version: 1.0.0
author: 御风
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [airport, vpn, recon, inventory, liveness, naming, xlsx]
    related_skills: [airport-mass-harvest, proxy-subscription-harvesting, web2-recon]
---

# 机场名录采集（收录站 → 探活 → 抓品牌名 → 交付）

## When to Use

- 「去各种机场收录/推荐网站，收集一批机场回来，看还活不活，打开显示什么名字」
- 需要一份可复验的机场清单（名称 + 域名 + 存活状态）当后续打点的目标池
- 已有名录但要重新探活/重新取名

只做收集与判活，不做脱库——要打面板走 `airport-mass-harvest`。

## 流程

### 1. 定源：四类一起上，别只靠搜索引擎

| 类别 | 特征 | 怎么用 |
|---|---|---|
| GitHub 仓库 | `airport-recommendations-*`、`awesome-*`、个人「机场推荐」README | `git clone --depth 1` 后解析 markdown 表格与 `[名](链接)`；结构化 `data/*.json`、`airports/` 目录优先。**注意 `data/airports.json` 常带 `//` 注释头（自动同步脚本产物），`json.loads` 会报 `Expecting value line 1`——先剔掉以 `//` 开头的行再解析；清单多嵌套在 `categories.<类名>.airports[]`（每项 `{name,url,...}`），别直接当顶层数组** |
| 榜单/评测站 | `gate-rank`、`jichang.gg`、`view.jichang.io`、`jichangk`、`jichangbang` 这类 | 全量榜单页直接解析；有 `/airports/<slug>` 详情页的逐页跟（限 100 页、间隔 0.5s） |
| 博客/优惠码站 | 每篇长文按机场分段，文末给注册链接 | 抽 `<a href>` 里带 `register`/`auth/`/`code=` 的链接，名字取锚文本 |
| TG 频道预览页 | `t.me/s/<channel>` 静态可取，文案格式「机场名：描述 + 注册地址：链接」 | 正则同时抓「名字行」和「链接行」 |

四类都跑，单一来源撑不到量。三路并行派副手时，给每路**写死种子 URL 和输出文件**，否则会互相重抓同一批站。

### 2. 抽链接：榜单站要两跳，一跳只能拿到站内链接

`scripts/harvest_links.py <seeds.txt> <out.jsonl>` 是**一跳**版本：链接 href 含 `register|signup|auth/|?code=|#/reg`，或锚文本含 `机场|云|加速|梯|vpn|节点|专线`，即收；再用一个 SKIP_HOSTS 挡掉 GitHub/TG/知乎/B站/media 这类非机场域。适合博客长文和 README 这类「正文里直接给官网」的页面。

**榜单/评测站用一跳会拿到 0 条外链，这不是站死了。** 这类站把机场自己的页面留在站内（`/review/<slug>`、`/airports/<slug>`、`/brands/<x>`、`/compare/`），注册/AFF 链接只在详情页里。用 `scripts/harvest_twohop.py <seeds.txt> <out.jsonl>`：索引页抽取同 host 详情页（深度 1、上限 400 页）→ 并发抓详情页 → 从详情页抽外链，名字取详情页自身的 title/h1。实测 `jichangk.com/review` 一个种子页 206 个详情页 → 539 条候选 / 24 个唯一 host，一跳版本是 0。

**统一中间格式**（后续所有步骤只吃这个）：

```json
{"name": "列表页上的名字", "url": "官网或AFF链接", "source": "来源页面/仓库"}
```

### 3. 探活：curl + DoH，状态分五类

`scripts/probe_airports.py --raw-glob raw --out out`

- 一律 `curl -sS -L --max-time 12 --doh-url https://1.1.1.1/dns-query`。机场域名大量是 CNAME 链、还有一批只能走公共 DNS，本机 systemd-resolved 解析不出来**不代表域名死了**。
- 状态必须是枚举，不能只有 alive/dead：`alive`（有内容）/ `empty`（<400B）/ `error`（4xx-5xx）/ `blocked`（401/403）/ `challenge`（CF/5s 盾）/ `parked`（域名出售、站点关闭）/ `dns-fail`（NXDOMAIN）。把 `dns-fail` 混进 dead 会把「解析不到」写成「已死」，后续复查全乱。
- https 失败再试 http，两者都记 `scheme`。
- 并发 50–60，500 个域名几分钟跑完；单个域名异常必须被 catch 住，不能打断整批。

### 4. 取名：页面自己写的名字 > 列表页的名字 > 域名

优先级（`pick_name` 实现的就是这个）：

1. `window.settings.title` / `title: '…'` —— v2board/xboard 主题注入，**最准**
2. `og:site_name`
3. `<title>` 按 `｜ | - – _ · :` 切段，**逐段找第一个不是通用词的**（别只取第一段：`登录 - 小飞侠SSR` 第一段就是垃圾）
4. 第一个 `<h1>`
5. 列表页给的 name（`清空后的 hint`）
6. 域名标签（`api.flyingbird.cc` → `Flyingbird`）

通用词黑名单必须有：`V2Board`/`XBoard`/`SSPanel`/`登录`/`首页`/`Welcome`/`没有找到站点`/`Cloudflare`/`Just a moment`/`线路检测`/`完成注册`/`Checking your Browser`。`<title>` 等于域名本身（`wep01.breezenetaff.com`）说明这是纯 JS 壳，**不是名字**，直接降级到 hint。

**`*aff.com` / `*aff.cc` 落地页**：这些是 AFF 跳转域，渲染后标题多是「线路检测」，品牌在 h1（`云界线线路检测`）或「推荐目标」域名里。要么把它当同一品牌的一个域名合并（见第 5 步），要么用真浏览器渲染一次取 h1；不要把一个机场的 5 个 AFF 域算成 5 家机场。

### 5. 合并与过滤

- 探活按 **host** 去重，交付按 **品牌名** 合并：同名多域写进同一行的 `全部域名`，主域名取最短/最干净的那个。
- 归一化时剥掉品牌后缀 `线路检测|官网|加速器|客户端|机场(视情况)`，否则 `一翻云` 与 `一翻云 线路检测` 会算成两家。
- 收录站会互相链接：`jichang*`、`clash*`、`vpn-*` 这类 host 与名字含 `测评|评测|导航|推荐|指南|资讯|精选|汇总|大全|wiki` 的行是媒体不是机场，**必须滤掉**，否则量是虚的。

### 6. 交付

CSV + XLSX 两份（XLSX 用 `/venv` 里装 `openpyxl`，系统 python 常常没有）：

```
机场名称 | 主域名 | 全部域名 | 状态 | HTTP | 协议 | 最终URL | 名称来源 | 采集来源 | 响应字节 | 耗时ms | 备注
```

加一个「未存活」sheet（域名/状态/备注）和一段汇总：候选行数、唯一 host 数、各状态计数、名称来自页面的比例。**报数时必须同时给「存活机场（按名字去重）」和「存活域名」两个数**，只报域名数会把 AFF 多域当成多机场。

## 坑

- **别用 web_search 的摘要当数据**：摘要里往往只有名字没有稳定域名；要把页面真拉下来抽 href，否则交付里一半行没法复验。
- **`t.me/s/<channel>` 里的链接经常是短链/AFF**：短链要 `-L` 跟到落地域，落地域才是可探活的对象；跟不到就单独标 `shortlink`，不要猜官网。
- **标题是域名的页面 = JS 壳**：这类占 AFF 落地页的大头，`<title>` 给的是 `wep01.breezenetaff.com`，直接当名字会让清单里全是域名。
- **`线路检测` 页不是死站**：它是在自动挑可用线路，恰恰说明机场在运营；判 `alive`，名字从 h1 取。
- **中文标题切段别用 `\b`**：汉字之间没有词边界，`^已关闭\b` 匹配不到 `已关闭注册！`，用裸前缀。
- **同一品牌多域名极常见**（AFF 每渠道一个域）：探活后会看到 `wudaogang0.fireflyaff.com`、`vip02.fireflyaff.com`、`umiai.fireflychat.net` 全是 Firefly。按名字合并，别删。
- **`probe_airports.py --raw-glob` 吃的是目录不是文件**：传单个 `raw/xxx.jsonl` 会 `NotADirectoryError`。每批先 `mkdir -p raw/<批>` 再把 jsonl 放进该目录。
- **探活结果 `results.csv` 带 UTF-8 BOM**：二次解析必须 `encoding="utf-8-sig"`，否则第一列键名变成 `\ufeffhost`，按 `host` 取值全是空，表看起来有行但域名全空。
- **行数不是机场数**：两跳采集会把同一 AFF 落地域从索引页和多个详情页各收一次，几百行往往只有几十个 host；报量看唯一 host 和按品牌合并后的家数，不看 raw 行数。
- **AFF/短链必须先解析到落地域再探活**：`probe_airports.py` 按 URL **初始 host** 去重，几十家机场共用同一短链域（如 `go.uukk.de/*`、`*.aff.com`）会全并成 1 个 host，真域名根本没被探。做法：对每条 `url` 先 `requests.get(url, allow_redirects=True, timeout=15).url` 取落地域，用落地域替换后再入 probe；否则 63 家会算成 1 家、新增量被判 0。
- **两跳带出的非机场外链是噪声**：榜单/评测详情页会链到区块链公证、时间戳、成人站等无关站。探活后按**面板指纹**二次过滤：`/api/v1/guest/comm/config` 返 JSON `status` 或页面含 `v2board/xboard/sspanel` 关键字才算机场；其余剔掉，别把随机外链算进交付名单。
- **跟已有大名单去重再报「新」**：手上若已有上千条名录（如 2500+ host），多数榜单源与它重叠——先 host 归一化去重再报新增。不计 new-vs-known 会把「0 新」误当成采集失败；报告同时给 **总量 / 唯一 host / 存活 / 去重后新增** 四个数，别只报「存活 193」让用户以为全是新站。
- **浏览器渲染是可选项不是前置**：先跑纯 HTTP 拿 80% 名字，剩下标题=域名的再批量上真浏览器（每个 1–2s，100 个约 3 分钟）。浏览器缺库时先 `ldd <chrome> | grep 'not found'` 定位缺的 so，装完再跑，别直接判定「浏览器不可用」。
- **长等待命令要显式给 timeout**：`terminal` 默认 60s，`sleep 300` 这种会被截断成超时失败，把等待和查状态拆成两个调用，或传 `timeout`。

## 相关脚本

- `scripts/harvest_links.py` —— 一跳：种子页 → 候选链接 JSONL（博客/README 类源）
- `scripts/harvest_twohop.py` —— 两跳：索引 → 同 host 详情页 → 外链（榜单/评测站必用）
- `scripts/probe_airports.py` —— JSONL → 探活 + 取名 + results.csv/summary.json
- `scripts/deliver_brand_inventory.py` —— 探活结果 → 按品牌合并 → CSV + XLSX + summary.json（剥离 `线路检测/官网/加速器/客户端` 后缀，滤媒体站，同时报存活品牌数与存活域名数）

## 相关技能

- `airport-mass-harvest` —— 拿到名录后打面板（auth_data 注入、整数 token、脱库）
- `proxy-subscription-harvesting` —— 拉订阅/节点
- `web2-recon` —— 子域与资产面扩展
