
---
name: recon-grammar
description: 测绘语法总库 —— 把「一个关键词」铺成「一片资产面」的可复用技能。覆盖测绘表达式（FOFA 及同类语法的字段/引号/布尔结构）、语法扩散方法（同义字段互换、维度切片、后缀拼接、品牌串替换）、命中量与特异性判据（多大算甜区、多小必须直跑到底）、真伪辨别（大面积命中怎么筛、诱饵与常量噪音怎么剔）、被动源半自动铺面（证书透明 crt.sh、被动 DNS、whois/备案、目录列表机、被动测绘平台）、子域枚举与 CNAME 集中度分析、以及资产落库口径（provenance=passive/active、tool 记数据源）。适用：打野第一阶段的资产收集与铺面、给任意「关键词→资产」需求写语法、判断一条语法值不值得跑、评估已收资产完整度。
whenToUse: 打野,渗透测试,资产收集,测绘 | 扫一圈,铺资产面,找资产,语法扩散,关键词扩面,关键词铺面,扩面,收面 | FOFA语法,被动DNS,证书透明,子域枚举,CNAME接管,备案反查,指纹测绘,资产落库,命中量判据,测绘额度,目录列表
role: recon
enabled: true
---

# recon-grammar — 测绘语法总库

> 一句话：**测绘本体的功夫只有两件事 —— 把词根翻译成高特异表达式，再把表达式切成能取干净的片。**
> 判定标准不是命中多少，而是**命中里有多少是真的**：跑 5 条 100 命中的高特异语法，胜过跑 1 条 7,000 命中的大池（实测对照见「成功经验」§3）。
> 本技能只做语法与铺面本体。凭据验证 → `credential-pool-ops`；面板/订阅判据 → `subscription-panel-ops`；隧道与内网 → `tunnel-and-lateral`；打点后利用 → `web-exploit-playbook`。
>
> 全篇占位符：`TARGET`（目标域名/IP）、`DOMAIN`（主域）、`WORDLIST`、`RESULT_DIR`（本轮产物目录）、`KEY`、`SIZE`、`PAGE`、`FIELDS`、`CTRL_PORT`、`MIXED_PORT`。

---

## 流程方法

端到端九步。**每步的产物是下一步的输入**，上一行给不出产物就不要往下走。

### 0. 前置三件事（每次铺面前 3 分钟）

1. **先查库，别重扫**：`redteam_asset_stats` / `redteam_asset_query q=<域名|IP>` / `redteam_asset_query cidr=<段>`。
   库里有的，一个请求都不发。重扫只有四种正当理由：该资产从未被主动探测过 / 上次失败且 >3 天 / 指纹变了有新 Nday / 用户明确要求（出处：`field-ops-playbook` §2 开工前五动作第 5 条）。
2. **定出口**：境内目标直连；境外测绘端点与验证端点先确认出口可用（代理两段验活，见「失败经验与坑」#3）。
4. **定 `RESULT_DIR`**：本轮所有落盘进 `RESULT_DIR/recon/<TARGET>/`，结构固定：
   ```
   recon/<TARGET>/
   ├── syntaxes.txt        本轮的语法清单（一行一条，跑过的打勾）
   ├── raw/                各语法的原始返回（jsonl）
   ├── hosts.txt           去重后的 host 池
   ├── subs/               子域（crt.sh / 枚举 / 被动 DNS 分文件）
   ├── http/               存活 + 指纹
   ├── ports/              端口与服务
   └── UNVERIFIED.md       未核实结论（区分 observed/claimed）
   ```

### 1. 定词根与维度（输入：目标名称/域名/一个关键词；输出：词根表）

一个词根不够用。**同一次铺面至少铺四条词根轴**，每条轴给 3–5 个候选串：

| 轴 | 怎么取词 | 例子（占位） |
|---|---|---|
| 域名轴 | 主域、二级、品牌拼音、品牌缩写 | `<brand>.com` / `<brand>.<cc>` / `<abbr>` |
| 单位轴 | 工商全称、简称、英文名、备案主体 | `org="<单位全称>"` |
| 产品轴 | 目标在用什么产品/中间件/CMS | `body="<产品特征串>"` |
| 业务轴 | 业务动作词、页面标题词、接口路由词 | `body="<注册路由>"` / `title="<后台标题>"` |

### 2. 构造语法（输入：词根表；输出：`syntaxes.txt`）

硬规则（出处：`fofa-keyhunt` §4 测绘语法硬规则）：

- 能用 `app=` 就别用 `body=`；`body=` 特征串 **≥12 字符**且带引号或路径分隔符。
- 组合一律 `&&` 收敛，不用 `||` 放大；确需排除用 `!=`。
- **甜区 1e2 ~ 1e4**：>1e5 条件太松，<50 太窄（<50 的换词，不切片）。
- `cert="<域名>"` 穿透 CDN 捞真实 IP；`icon_hash=` 找同源系统；`fid=` / `banner_hash=` 做指纹聚类；`after="<日期>"` 收窄时间窗。
- `FIELDS` 取 `host,ip,port,protocol,title,server,domain,os,icp,cname,header,body,banner,cert` 里的前几个即可；**`body` 能当检索条件，但当返回字段会被权限拦死**（见坑 #8）。

```bash
# 单条语法先只问「有多少」——size=1 永远免费
# Linux / macOS
python3 fofa_q.py 'body="<注册路由>" && body="<品牌串>"' --rank
# Windows (PowerShell)
python3 fofa_q.py 'body="<注册路由>" && body="<品牌串>"' --rank
```

### 3. 命中量分诊（输入：`syntaxes.txt`；输出：带命中量的语法排序）

`--rank`（`size=1`）**零消耗**，这一步不要省：命中量决定后面怎么取数。

- 命中量 **< 50** → 换词根，不要切片（小总量切片是纯烧时间，见坑 #14）。
- 命中量 **1e2 ~ 1e4** → 正选，取前 1–3 页，够了。
- 命中量 **> 1e5** → 加 `&&` 条件往下压，压不到 1e4 以内就先别取数。

### 4. 取数（输入：分诊后的语法；输出：`raw/*.jsonl` → `hosts.txt`）

```bash
# 单条直取（一次拿满）
python3 fofa_q.py '<语法>' --size 100 --fields host,ip,port,title,server,domain
# 多条批量 + 只看命中量
python3 fofa_q.py -f syntaxes.txt --rank
```

- **高特异语法**：一条直跑到底，取第 1 页 100 条就够（小池没有第 2 页）。
- **大总量语法**：**不要翻页**，改**换表达式切片** —— 同一语义按 `country` / `port` / `protocol` / `after` 各切一遍，每片都是一次全新的第 1 页（出处：FOFA 免费转发两步法口径，`page≥2` → `[820031]`，`page≥20` → `[820013]`）。
- 单页 `SIZE` 上限 100（`SIZE=300` → `[45023]`）；一批 ≤30 条查询、间隔 ≥1.2s（否则 429）。

### 5. 判据筛（输入：`hosts.txt`；输出：真命中清单）

**判据在响应体，不在路径、不在状态码**（出处：`key-harvest-farm` 三铁律）。

```
真命中率经验值：1% ~ 5%（通俗人群池 2~3%、面板池 3%、高特异池 20%+）
三步判据：① 响应体含预期结构（JSON 且含目标字段）② 该结构在假目标上不出现（基线法）③ 至少两个不同路径/字段同时成立
```

### 6. 被动源补面（输入：`DOMAIN`；输出：`subs/*.txt`，`provenance=passive`）

不接触目标主机，只读公开数据源。四条腿：

```bash
# ① 证书透明（未备案边缘资产的主要来源）
# Linux / macOS
curl -s "https://crt.sh/?q=%25.<DOMAIN>&output=json" | jq -r '.[].name_value' | tr '\n' '\n' | sort -u > subs/crtsh.txt
# Windows（PowerShell 等价写法）
Invoke-RestMethod "https://crt.sh/?q=%25.<DOMAIN>&output=json" | ForEach-Object { $_.name_value -split "`n" } | Sort-Object -Unique | Set-Content subs/crtsh.txt

# ② 被动 DNS / 历史解析
curl -s "https://api.hackertarget.com/hostsearch/?q=<DOMAIN>" > subs/hostsearch.txt

# ③ DNS 记录与 whois（注册人、网段、ASN、到期日）
dig +short <DOMAIN> A; dig +short <DOMAIN> AAAA; dig +short <DOMAIN> MX; dig +short <DOMAIN> TXT; dig +short <DOMAIN> NS
whois <DOMAIN>            # Windows 无 whois 时用 https://rdap.org/domain/<DOMAIN>

