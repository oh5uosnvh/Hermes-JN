# EZ 加密中间件（前端 SPA + 后端 API 分离）识别与复现

> 适用：目标站是 SPA 前壳，`/api/*` 直连 404 或返 index，真 API 在分离域且请求路径被加密（JS 含 `EZ_CONFIG`/`API_MIDDLEWARE_KEY`/`X-IV`）。仅限授权测试。

## 1. 提取 EZ_CONFIG（正则在 JS 里取，别手抄）
- EZ_CONFIG 常定义在**主题 bundle JS**（如 `892.*.js`、`appInit-*.js`、`vendor-*.js`）里，形如 `window.EZ_CONFIG={...}`。抓首页 HTML 的 `<script src>` 全部 JS，逐个 grep。
- 正则取字段：`API_MIDDLEWARE_URL:\s*'([^']+)'`、`API_MIDDLEWARE_KEY:\s*'([^']+)'`、`API_MIDDLEWARE_PATH:\s*'([^']+)'`、`API_MIDDLEWARE_ENABLED:\s*(\w+)`、`PANEL_TYPE:\s*'([^']+)'`。
- 关键字段含义：
  - `API_MIDDLEWARE_KEY`：16 字符字符串 → AES-128 key（utf8 直接 16 字节）。**必须正则从 JS 提，手抄错一字符就整轮 400/404。**
  - `API_MIDDLEWARE_URL`：网关主机（如 `https://back.<面板域>`）。
  - `API_MIDDLEWARE_PATH`：密文挂载点（如 `/ez/ez`、`/api-mid/v1`）。
- 面板可能还带一张 `PANEL_TYPE` 与前端路由短码映射表（`{ "/guest/comm/config":"/g/conf", ... }`）。映射表存在 ≠ 加密的必须是短码，见第 4 节验证两条路径。

## 2. 算法（实测还原，两个变体都要试）
- 加密基元固定：**AES-128-CBC + PKCS#7**；key=utf8(KEY 16 字符)。
- **IV**：默认每次请求用 **8 随机字节 → 16 位 hex 字符串**（`os.urandom(8).hex()`）。以 `utf8(ivhex)`（16 字节）作 CBC 的 IV，并把**同一个 hex 串**放进请求头 `X-IV`。
  - **服务端不校验 IV 新鲜度**：可自选一个**固定 IV**(任意 16 hex)，把某条固定明文路径的密文**预计算成常量 URL**——之后批量枚举(如整数 token)只换 body，无需每次算 AES、也不必在各机器装 `cryptography`(仅需 `requests`)；这是把 EZ 网关枚举做成高吞吐的关键优化。
- **payload 是双层 base64**：`cipher_b64 = base64.standard(AES(plaintext))`，再 `outer = base64.standard(cipher_b64.encode())`（即 JS 的 `btoa(<CryptoJS AES.toString()>)`）。
- 最终 URL：`<API_MIDDLEWARE_URL><API_MIDDLEWARE_PATH>/<urlencode(outer)>`；把 outer 整段做 `urllib.parse.quote(..., safe='')`，因为它含 `+ / =` 会被路径截断。
- **明文路径（两变体，测试确认）**：
  - 变体 A（最常见）：明文 = **v2board 全路径**，如 `/guest/comm/config`、`/passport/auth/login`；网关自动补 `/api/v1` 前缀 → 真路由 `/api/v1/guest/comm/config`。
  - 变体 B：明文 = 前端映射表里的**短码**，如 `/g/conf`。
  - **先用变体 A 打 `/guest/comm/config`**，200 即通；若 404 且报 `The route api/v1/<X> could not be found`，那条报错直接把网关"补的前缀"和你"加密进去的明文"原样透出——据此纠正（报 `api/v1/g/conf` 说明你用了短码，改全路径 `/guest/comm/config`；报 `api/v1/api/v1/...` 说明多带了前缀）。

## 3. Python 复现（沙箱 Crypto 常无，用 `cryptography`）
```python
import base64, os, urllib.parse, json, requests
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
KEY = b'<16位key>'; BASE = 'https://back.<面板域>'; PATH = '/ez/ez'
def _pad(b):
    n = 16 - len(b) % 16
    return b + bytes([n]) * n
def _enc(plain, ivhex):
    c = Cipher(algorithms.AES(KEY), modes.CBC(ivhex.encode())).encryptor()
    ct = base64.b64encode(c.update(_pad(plain.encode())) + c.finalize()).decode()   # inner standard b64
    return base64.b64encode(ct.encode()).decode()                                    # outer = btoa(inner)
def call(path, method='GET', body=None, auth=None, ua='Mozilla/5.0'):
    iv = os.urandom(8).hex()
    payload = urllib.parse.quote(_enc(path, iv), safe='')
    h = {'User-Agent': ua, 'Content-Type': 'application/json', 'X-IV': iv, 'Accept': 'application/json'}
    if auth: h['Authorization'] = auth
    return requests.request(method, f'{BASE}{PATH}/{payload}', headers=h,
                            data=(json.dumps(body) if body is not None else None), timeout=20, verify=False)
```
- **必须经网关**：直接请求 `API_MIDDLEWARE_URL` 的裸路径（不经 `/ez/ez/<payload>`）常返 404 `{"error":"路径未找到"}` 或 catch-all——那是没进网关，不是路由不存在。

## 4. 判读响应（定位错在哪一层）
- `200` + JSON/`success` → 通了，明文/编码/前缀都对。
- `400 {error: 无效的Base64编码路径}` → 到网关但密文段解不出（外层 base64 变体/被路径吃字符 → 确认外层是标准 base64 且整段 urlencode）。
- `404` + Laravel `The route ... could not be found`（明文 JSON）→ 网关解出了路径但后端没这路由：按报错里的 `api/v1/<...>` 纠正明文变体或前缀。
- `404` + 大段 Laravel HTML → 没进网关（挂载点/主机不对）。
- **网关前缀拼接不做 `..` 归一化**：加密 `../v2/...` 会成 `api/v1../v2/...` 字面路由(404)。经此网关只能打 `/api/v1/*`，**打不到 `/api/v2/admin/*`**——管理端需另找入口。

## 5. 打通后怎么用
- 登录：`POST /passport/auth/login {email,password}` → `data.auth_data`（`Bearer ...`），后续带 `Authorization`。
- **拿"该号"订阅链接**：`GET /user/getSubscribe`(带 auth) 的 `data.subscribe_url` 就是完整订阅链（常是独立 `user-<hash>.<域>/fluxs/<token>` 主机）。
- **订阅 host 403 空 body 有三种因，别一上来判"地区墙"**：① token 过期/不可用(`isAvailable()` 判定，最常见——**用一个已知有效 token 对照**：本 IP 能 `200` 就说明不是地区墙，过期 token 403 属正常)；② 地区/机房 IP 白名单(有效 token 在多个出口都 403 才算)；③ 挂载点/路径错。定性前先拿有效 token 自测。
- 该号 token/uuid 不是 `md5(email/id/uuid)`（随机 32hex），别指望由整数/邮箱推 token。

## 6. 坑
- 手抄 key 必错 → 正则提取。固定 IV 或把 X-IV 当二进制都会解不出 → 用"8 随机字节 16 hex、加密与 X-IV 同一个 hex 串"。
- 单层 base64（只 urlsafe 一次）不是本变体 → 本类常是 `base64(base64(AES))` 双层。
- 明文变体、前缀、编码三件事都靠第 4 节响应逐轮纠正，未 200 前不要说"已打通"。