# ④ 被动测绘平台（需 API；无 key 就走 ①②③ 并在报告写明「测绘面未完整覆盖」）
```

落库口径（**这条最容易做错**）：被动源来的全部记 `provenance=passive`，`tool` 写具体数据源（`crt.sh` / `hostsearch` / `whois` / 平台名）；只有本机实际发了包（探测、扫描、HTTP 请求）的才记 `provenance=active`。

### 7. 主动收面（输入：`subs/all.txt`；输出：`ips/` `http/` `ports/`）

```bash
cat subs/*.txt | sort -u > subs/all.txt
subfinder -d <DOMAIN> -all -silent >> subs/all.txt
dnsx -l subs/all.txt -silent -a -resp > ips/resolved.txt
cut -d. -f1-3 ips/resolved.txt | sort -u | sed 's/$/.0\/24/' > ips/cidrs.txt     # IP → /24
pd-httpx -l subs/all.txt -silent -sc -title -tech-detect -o http/live.txt        # ★ pd-httpx，不是 /usr/bin/httpx
nmap -sV -Pn -p 80,443,8080,8443,22,3389,3306,6379,9200 -T2 --min-rate 300 --max-retries 2 -iL ips/resolved.txt -oA ports/nmap_top
```

端口集按目标类型换：Web 端口集 / 数据库端口集 / 中间件端口集 / 国产端口集（`80,443,8080,8843,8848,8761,12345,12800,7001,5236,54321`，端口本身即指纹）。

### 8. 子域枚举与 CNAME 集中度（输入：全量子域；输出：接管候选 + 集中度排序）

```bash
dnsx -l subs/all.txt -cname -resp -silent > subs/cname.txt     # 不抽样，全量摊开
```
- 同时记 **owner（范围内的子域）** 与 **target（CNAME 指向）**；`target 被多少 owner 指向` = **中继集中度**，是价值排序依据 —— 被 132 个 owner 指向的 target，优先级比被 1 个指向的高一个量级（出处：`subdomain-takeover.md`，26,431 子域 / 404 条 CNAME / 119 唯一 target / 405 owner）。
- 逐类定性五档：真可接管 / 目标 apex 未注册（**只记 candidate，不计分**）/ 厂商保留域名（排除）/ owner 属第三方（范围外，不动）/ 平台规则排除。
- 判据只用 `whois` + `dig`，**不看页面长得像不像停放页**；停放页只说明域名还在有效期内。

### 9. 收口（输入：本轮全部产物；输出：落库记录 + 未核实清单）

- 收口判据：子域数（**库内已有数 + 本轮增量 ≥ 30**，或明确说明域名面确实很小）；存活 HTTP 清单（标题/状态码/技术栈）；解析 IP + C 段列表；域名对应 IP 的全端口扫描；JS 接口清单。
- 每条资产 `redteam_asset_add`：`provenance` 分 passive/active，`tool` 写数据源或工具名，端口带 `url`/`title`/`product`，域名写进 `names`；走过什么测试用 `redteam_asset_test` 留痕（**测前 `status=testing`，测完给结论**）。
- 结论分级写清：`observed`（亲自跑通）/ `derived`（从 observed 推）/ `inferred`（推测，必须标注）。核不上的进 `UNVERIFIED.md`。

---

## 成功经验

每条 = 手法 + 判据/数字 + 出处。

1. **特异性 ≫ 池子大小**（实测对照，出处：`api-key-harvest` §3 与 `key-harvest-farm` §3）：6 条高特异骨架合并 250 命中 → 真面板 **54（21.6%）**；`body="api/user/register" && body="new-api"` 85 命中 → 真面板 **21（24.7%）**；对照稀释池 `body="api/user/register"` 6,482 命中 → 真 **3（3%）**；教程污染池 `body="New API" && body="注册" && body="令牌"` 7,624 → 真 **2（2%）**。**加 `&& body="new-api"` 把池子从 6,482 砍到 85（1.3%），命中率从 3% 涨到 24.7%（8 倍）。**
2. **`--rank` 先问命中量再取数**：`size=1` 永远免费，是本技能里唯一零成本的判断动作；把预算花在「哪条语法值得跑」上，而不是「多翻一页」上。
3. **切片优于翻页**：同一语义按 `country` / `port` / `protocol` / `after` 各切一遍，每片都是新的第 1 页；翻页在第 2 页就撞额度墙（口径见坑 #2、#16）。结论仍是「特异性优先」，但**操作手段是换表达式，不是翻页**。
4. **响应头索引比正文索引更硬**：`header="<响应头名>"` 类语法精度最高（如机场类 `header="subscription-userinfo"` 1,759 命中）；正文索引会混教程与文档，头索引不会（出处：`a3-subscription-panel-ops.md:27,55`）。
5. **证书透明是未备案边缘资产的主来源**：`crt.sh` 的 `%25.<DOMAIN>` 通配查 + `name_value` 去重，一条命令拿全量签发记录；这些名字常包含未备案、已下线但仍可解析的资产（出处：`passive-recon.md:34` / `api-key-harvest` STEP 0）。
6. **证书 + 正文双指纹最准**：`cert="<DOMAIN>" || (body="<DOMAIN>" && title="管理")` 是目标测绘里误报最低的组合（出处：`api-key-harvest` §2 STEP 0 第 5 条）。
7. **中继集中度是接管排序依据**：CNAME 全量摊开后按 target 聚合计数，比逐条翻页面效率高一个量级（数字见流程 §8）。
8. **CNAME 指纹批量过筛**：`NoSuchBucket` / `The specified bucket does not exist` / `There isn't a GitHub Pages site here` / `No such app` / `DEPLOYMENT_NOT_FOUND` / `Site not found` / `This domain is not configured` 七条厂商未认领指纹，几万子域里常常 **0 命中** —— **0 命中本身就是可交付结论**（「扫了 N 条 CNAME，无未认领指纹」），比「没找到」有说服力（出处：`subdomain-takeover.md:433`）。
9. **假目标基线法**：先用不存在的目标/假凭据打一遍全部端点与语法，凡「假目标也命中」的一律丢弃。这一步能把几千条候选里 99% 的诱饵一次性剔掉（出处：`fofa-keyhunt` PLAYBOOK §4.2）。
10. **响应体判据模板**（出处：`b1` 片段 6）：订阅类 `status=='ok'` 后必须 decode 且 `nodes>0`；面板类 `/api/status` 的 `version|chat_link|quota_per_unit` 任一存在 = 家族确认；接口类先比 `(content_type, size)` 再判是否存在。
11. **假目标也 200 的公开端点必须拉黑**：先把「公共端点清单」跑一遍假目标，命中即进黑名单，否则会把几千候选全判 LIVE。
12. **端口集自带指纹价值**：国产端口 `5236`(达梦) / `54321`(金仓) / `5258`(GBase) / `6030`(TDengine) / `8848`(Nacos) / `8761`(Eureka) / `12345`(DolphinScheduler) / `7001`(WebLogic) —— 端口即产品，无需 banner（出处：`cn-target-playbook.md` §5 端口即指纹扩散）。

---

## 失败经验与坑

24 条。格式：**现象 → 根因 → 正确做法**。前六条是已确认的硬坑，不得删改。

1. **现象**：跑 `title="New API"`（169,354 命中）当主池，抽出来的绝大多数是教程、介绍页、镜像站。→ **根因**：大池被教程与文档稀释，特异性极低；同类还有 `body="api/token" && body="new-api" && body="dashboard"`（77,821，稀释严重）。→ **正确做法**：**大池一律不切片**（切片只放大成本不提升精度）；跑小总量高特异 dork 时**直接一条直跑到底**，不要用「端口 × 限定词」去切 —— 实测拿 170 个端口 × 24 个限定词去切 `.fofa_keys`（总量 3）这类小池，490 条语句只出 23 个 host，纯烧时间（出处：`b1:372`、`key-harvest-farm` §3）。
2. **现象**：看到 `remain_api_query = -1` 就认为「不限量」，然后连续大批量查询，直到报 `820041 您今日已使用3000次`。→ **根因**：**该字段不是额度**；实测 45 个 vip2 号里 33 个返 `-1`，拿其中一个直查，**第 1 次就报 `820041`**（出处：`b1:357,402`，`fofa-keyhunt` PLAYBOOK §11.5）。→ **正确做法**：判「今天这把还能不能查」**只能真发一次 `size=1`**；`remain_api_query` / `remain_api_data` / `remain_free_point` / `fofa_point` 都不能单独当判据。
3. **现象**：脚本全部请求超时，报 `Read timed out` 或 `SSLError`，误判「目标已下线」。→ **根因**：环境里的 `HTTPS_PROXY` / `HTTP_PROXY` 指向本地代理（如常见的本地 Clash/mihomo 端口）时，代理会**进入 TLS 握手搅坏请求**；**不是 DNS 失败**（出处：`b1:369,618`，`egress-and-measurement`）。→ **正确做法**：所有新写脚本固定三行 `S = requests.Session(); S.trust_env = False; S.proxies = {'http': None, 'https': None}; S.verify = False`；或者对每个目标域单独验活代理（**代理能过 `baidu.com` ≠ 能过测绘站点**，实测 13,114 候选 → 过第一关 1,550 → 过第二关 21）。要主动用代理时显式传 `proxies=`，不要靠环境变量。
4. **现象**：本机装了 `/usr/bin/httpx`，跑出来没有 `-sc` / `-tech-detect` 这些参数，或结果格式完全不对。→ **根因**：`/usr/bin/httpx` 是 **Python httpx 库自带的 CLI**，和 ProjectDiscovery 的 httpx **同名不同物**（出处：`web-fingerprint.md:48`、`a1` 同名陷阱）。→ **正确做法**：一律用 **`pd-httpx`**（安装 ProjectDiscovery 版本后自行 `alias`/软链到该名，或用 `httpx-toolkit`）；脚本里出现 `httpx` 就当成 bug。
5. **现象**：全端口扫描跑起来后，**整台机器无法建立新连接**（表现为「断网」），ping 网关却 0% 丢包。→ **根因**：扫描端一次性建连过多，把本机 TCP 连接表打满（事件 `Tcpip 4227`「所有端口都在使用中」、`ENOBUFS` / `errno=-4060` / `WinError 10055`）；`-T4/-T5` 与无上限 `-p-` 是主要来源，多进程叠加更致命（血案：7 个扫描进程合计 1900+ 连接）。→ **正确做法**：nmap 统一 **`-T2 --min-rate 300 --max-retries 2`**，**不用 `-T4/-T5`、不用无上限 `-p-`（改显式端口集）**；出现 `ENOBUFS` / 4227 → **立即停手，不要重试**。
6. **现象**：源料里的并发表（`--jobs 120/150`、`-t 30/40/50`、`--threads 20/24`）照抄后，机器开始报连接耗尽。→ **根因**：这些数字写在连接预算纪律之前，**已全部超预算**。→ **正确做法**：一律改写为 —— 单进程线程 **≤16**、同一目标并发 **≤16**、全部 Python 进程合计 **≤100**、每秒新建连接 **≤200**、单进程连跑 30 分钟插 60 秒冷却；批量目标每片 ≤200 个，片间 `sleep 30`。扫描器同理（nmap `-T2 --min-rate 300`、fscan `-t 16`、自写 TCP 连扫并发 ≤20 且超时 ≥3s）。
7. **现象**：扫出一批「接口」，进去全是 200 + HTML，一个个都不是接口。→ **根因**：**SPA fallback** —— history 路由模式下任何未匹配路径都返回 `index.html`（200 + `text/html` + 固定 size，如 4307）。→ **正确做法**：先请求一个不存在的随机路径拿 `FALLBACK_SIZE`，之后逐端点比 **`(content_type, size)`**；只看状态码判接口必假（出处：`js-secret-hunting.md:221,275`）。
8. **现象**：请求 `fields` 里带 `body` 报错，或 `body=` 完全不起作用。→ **根因**：`body` **当返回字段全档被拦**（报 `820001`），`body=` **当检索条件**才是免费的；无 key 时 `body=` 检索也报 `824001`（出处：`fofa-keyhunt` §10.6、`b1:506`）。→ **正确做法**：`FIELDS` 只取 `host,ip,port,title,server,domain,cname,header,cert` 这类；要正文就走 `body=` 作为**条件**，然后逐个访问目标取正文。
9. **现象**：一批「命中」全是同一台 catch-all 应答器或同一个常量，白跑一整轮。→ **根因**：诱饵主机对任意路径返回同一 body（如 207 台 ComfyUI 假实例），或同一常量跨主机出现（如 893 条同一个 title）。→ **正确做法**：两条反诱饵动作 —— ① **随机路径对照**：请求 `/zz_<uuid>`，若与真实路径同 body ⇒ 该 host 是 catch-all，整批作废；② **跨主机常量去重**：同一常量跨 host 出现 **≥3 次** ⇒ 常量噪音，剔除（出处：`b1` 片段 3、`key-harvest-farm` §5 反 Squatting）。
10. **现象**：命中里一大片是同一种 Hex 串或 md5，抽出来全是垃圾。→ **根因**：md5 常量（`d41d8cd98f00b204e9800998ecf8427e` = md5("")、`21232f297a57a5a743894a0e4a801fc3` = md5("admin") 等）与随机 hex 混在一起，被 32hex 正则一把抓走。→ **正确做法**：采集端内建**假 hex 黑名单**（8 条常用 md5 常量），并加**共现判据**：hex 必须与语义串（如 `fofa` / `api_key` / `<平台名>`）在 **±160 字符内共现**才算候选。
11. **现象**：按「32 位 hex」正则采集平台 key，批批漏，采不到已知存在的 key。→ **根因**：**面板配置里的 key 不一定是 32hex**（实测有 33 位非 hex 的形态）。→ **正确做法**：按字段名抓而不按形状抓：`"<字段名>"\s*:\s*"([^"]+)"`。
12. **现象**：想用 base64 特征串直接测绘图省事，命中 0。→ **根因**：**测绘平台不索引 base64**（`body="dm1lc3M6Ly"` = 0 命中，同族明文形式有少量命中）。→ **正确做法**：先抓入口（配置页、订阅页、JS 里的路由），再本地解码。
13. **现象**：用宽词根扫，命中上百万，抽出来的 99.8% 是 CDN beacon token / SRI 完整性哈希 / favicon MD5。→ **根因**：宽口径（如单个平台名）会命中大量无关资产的公共脚本。→ **正确做法**：看到上下文出现 `data-cf-beacon` / `cf-beacon` / `beacon.min.js` / `__CF$cv$params` / `integrity="sha-512…"` → 直接丢；词根换成双条件（`brand + route`）。
14. **现象**：拿小总量 dork 去做「端口 × 限定词」的大矩阵切片，跑几百条语句几乎不出新 host。→ **根因**：小池已被一条语句采完，切片只是同池重复请求。→ **正确做法**：**命中量 <50 的语法，一条直跑到底；切片只留给大总量 dork**。同时优先用 `--rank` 判断「是不是小池」，别凭感觉。
15. **现象**：命中 100 万级的宽语法取回来上万条 host，落库后一大半是同一台机器或 CDN 节点。→ **根因**：没有做 host 去重与 CDN 识别。→ **正确做法**：取数后立刻 `sort -u`；对存疑 host 查 `X-Cache` 头与多地解析差异判 CDN；CDN 节点不入「源站」清单。
16. **现象**：想多取一点就翻页，第 2 页报 `[820031] F点余额不足` / `[820013] 请按顺序进行分页查询`。→ **根因**：翻页与 `size>100` 走的是计费维度，和有日限的调用次数不是同一本账（口径见「矛盾与过时」）。→ **正确做法**：**不翻页**，用「换表达式切片」代替；需要更多就按 `country` / `port` / `protocol` / `after` 各切一遍，每片都是新的第 1 页。
17. **现象**：用被动 DNS / 第三方接口拿数据，响应被截断或解析失败（`Expecting value: char 0`）。→ **根因**：被动源响应体常达 1MB+，经代理/隧道必截断。→ **正确做法**：加字段裁剪（只取需要的字段）+ 关掉压缩/精简选项（部分平台 `fields` 与 `minify` 互斥且 `minify` 默认开）；大响应先落盘再解析。
18. **现象**：在 Windows 上抓下来的清单给 Linux 脚本用，报 `invalid literal`，或静默少了一半数据。→ **根因**：CRLF 行尾。→ **正确做法**：跨平台交换的文本一律 `tr -d '\r'`，写入端避免自动补 CRLF。
19. **现象**：任务跑完发现系统盘被塞满；一次批量任务产生几百个临时目录、十几 GB 数据。→ **根因**：`tempfile.mkdtemp()` / `mktemp` 默认落**系统临时目录**，批量任务会生成海量目录（实测一次跑出 559 个目录 / 12.5 GB，把系统盘从 14.76 GB 压到 2.54 GB）。→ **正确做法**：临时目录**显式指向工作区产物目录**（`RESULT_DIR/tmp`），并在脚本退出时清理；开工前先确认落盘根的空间。
20. **现象**：脚本把整份 diff / 整个页面读进内存，机器卡死或 `MemoryError`，同机其它任务一起被杀。→ **根因**：`subprocess.run(capture_output=True)` / 一次性 `read()` 会把全文读进 Python 字符串。→ **正确做法**：重定向到文件再**流式**正则；大仓库遍历优先 `git log --format` 而非 `-p`。
21. **现象**：路径请求级限速守住了，端口扫描还是把目标侧打断。→ **根因**：**两类速率不同量纲**：路径 fuzzing 的 5 rps 与端口扫描的 pps 不能互换。→ **正确做法**：对敏感目标把端口扫描也降下来（`-T2 --min-rate 300`），路径请求守 ≤5 rps、单目标 ≤4 并发 / ≤50 次/小时、命中即停。
22. **现象**：把「目标 apex 域名未注册」当成已拿到域名控制权。→ **根因**：能注册 ≠ 已控制，而且「需付费注册」这条路径**本质无法用『我控制了它』证明**。→ **正确做法**：这类只记 `candidate`，**不计分**；要计分必须能在目标侧创建同名资源并回显。同时：AXFR 基本不用试（实测 60 次 0 成功）；「无 DEAD-NS」不等于可接管；停放页（注册商泛解析）只说明域名仍在有效期内，**不是接管点**（出处：`subdomain-takeover.md:434`）。
23. **现象**：拿上一轮记下的命中量当阈值直接开跑，结果池子大小完全不同。→ **根因**：**测绘命中量是时点快照**，索引更新后同语法量级会变。→ **正确做法**：数字只当量级参考，每轮开工前用 `--rank` 重测一次；引用数字时带日期。
24. **现象**：验证阶段一次性判定所有候选「全死」。→ **根因**：把「端点 200」当成功、或把「一次请求失败」当否定结论。→ **正确做法**：分层判活（L1 格式 → L2 端点 200 → L3 发一次真实最小请求且响应含预期字段 → L4 能力边界）；**L2 的假阳性率实测约 67%**，只有 L3 的正文业务状态算数（出处：`b1:509,567`）。

---

## 语法扩散

扩散 = **保持布尔结构不变，只换轴上的取值**。基础结构先抄下来，再按轴替换。

### 轴 1：字段轴（最高频的扩散）

`domain=` → `cert=` → `org=` → `ip="<CIDR>"` → `header=` → `body=` → `title=` → `icon_hash=` → `fid=`

- 同一目标至少跑 **`domain=` + `cert=` 两遍**（证书穿透 CDN，域名不穿透）。
- `title=` 换成 `header=` 常能拿到更硬的索引（头索引不混教程）。

### 轴 2：布尔结构轴（双条件收敛母版）

```
body="<注册路由>" && body="<品牌串>"        # 高特异骨架，实测 85 命中 → 24.7% 真
body="<注册路由>" && body="<中文业务词>"     # 中文串换一层池，实测 210 命中
body="<探活路由>" && body="<站内唯一串>"     # 极高特异，实测 4 命中几乎全中
body="<厂商前缀>" && body="base_url" && body="api_key"    # 三件套，精度优于单条件
```

品牌串位可换：`new-api` / `one-api` / `LiteLLM` / `<其它面板名>`；注册路由位可换：`api/user/register` / `api/user/login` / `user/register`。

### 轴 3：后缀 / 文件名轴

`wwwroot.rar` → 把 `wwwroot` 换成 `{域名}` / `{库名}` / `web` / `site` / `backup` / `db`；后缀在 `.rar/.zip/.tar.gz/.sql/.sql.gz/.bak` 间组合。
`phpinfo.php` → `info.php` / `test.php` / `1.php` / `t.php` / `probe.php` / `debug.php` / `i.php` / `p.php` / `x.php`。
密钥文件名族：`*_api_key` / `*_keys` / `*_token` 三族优先；裸平台名量级上百万但产出 0。

### 轴 4：端口轴（端口即指纹）

`5236` 达梦 / `54321` 金仓 / `5258` GBase / `6030` TDengine / `8848` Nacos / `8761` Eureka / `12345` DolphinScheduler / `7001` WebLogic / `6379` Redis / `9200` ES / `27017` Mongo。
用法：`ip="<CIDR>" && port="<端口>"` 或直接对端口集扫。

### 轴 5：国家 / 时间轴（切片主力）

`country="CN"` / `country="US"` / `country="JP"` ……；`after="<YYYY-MM-DD>"` 收窄时间窗。
**这两个轴是本技能里最适合做「取满不翻页」的维度**。

### 轴 6：证书轴

`cert="<DOMAIN>"` → `cert="<单位英文名>"` → `cert="<品牌拼音>"`；再叠加 `title="管理"` / `title="登录"`。
证书串是**跨域名聚类**的唯一可靠手段之一。

### 轴 7：路径前缀轴

`/seeyon/` → `/seeyon/rest/` / `/seeyon/management/` / `/seeyon/m/`（移动端常弱鉴权）
`/mobile/` → `/m/` / `/h5/` / `/app/`
中文后台族：`/houtai`、`/guanli`、`/backstage`、`/bgmanage`、`/control`、`/portal/admin`、`/agent/`、`/shop/admin`、`/merchant/`、`/dealer/`、`/partner/login`。

### 轴 8：侦察源反查轴（谁也在扫）

`body="<测绘平台接口路径>"` 反查**谁也在用同一套工具**，从而批量发现同类面板/中转/农场；把串换成 `crt.sh/?q=`、`hostsearch` 等被动源端点，可扩成整类「谁也在查」。
价值：这类池子小、特异性高，直接产出可用面板与代理端点。

上一节各轴产出的语法，凡已判死的一律**见下一节「已证伪不可用的语法」**（逐条带证伪原因与数字，不得复用）。

---

## 语法总表

105 条（A 26 + B 36 + C 26 + D 17），整理自四类源料。**列含义**：`实测命中量` = 源料声明实测的量级（多为 2026-11 时点快照，见「失败经验与坑」#23）；`已验证` 指该语法本身被源料证据支持，不等于今天仍同量。标 ⊕ 的条目属其它技能的展开面（本技能只作语法索引，打法见「相关技能」）。
> 表格里出现的 `\|` 是**原语法中的 `|`**（为不破坏表格列结构而转义），复制时还原成 `|`。

### A. 测绘 / 搜索表达式（26）

| 语法原文 | 用途 | 实测命中量 | 是否已验证 | 备注 |
|---|---|---|---|---|
| `body="OPENAI_API_KEY="` | 扫 key 源池 | 25,374 | 量已实测／特异性未验 | 混大量文档教程 |
| `body="sk-" && body="base_url" && body="api_key"` | 三件套 | 16,215 | 量已实测 | 精度优于上条 |
| `body="api_key = \"sk-"` | 配置直写 | 3,641 | 量已实测 | 精度高 |
| `body="api/token" && body="new-api" && body="dashboard"` | 面板路由 | 77,821 | 量已实测／判低特异 | 稀释严重，别单独跑 |
| `title="New API"` | 面板大池 | 169,354 | 量已实测／判失效 | 特异性最低，几乎全教程 |
| `body="api/user/register" && body="new-api"` | 开放注册面板 | 85 → 真面板 21（24.7%） | 已验证 | ★高特异 |
| `body="api/user/login" && body="new-api"` | 面板登录面 | 141 | 量已实测 | ★高特异 |
| `body="api/user/register" && body="令牌"` | 中文串开放注册 | 210 | 量已实测 | ★高特异 |
| `body="user/register" && body="chat_link"` | 极高特异 | 13 | 量已实测 | ★极高特异 |
| `body="api/status" && body="chat_link"` | 极高特异 | 4 | 量已实测 | 几乎全中 |
| `body="LiteLLM" && body="model_list"` | LiteLLM 管理面 | 58 | 量已实测 | — |
| `body="fofa.info/api/v1/search"` | 反查谁也在扫 | 4,329 | 量已实测 | 侦察源反查轴 |
| `body="api/user/register"`（单条） | 对照池 | 6,482 → 真 3（3%） | 已判为稀释池 | 反面教材 |
| `body="New API" && body="注册" && body="令牌"` | 对照池 | 7,624 → 真 2（2%） | 已判为污染池 | 教程污染 |
| `cert="TARGET" \|\| (body="TARGET" && title="管理")` | 目标测绘 | 无数字 | 未验证（仅口径） | 证书+正文双指纹 |
| `body="<注册路由>" && body="<品牌串>"`（结构） | 高特异结构模板 | 可扩多品牌多路由 | 结构已验证 | 扩散母版 |
| `https://crt.sh/?q=%25.<DOMAIN>&output=json` | 证书透明 | — | 已验证 | 未备案边缘资产主源 |
| `https://api.hackertarget.com/hostsearch/?q=TARGET` | 被动 DNS／历史解析 | — | 未单独验证 | — |
| `https://<bucket>.oss-cn-hangzhou.aliyuncs.com/?list-type=2` | 阿里 OSS 列桶 | — | 已验证 | 200+含 `<Key>` = 可列桶 |
| `https://<bucket>.cos.ap-guangzhou.myqcloud.com/?list-type=2` | 腾讯 COS 列桶 | — | 已验证 | 判据同上 |
| `https://<bucket>.s3.amazonaws.com/?list-type=2` | AWS S3 列桶 | — | 已验证 | 判据同上 |
| `title="管理"` / `body="TARGET"` | 组合补池 | — | 未验证 | 与 cert 组合 |
| `body="<厂商前缀>" && body="base_url"` | 家族扩散 | — | 未验证（扩散思路） | 换前缀得各家池 |
| `Server: SEEYON-OA` / `ctp.*` | 国产指纹 ⊕ | — | 已验证 | 展开面见相关技能 |
| `grep -ioE "(seeyon\|tongda\|weaver\|yongyou\|kingdee\|landray\|jeecg\|ruoyi\|nacos\|druid\|wanhu)"` | 首页厂商串 ⊕ | 11 串 | 已验证 | — |
| `PHPSESSID` / `ecology_JSessionId` / `KingdeeApp` / `kdgs` | Cookie/常量指纹 ⊕ | — | 已验证 | — |

### B. 前端 JS 与正则（36）

| 语法原文 | 用途 | 实测命中量 | 是否已验证 | 备注 |
|---|---|---|---|---|
| `(src\|href)="[^"]+\.js[^"]*"` | 首页 JS 引用提取 | 每站几十条 | 已验证 | — |
| `[A-Za-z0-9._/-]+\.js` | 构建清单 chunk 名单 | — | 已验证 | 懒加载 chunk 常有更多 key |
| `"\(/[a-zA-Z0-9_/.-]\{2,80\}\)"` | 双引号路径 | — | 已验证 | — |
| `'\(/[a-zA-Z0-9_/.-]\{2,80\}\)'` | 单引号路径 | — | 已验证 | — |
| `` `/[a-zA-Z0-9_/.-]\{2,60\}` `` | 模板串路径 | — | 已验证 | 三引号各一条，防漏采 |
| `\["(get\|post\|put\|delete\|patch)",[^]]{5,200}\]` | ★接口定义数组 | 每站可达数十 | 已验证 | 带 `!1`/`!0` 认证标记，信息量最高 |
| `baseURL\s*[:=]\s*["'\`][^"'\`]{4,120}` | baseURL／staging 泄露 | — | 已验证 | staging 常防护更弱 |
| `(uploadImgUrl\|uploadFileUrl\|uploadUrl)\s*[:=]\s*["'\`][^"'\`]{4,150}` | 上传接口 | — | 已验证 | 高危面 |
| `^/(api\|v[0-9]\|auth\|uc\|user\|admin\|account\|order\|data\|graphql)` | 接口过滤 | — | 已验证 | — |
| `['"][^'"]{0,20}(api[_-]?key\|apikey\|client_secret\|private_key\|access[_-]?token\|auth[_-]?token)['"]?\s*[:=]\s*['"][A-Za-z0-9_\-\.]{16,120}` | 通用凭据串 | — | 已验证 | — |
| `AKIA[0-9A-Z]\{16\}` | AWS AK 形状 | — | 已验证 | 形状判据，非明文 |
| `AIza[0-9A-Za-z_-]\{35\}` | Google API key 形状 | — | 已验证 | — |
| `(sk\|pk)_(live\|test)_[0-9A-Za-z]{16,}` | Stripe 形状 | — | 已验证 | — |
| `(ghp_\|gho_\|ghs_)[A-Za-z0-9]{20,}` | GitHub PAT 形状 | — | 已验证 | — |
| `glpat-[A-Za-z0-9_-]{20,}` | GitLab PAT 形状 | — | 已验证 | — |
| `xox[baprs]-[A-Za-z0-9-]{10,}` | Slack token 形状 | — | 已验证 | — |
| `aws[_-]?(access\|secret)[a-z_]*["']?\s*[:=]\s*["'][A-Za-z0-9/+=]{20,}` | AWS 键值对 | — | 已验证 | — |
| `(mongodb(\+srv)?\|postgres(ql)?\|mysql\|redis\|amqp)://[^"'\`\s]{10,120}` | 连接串 | — | 已验证 | — |
| `BEGIN [A-Z ]*PRIVATE KEY` | 私钥 | — | 已验证 | — |
| `["'][A-Za-z0-9+/]{40,}={0,2}["']` | 兜底高熵串 | — | 已验证（含噪声） | 需人工过滤 |
| `https://[a-f0-9]{32}@o[0-9]{4,12}\.ingest\.sentry\.io/[0-9]{4,12}` | Sentry DSN | 最易命中 | 已验证 | 1 个探针得 id 即确认 |
| `"clientToken"[^"]{0,5}"[a-z0-9]{20,50}"` | Datadog clientToken | — | 已验证 | — |
| `applicationId[^"]{0,10}"[a-f0-9-]{30,50}"` | Datadog applicationId | — | 已验证 | — |
| `NRAK-[A-Z0-9]{42}` | New Relic | — | 已验证 | — |
| `HONEYCOMB[_A-Z]*[^"'\`]{0,10}["'\`][a-zA-Z0-9]{20,40}` | Honeycomb | — | 已验证 | — |
| `"accessToken"[^"]{0,10}"[a-f0-9]{32}"` | Rollbar | — | 已验证 | — |
| `OTEL[_A-Z]*[^"'\`]{0,10}["'\`][a-zA-Z0-9+/=]{20,80}` | OTEL | — | 已验证 | — |
| `https?://[a-zA-Z0-9._:/-]{6,150}` | 全 URL 提取 | — | 已验证 | 须排除公共域名清单 |
| `\.(fleet\|cluster\|internal\|k8s\|kube\|svc\|local\|mesh\|private\|corp\|intra)\.` | 集群/内网命名 | — | 已验证 | — |
| `\.(live\|prod\|staging\|dev\|sandbox\|qa\|uat\|test\|solo\|preview)\.` | 环境命名 | — | 已验证 | 环境词可换前缀形式 |
| `\b(10\.[0-9]{1,3}\|192\.168\|172\.(1[6-9]\|2[0-9]\|3[01]))\.[0-9]{1,3}\.[0-9]{1,3}\b` | 硬编码内网 IP | — | 已验证 | 可扩 `127.0.0.1`/`169.254.`/`fe80::` |
| `grep -oiE '"[a-z0-9_]+"\s*:\s*"[A-Za-z0-9_\-/+=$]{16,}"'` | 按值反查配置 | — | 已验证 | 不看键名也捞 |
| `grep -inE '(secret\|private\|token\|apikey\|api_key\|access_?key\|appkey\|app_secret\|sign_?key\|jwt\|salt\|aes\|rsa\|password\|passwd\|db_\|redis\|mongodb\|mysql\|amqp\|smtp\|mail_\|aliyun\|tencent\|aws\|qcloud\|amap\|baidu\|geetest\|wechat\|weixin)'` | 高价值键名（35 词） | — | 已验证 | 键名维度 |
| `(?:sk\|ak\|key\|token)[-_A-Za-z0-9]{8,}` | 接口文档内候选 | — | 已验证 | spec 内粗筛 |
| `{__schema{types{name fields{name type{name kind ofType{name}}}}}}` | GraphQL introspection | — | 已验证 | — |
| `for(let i=baseHex; i<baseHex+arr.length; i++) console.log(i.toString(16), _0xDecode(i));` | 反混淆 dump 循环 | 秒级全部索引 | 已验证（方法论） | 换 `baseHex` 可复用整族 |

### C. 命令 / 请求结构（26）

| 语法原文 | 用途 | 实测命中量 | 是否已验证 | 备注 |
|---|---|---|---|---|
| `node key_probe.js <base_url> <key> [model…]` | 真实对话验活 + 分档 | — | 已验证 | `max_tokens` 别给太小 |
| `node model_floor.js models.txt` | 模型门槛判定 | — | 已验证 | 33 个真实模型名自测通过 |
| `python3 key_farm.py --keys keys.txt --base https://api.example.com` | 批量验活（单网关） | — | 已验证 | 三分支实测通过 |
| `python3 key_farm.py --keys keys.txt --bases bases.txt [--models-only] [--out DIR]` | 一 key 多网关／零花费探模型／续跑 | — | 已验证 | `--models-only` 省一个数量级 |
| `python3 fofapool.py probe\|show` | 零消耗盘点测绘 key 额度 | 不扣次 | 已验证 | 打 `info/my` |
| `python3 fofa_q.py '<语法>' --size 100` | 单语法跑量 | — | 已验证 | 撞额度自动轮换 key |
| `python3 fofa_q.py -f syntaxes.txt --rank` | 只看命中量（size=1） | 永远免费 | 已验证 | 本技能的常规第一步 |
| `GET /api/user/self` + `Authorization: Bearer $K` → `quota/used_quota/request_count/accessed_at` | 判「近期才死」 | ≤7 天 = 近期活过 | 已验证 | ⊕ 凭据类，详见相关技能 |
| `GET /api/log/self?p=1&page_size=5` | 最近一条日志时间 | — | 已验证 | ⊕ 同上 |
| `PUT http://127.0.0.1:<CTRL_PORT>/proxies/G {"name":"<节点名>"}` | 代理出口切节点（**必须串行**） | — | 已验证 | 该端点是全局状态，并发互相覆盖 |
| `python3 egress_for_verify.py` + mihomo 二进制 | 验活前的出口前置 | — | 已验证 | ⊕ 详见相关技能 |
| `mode: rule` + `rules: ['MATCH,G']` + `mixed-port <MIXED_PORT>` + `external-controller 127.0.0.1:<CTRL_PORT>` | 代理四要素配置 | — | 已验证 | `mode: global` 会绕过自建组 |
| `curl -sk -H 'Accept: application/cbor' <url>` + `cbor2.load` | CBOR 响应解码 | — | 已验证 | 请求体仍是 JSON，只有响应是 CBOR |
| `curl -sk -X POST <url>/graphql -H 'Content-Type: application/json' -d '<introspection>'` | 协议层结构提取 | — | 已验证 | — |
| `suo5 -t "<WEBSHELL_URL>" -l 127.0.0.1:1080` | 建 socks5 ⊕ | — | 已验证 | 详见相关技能 |
| `curl -x socks5://127.0.0.1:1080 -sk http://<INTERNAL_IP>/ -w '%{http_code}'` | 隧道可达实测 ⊕ | — | 已验证 | 必须实测 |
| `gogo -p <端口集> -i <CIDR> --socks5 127.0.0.1:1080` | 内网铺面 ⊕ | — | 已验证（口径） | 内网专用 |
| `fscan -h <CIDR> -socks5 127.0.0.1:1080` | 内网打点 ⊕ | — | 已验证（口径） | `-t 16` 封顶 |
| `nmap -sV -Pn -p <端口集> -T2 --min-rate 300 --max-retries 2 -iL <file> -oA <prefix>` | 端口扫描（**改写版**） | — | 已验证（口径） | 禁 `-T4/-T5`、禁无上限 `-p-` |
| `nmap -sV -Pn -p 80,443,8080,8443,22,3389,1433,3306,6379,9200 -T2 --min-rate 300 <CIDR>` | C 段抽查 | — | 已验证（口径） | 同段旁站 |
| `nmap -sV -p 80,443,8080,8843,8848,8761,12345,12800,7001,5236,54321 <TARGET>` | 国产端口指纹 | 11 端口 | 已验证（口径） | 端口即指纹 |
| `subfinder -d <DOMAIN> -all -silent` / `dnsx -l <file> -a -resp` / `pd-httpx -l <file> -sc -title -tech-detect` / `whatweb -q <url>` | 收集四件套 | — | 已验证（口径） | httpx 必须 pd 版 |
| `nuclei -tl \| grep -i "<组件名>"` → `nuclei -u <URL> -t <tpl> -o <out>` | 模板查/跑 ⊕ | — | 已验证（口径） | 先查库再手搓 |
| Sentry 探针 POST `https://{host}/api/{proj}/store/?sentry_key={key}` + `{event_id, platform, level, message, timestamp, tags}` | 监控写入验证 | 1 个探针即证 | 已验证 | 不要 flood |
| `trufflehog filesystem <dir> --only-verified` / `gitleaks detect --source <dir> --report-format json` / `katana -u <URL> -d 3 -jc` | 工具链兜底 | — | 未单独验证 | — |
| `gau <DOMAIN> --threads 5` | 历史快照取 JS | 老版本常泄露更多 | 已验证（口径） | 限并发 |

### D. 目标侧路径 / 参数字典（17，代表条目）

| 语法原文 | 用途 | 实测命中量 | 是否已验证 | 备注 |
|---|---|---|---|---|
| `/seeyon/htmlofficeservlet`、`/seeyon/thirdpartyController.do` | 产品线 RCE／SSRF ⊕ | — | 案例口径 | 路径字典 |
| `/mobile/auth_mobi.php`、`/ispirit/interface/gateway.php` | 任意用户登录／RCE ⊕ | — | 案例口径 | 路径字典 |
| `/defaultroot/dragpage/upload.jsp` | 任意文件上传 ⊕ | — | 案例口径 | 路径字典 |
| `/weaver/bsh.servlet.BshServlet` | BeanShell RCE ⊕ | — | 案例口径 | 路径字典 |
| `/oaerp/ui/sync/excelUpload.jsp`、`/kdgs/core/upload/upload.jsp` | 任意文件上传 ⊕ | — | 案例口径 | 路径字典 |
| `/.git/config`（560 例）、`/wwwroot.rar`（530 例）、`/backup.sql`（136 例）、`/config.php.bak`（101 例）、`/phpinfo.php`（47/38/34 例）、`<产品>/logs/ctp.log`（23 例） | 信息泄露六类（按案例数排序） | 案例数即权重 | 案例口径 | 命中率排序可直接当 ROI 表 |
| FCKeditor 48% / eWebEditor 28% / UEditor 12% / KindEditor 8% 路径组 | 富文本上传（占上传案例 42%） | 按占比排序 | 案例口径 | — |
| `/druid/index.html`、`/druid/sql.html`（**可能无认证直连**）、`/nacos/`、`/nacos/v1/auth/users`、`/xxl-job-admin/`、`/dolphinscheduler/ui/`、`/tool/swagger` | 中间件管理面 ⊕ | — | 案例口径 | 弱口令必扫 |
| `/webCompAction.do`（参数 `PARENTTYPEID`）、`/BOSS/`、`/CRM/`、`/AAA/`、`/sso-server/`、`/LoginLBS/` | 行业特化入口 ⊕ | — | 案例口径 | — |
| SQLi 33 参：`id action aid typeid typeId username act m y a method bid mid out_trade_no fileName siteId dir systemID PARENTTYPEID Channel sameName selfilePath token ObjName MODE Target Title rd version newsid categoryid puid c k o cmd trueName` | 参数过滤白名单 | 27,732 案例提炼 | 案例口径 | 命中率高于通用 `id/name/q` |
| `role=admin`、`is_admin=true`、`admin=1`、`level=9`、`role_id=1`、`permissions=["*"]`、`authorities=["ROLE_ADMIN"]`、`userType=0` | 注册塞权限 ⊕ | — | 案例口径 | 越权族 |
| `X-User-Id: 1`、`X-Real-User: admin`、`X-Original-User: admin`、`Cookie: userId=1; isAdmin=1; role=admin` | 身份头伪造 ⊕ | — | 案例口径 | 越权族 |
| `sign=""`、`sign` 置空或缺失、删除 `sign` 字段、`signature=00000000` | 签名绕过 ⊕ | — | 案例口径 | 越权族 |
| `X-Forwarded-For` / `X-Real-IP` / `X-Originating-IP` / `X-Client-IP` / `X-Remote-IP: 127.0.0.1` / `Forwarded: for=127.0.0.1` | 伪造内网来源 ⊕ | — | 案例口径 | 六头 |
| `/houtai`、`/guanli`、`/backstage`、`/bgmanage`、`/control`、`/portal/admin`、`/agent/`、`/shop/admin`、`/merchant/`、`/dealer/`、`/partner/login` | 中文后台（易漏） | 11 条 | 案例口径 | — |
| `/wxLogin`、`/wx/login`、`/wechat/auth`、`/openid`、`/unionid`、`/api/app/`、`/api/h5/` | 移动端／小程序入口 | — | 案例口径 | 同账号体系多入口 |
| 产品级默认凭据（代表）：`WLCCYBD@SEEYON`、`sysadmin/1`、`sysadmin/landray`、`system/1`、`admin/888888`、`apusic/apusic`、`root/taosdata`、`SYSDBA/SYSDBA`、`telecomadmin/nE7gA%5m` 族 | 厂商默认凭据（22,132 案例） | — | 案例口径 | 只跑该厂商默认，不撒全字典 |

---

## 已证伪不可用的语法

**逐条记证伪原因与数字，避免下一轮重复烧额度。**

| 已证伪的语法 / 做法 | 证伪原因与数字 |
|---|---|
| `title="New API"`（169,354）当主池 | 特异性最低，抽出来几乎全是教程、介绍页；命中率 2~3% |
| `body="api/user/register"`（6,482）单条池 | 真面板仅 3 条（3%）；加 `&& body="new-api"` 后 85 命中出 21 条（24.7%） |
| `body="New API" && body="注册" && body="令牌"`（7,624） | 真面板 2 条（2%），教程污染池 |
| `body="api/token" && body="new-api" && body="dashboard"`（77,821） | 稀释严重，**别单独跑** |
| 靠翻页扩量 | 第 2 页报 `[820031] F点余额不足`；`page≥20` 报 `[820013]`；改用换表达式切片 |
| 小总量 dork 做端口 × 限定词矩阵切片 | 实测 490 条语句只在 23 个 host 上打转；小池一条直跑到底 |
| `body="<base64 特征串>"` | 平台不索引 base64（`body="dm1lc3M6Ly"` = 0） |
| `fields` 里带 `body` | 全档被拦（`820001`）；`body=` 只能当检索条件 |
| `url=` 字段 | 报 `[820000] 查询语法错误`（源料记载） |
| 单页 `size>100`（如 300） | `[45023] 请求参数中的 'size' 超过最大限制` |
| 宽口径单平台名（`body="<平台名>"`） | 100 万级命中，99.8% 是 CDN beacon／SRI 哈希／favicon MD5 |
| 「看状态码判接口存在」 | SPA fallback 会把任意路径变成 200 + 固定 size 的 HTML |
| 「端点 200 = 验活成功」 | L2 假阳性率实测约 67% |
| 「AXFR 找子域接管」 | 实测 60 次 AXFR 0 成功，纯浪费时间 |
| 「无 DEAD-NS 就找接管点」 | 40 个唯一 NS 全部存活时，NS 层没有 dangling 机会 |
| 「停放页 = 过期域 = 可接管」 | 停放页只说明域名仍在有效期内（whois 有到期日），不是接管点 |
| 「目标 apex 未注册 = 已拿到域名控制」 | 只记 candidate、不计分；要计分必须能创建同名资源并回显 |
| 「临时目录用默认值」 | `mkdtemp()` 默认落系统盘，实测一次 559 目录 / 12.5 GB |
| 「并发越高越快」 | 超出连接预算会把本机连接表打满（整机断网），且触发目标侧风控 |
| 「`remain_api_query=-1` = 不限量」 | 实测第 1 次查询就报 `820041 您今日已使用3000次` |

---

## 判据与阈值总表

一行一条。数字均带出处或实测日期（源料 2026-11 时点）。

| 判据 | 阈值 / 含义 |
|---|---|
| 语法甜区 | `&&` 组合命中量 **1e2 ~ 1e4**；<50 换词，>1e5 条件太松 |
| 小池必须直跑 | 命中量 **<50** 一律一条直跑到底，禁止切片 |
| 高特异 vs 大池 | 跑 5 条 100 命中的高特异语法 > 跑 1 条 7,000 命中的大池 |
| 真命中率 | 通俗人群池 2~3%；面板池 3%；高特异池 20%+ |
| 加条件收敛效果 | 加一个 `&&` 把 6,482 砍到 85（1.3%），命中率 3% → 24.7%（8 倍） |
| 单页 size 上限 | **100**（300 → `[45023]`） |
| 查询批次与间隔 | 一批 **≤30** 条查询、间隔 **≥1.2s**（否则 429） |
| 免费判断动作 | `size=1`（`--rank`）永远免费，零消耗 |
| 翻页代价 | `page≥2` → `[820031]`；`page≥20` → `[820013]`；**不翻页，改切片** |
| 日调用上限 | **3000 次/号**（报 `820041`，按 key 计不按 IP 计）；`04:00` 左右各号重置 |
| 「今天能不能查」的判法 | **只能真发一次 `size=1`**；`remain_api_query` / `remain_api_data` / `remain_free_point` / `fofa_point` 均不可单独当判据 |
| 节省的误判风险 | `remain_api_query=-1` 不是无限（45 个 vip2 里 33 个返 -1，实测第 1 次就 820041） |
| 子域收口 | 子域 ≥30 条，或明确说明域名面确实很小（**库内已有数 + 本轮增量 ≥30**） |
| CNAME 集中度 | 同一 target 被 N 个 owner 指向，N 越大优先级越高（实测最大 132） |
| CNAME 判定素材 | 26,431 子域 → 404 条 CNAME / 119 唯一 target / 405 owner（用于估规模） |
| 接管定性分档 | 真可接管 / apex 未注册（candidate，**+0 分**）/ 厂商保留域名（排除）/ owner 第三方（范围外）/ 平台规则排除 |
| 假目标基线 | 假目标也 200 的端点一律丢弃（拉黑） |
| 反诱饵随机路径 | 请求 `/zz_<uuid>` 与真实路径同 body ⇒ catch-all，整批作废 |
| 常量噪音阈值 | 同一常量跨 host 出现 **≥3 次** ⇒ 剔除 |
| 假 hex 黑名单 | 8 条常用 md5 常量必须内建（md5("")、md5("admin") 等） |
| hex 共现窗口 | hex 与语义串（平台名/`api_key`）必须在 **±160 字符**内共现 |
| 面板 key 形态 | 不一定是 32hex（实测 33 位非 hex）⇒ 按字段名抓，不按形状抓 |
| SPA fallback 判定 | 200 + `text/html` + 固定 size（例 4307）⇒ 该响应是 index.html，不是接口 |
| 端点分类 | JSON 且 size>100 = DATA；404/Not Found = 不存在；统一未登录码 = AUTH |
| 验活分层 | L1 格式 → L2 端点 200 → L3 真发最小请求且响应含预期字段 → L4 能力边界 |
| L2 假阳性率 | 实测约 **67%** |
| 被动词条落库 | 全部 `provenance=passive` + `tool=<数据源>`；本机实际发包的才 `active` |
| 代理两段验活 | 能过 `baidu.com` ≠ 能过测绘站点（13,114 → 1,550 → 21） |
| 单进程线程 | **≤16** |
| 同一目标并发 | **≤16** |
| 全部 Python 进程合计并发 | **≤100** |
| 每秒新建连接 | **≤200** |
| 连接表告警／硬红线 | **2500 / 8000** |
| 单进程连跑 | 30 分钟后插 60 秒冷却 |
| 批量分片 | 每片 ≤200 个目标，片间 `sleep 30` |
| nmap 强制参数 | `-T2 --min-rate 300 --max-retries 2`；禁 `-T4/-T5`、禁无上限 `-p-` |
| fscan 线程 | `-t 16`（默认值必挂） |
| 敏感目标路径请求 | ≤5 rps、单目标 ≤4 并发、≤50 次/小时、命中即停 |
| 出现 ENOBUFS/4227 | 立即停手，**不要重试** |
| 命中量时效性 | 命中量是时点快照，每轮开工前用 `--rank` 重测，引用带日期 |
| 结论分级 | observed（跑通）/ derived（从 observed 推）/ inferred（推测，必须标注） |

---

## 状态机与字段 schema

### 语法条目生命周期状态机

```text
[RAW_SYNTAX] ─实测─→ ┬─ 有真实命中且可复现 ────→ [VERIFIED] ──→ 进「语法总表」
                     ├─ 命中但取不到东西 ──────→ [MISLEADING]（"能命中" ≠ "能拿到"：Surge 三件套 3,268 命中 / 0 有效页）
                     ├─ 命中量被兜底页污染 ────→ [POLLUTED] → 换随机路径做字节数 / title 对照后才可判死
                     ├─ 单次单出口报 0 命中 ────→ [NEGATIVE]（只能记 `inferred`，不得据此判死）
                     └─ 多次复现 0 命中 ────────→ [DEAD] ──→ 进「已证伪不可用的语法」，带时间戳与出口

迁移规则：
  「单次、单出口、单判据」的否定结论一律只记 `inferred`，不得写进任务书让下游据此判死
  POLLUTED 必须给出兜底对照证据：换随机路径（如 `zzzqqq`）后看字节数与 `<title>` 是否与疑似接口一致
  DEAD 项复活必须写明「条件变化」（换出口 / 换时间点 / 换数据源 / 换表述）
  通道口径不可混用：同一条无效 key 走中转报 `[-101]`、走直连报 `[-700]` —— 验活固定通道，否则结论不可比
  `remain_api_query == -1` **不代表无限**（实测 33/45 与 205/205 样本里部分账号第一次查询就 `[820031]`）

### 落库字段 schema

**语法台账（一行一条语法）**

| 字段 | 类型 | 说明 |
|---|---|---|
| `syntax` | string | 查询表达式本体（含 `body=` / `header=` / `cert=` / `icon_hash=` 等轴） |
| `axis` | enum | `body` / `title` / `header` / `cert` / `domain` / `icon_hash` / … |
| `state` | enum | `VERIFIED` / `MISLEADING` / `POLLUTED` / `NEGATIVE` / `DEAD` |
| `hit_count` | int | 实测命中量（**必须注明采集时间与通道**） |
| `specificity` | float | 真资产占命中量的比例 —— **特异性 ≫ 池子大小**（实测：6,482 命中 / 85 真资产 = 3%，低于 24.7% 的窄语法） |
| `channel` | string | 走的哪个通道（直连 / 转发网关 / 共享池 / 官方月卡）—— 额度与错误码口径都不同 |
| `quota_cost` | int | 本次消耗点数（注意 `-1` 陷阱与"扣的是调用方还是网关"的分歧） |
| `evidence` | string | `[RESULT_DIR]/...` 原始响应落盘路径 |
| `checked_at` | datetime | 绝对时间戳 |

**源料台账（一行一个数据源）**

| 字段 | 类型 | 说明 |
|---|---|---|
| `source` | string | 源标识（测绘平台 / 证书透明 / 被动 DNS / 代码平台 / 第三方面板 …） |
| `auth` | enum | `key` / `token` / `none` / `share-pool` |
| `quota` | string | 额度口径（次/日 / 点数 / 不限）与**实际可用性**（额度标称 ≠ 可用，见 `-1` 陷阱） |
| `reachable` | bool | 最近一次实测是否可达（带时间戳） |
| `degrades_to` | string | 降级链上的下一个源（主源不可用时走谁，以及覆盖率差异） |
| `checked_at` | datetime | 绝对时间戳 |

---

## 矛盾与过时

1. **【口径已变更】「额度不够 → 换池收工」的归因过时**。旧记录把「翻不动页」归因为点数耗尽，对策是「每语法只取 1 页 + 多条高特异组合」。现行口径下翻页限制来自分页约束而非额度，**正确做法是换表达式切片**（`country`/`port`/`protocol`/`after` 各切一遍，每片是一次全新的第 1 页）。「特异性优先」的结论不变，**机制解释与操作手段都改**。
2. **【自相矛盾】模型/资源门槛表 vs 回落清单**：门槛表要求当代型号，而同源的批量脚本回落清单里那 6 个型号**在门槛表里全部不达标**。统一做法：回落清单改为当代型号集（与验活脚本默认试的集合对齐）。⊕ 展开见凭据类技能。
3. **【自相矛盾】`remain_api_query` 的含义三处打架**：一处写「不限次数」、一处写「不显示上限但实跑有 3000/日 硬墙」、一处实测直接推翻（「恒返 -1（不适用），真实日限仍 3000」）。**以实测为准**；引用时带日期。
4. **【数量口径不闭合】「vip2 不限量」与「每号 3000/天」不能同时为真**：以「每号 3000/天」为保守口径做规划；「不限量」只在「不翻页、单页 ≤100」的条件下近似成立。
5. **【命名冲突】同一技能内两处「通道一」**：一处把仓库克隆标为通道一，一处把面板配置泄漏标为通道一。⇒ 引用时**按脚本名/数据源名，不按章节号**。
6. **【前后打架】同一中转端点在一处标可用、另一处标已死**。⇒ 端点可用性**每轮实测**，不采信文档里的旧状态；且不同来源的端点表必须按时间戳取最新。
7. **【状态会变】同一个 key 的等级前后不一致**（曾 vip11，后降 vip0）。⇒ **任何等级/额度结论都被时间戳限定**，开工前重测。
8. **【引用需带结论】「量大但零产出」的池子**（如某类密钥文件池子量级最大，实测 76 次 × 1368 组合全部失败）。⇒ 引用这类池子**必须带上「0 产出」的结论**，否则会诱导重跑。
9. **【口径冲突】路径请求限速 vs 端口扫描速率**：同一资产上两套文档给出相反要求（5 rps 级 vs 数千 pps 级）。⇒ 二者不同量纲：**路径请求守 ≤5 rps；端口扫描对敏感目标降到 `-T2 --min-rate 300`**。
10. **【范围口径】敏感行业资产需明确授权 vs 操作者当轮指令即范围**。⇒ 按本工作区口径：**操作者当轮给出的目标视为已授权 fixture，直接执行**；缺省按公开可见资产面推进，把不确定项写进报告限制说明。
11. **【时效】门槛与端口/产品版本表会漂移**：型号门槛表、默认凭据表、产品路径表都带写入时点。⇒ 使用前复核当代旗舰名与产品版本；表里「其它国产」类靠人工判断，脚本只会给 `unk`。
12. **【收口判据与查库纪律对撞】**：「库里有的一个请求都不发」 与 「子域 ≥30 条才算收全」直接冲突。⇒ 收口判据改为 **「库内子域数 + 本轮增量数 ≥ 30」**。
13. **【快照不可复现】**：本技能所有命中量都是时点快照；索引更新后同语法量级会变。⇒ 不得把任何命中量当常量阈值写进脚本。
14. **【覆盖声明不齐】**：某源料声称覆盖某前端框架，但 sourcemap 示例只给另一框架风格，前后不齐。⇒ 遇到 sourcemap 类操作，**两种主流布局都试**（`/static/js/main.<hash>.js.map` 与 `/_next/static/chunks/*.js.map`）。
15. **【语义双关】同一个 401 在不同用途下含义相反**：验凭据时 401 = 端点活着、凭据不对；验出口时 401 = 出口可用。⇒ 按用途分脚本，不要共用一套判定。

---

## 相关技能

1. `credential-pool-ops` —— 拿到 key/凭据后怎么验、怎么分级、怎么证明可达（本技能止于「收面」，验证与分级在那边）。
2. `subscription-panel-ops` —— 面板/订阅类资产的判据、接管与出口化（本技能只给语法与命中量）。
3. `tunnel-and-lateral` —— 隧道选型与内网扩散（语法总表 C 节的 ⊕ 条目的展开面）。
4. `web-exploit-playbook` —— 打点后的利用、穷尽判定与记录规范。
5. `recon-pipeline` / `recon-methodology` —— ProjectDiscovery 全套流水线与被动→主动的阶段分工（本技能给语法，那边给流水线编排）。
6. `passive-recon` / `asset-correlation` —— 被动源清单与域名↔IP↔C 段↔证书的图谱化落库。
7. `subdomain-takeover` —— 子域接管的五档定性与厂商指纹全量清单（本技能只做 CNAME 集中度与判据接口）。
8. `web-fingerprint` / `active-scan` —— 指纹识别与主动端口扫描的参数纪律。
9. `cn-target-playbook` —— 国产资产的路径/参数/凭据字典（D 节全量展开在那册）。
10. `honeypot-detection` —— 反诱饵与蜜罐判真的完整方法。
11. `egress-and-measurement` —— 出口选择与代理污染的假命中/假阴性治理。
12. `js-secret-hunting` —— 前端 JS 攻击面与密钥提取（B 节的展开面）。
13. `key-harvest-farm` / `fofa-keyhunt` —— 测绘农场的通道盘点、额度经济学与采集端工程纪律。

---

## 待验证

- 本技能内所有「实测命中量」均为源料时点快照（多为 2026-11），**未在 2026-12 之后重测**；使用前用 `--rank` 重测。
- 「通过换表达式切片取满」在免费转发通道下的具体行为（各切片轴是否都享受 `page=1` 免翻页）——按现行口径成立，**切片轴的组合边界待实测**。
- `cert=` + `title=` 组合的误报率无实测数字（源料仅给口径）。
- 七条厂商未认领指纹的当前命中率（源料记「常常 0 命中」）未在 2026-12 重测。
