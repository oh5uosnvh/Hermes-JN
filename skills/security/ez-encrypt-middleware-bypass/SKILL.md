---
name: ez-encrypt-middleware-bypass
description: Use when API 报缺少X-IV头 / EZ加密网关。
---

# EZ-Encrypt-Middleware / X-IV 加密网关绕过

实战验证：`app.nowhere.best`（Xboard 1.x）。命中 36 号全有效，每号 55 节点。

## 触发信号
- 任意 API 路径返回 `{"error":"缺少X-IV请求头"}` 或 `无效的Base64编码路径`。
- SPA 所有路径都返同一 index.html；`/api/` 前缀无效，真 API 在别的域（如 `frontend-api.<domain>`）。
- 前端 JS 里出现 `X-IV`、`EZ_CONFIG`、`API_MIDDLEWARE_KEY`、`API_MIDDLEWARE_URL`、`PANEL_TYPE`、开源库 `EZ-Encrypt-Middleware`。

## 步骤
### 1. 从前端 JS 扒配置
- 抓 SPA 的 `index.html` 里 `<script src>`，逐个拉 JS；重点找名字带 config 的 chunk（如 `960.*.js`）。
- grep（在**所有** JS 里）：`EZ_CONFIG`、`API_MIDDLEWARE_KEY`、`API_MIDDLEWARE_URL`、`API_MIDDLEWARE_PATH`、`PANEL_TYPE`。
- 得到：`API_MIDDLEWARE_KEY`（如 `f87bf842d12f54b5`，16位=AES-128 key 的 ASCII 字节）、`API_MIDDLEWARE_URL`（真后端域）、`API_MIDDLEWARE_PATH`（前缀如 `/api-mid/v1`）、`PANEL_TYPE`（真身面板，如 Xboard）。

### 2. 协议（读 codeman857/EZ-Encrypt-Middleware 源码得）
中间件 `proxy.go`：`encodedPath=TrimPrefix(path)`；`encryptedPath=base64.URLEncoding.DecodeString(encodedPath)`；`decryptedPath=utils.Decryption(string(encryptedPath), X-IV)`；转发到 `BackendAPIURL + ApiPrefix + decryptedPath`。

**只加密请求路径，响应明文。** `utils.Decryption` 内部又 `FromBase64String` 解一次 → **双重 base64**：
```
URL段 = base64url( base64std( AES-128-CBC-PKCS7(明文路径, key=API_MIDDLEWARE_KEY.encode(), iv=X-IV.encode()) ) )
```
- `iv` = 16 个字符（前端 `b()`: 8 随机字节 hex）。放 `X-IV` 头，且同值用于 AES 的 IV（都取字符串 ASCII 字节）。
- 明文路径 = `/user/getSubscribe?auth_data[id]=1`（**带前导斜杠、不带 /api/v1**，中间件会拼 ApiPrefix；query 一起加密进去）。
- 请求体（POST body）不加密，明文 JSON。

### 3. Python 实现（cryptography 库）
```python
import os, base64, requests
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
def pkcs7(b): p=16-len(b)%16; return b+bytes([p])*p
def seg(plain, KEY):
    iv=os.urandom(8).hex()
    c=Cipher(algorithms.AES(KEY.encode()),modes.CBC(iv.encode())).encryptor()
    ct=c.update(pkcs7(plain.encode()))+c.finalize()
    return base64.urlsafe_b64encode(base64.b64encode(ct)).decode(), iv
def call(MID, KEY, path, method='GET', body=None, ua='Mozilla/5.0'):
    s,iv=seg(path,KEY)
    H={'X-IV':iv,'User-Agent':ua}
    if body is not None: H['Content-Type']='application/json'
    r = requests.get(MID+'/'+s,headers=H,timeout=12,verify=False) if method=='GET' else requests.post(MID+'/'+s,headers=H,data=body,timeout=12,verify=False)
    return r
```
先测 `/guest/comm/config`（无 query）→ 200 JSON 即成功。**若单 base64 得 Laravel 404(6659B)，就是没做双重 base64**——最常见坑。`single_std` 会报 `无效的Base64编码路径`。

### 4. 打通后照常打面板
- Xboard 1.x Sanctum：`auth_data` 注入死（`403/109B 未登录`），staff 路由 404。
- 整数 token：`POST /client/subscribe` body `{"token":N,"_method":"GET"}`（UA `Surfboard/2.2.0`）→ 200 回 `#!MANAGED-CONFIG <订阅URL>`（含 `<token>`）。N 从 1 递增，命中即有效号；无用户返 403。**此招仅旧版 V2board 有效；Xboard Sanctum 硬化版不接受整数——`?token=<int>` / JSON 整数 body 常返 `token is error` 或空壳，只有真 32 位 md5 token 能拉订阅（`?token=<md5>` → 200 + `Subscription-Userinfo`）。整数不通就转 `airport-panel-attack-playbook` 的类型混淆（`/client/app/getConfig` GET+JSON 整数 body）或放弃，别死磕。**
- **订阅网关常直连 502（封 IP）**：走 mihomo 代理 + UA `clash.meta`（不是 Surfboard，Surfboard 只给规则无节点）→ 200 真 YAML 节点 + `Subscription-Userinfo` 头（upload/download/total/expire）。
- 节点数=YAML 里 `type:` 计数；uuid 正则 `[0-9a-f]{8}-...`；配额/到期从 `Subscription-Userinfo`。

## 坑
- 少做一层 base64 → 404/无效路径。必须**双重**。
- **不要手抄 key**：从 config JS 里 `re.search(r"API_MIDDLEWARE_KEY:\s*'([^']+)'", js).group(1)` 直接取字节。手抄 16 位 hex 极易错一位，打数轮全是 400/404 还在怀疑密钥/明文。
- **失败签名速判（先补内层 base64，再谈别的）**：
  - 单层 std base64（含 `/`）拼路径 → `400 {"error":"无效的Base64编码路径"}`。
  - 单层 urlsafe（`-_`）拼路径 → Laravel `404`（6659B 错误页）。
  - 这两种都说明**缺内层 base64**，不是 key/iv/明文错——先做成双重 base64。
- **短码变体（新）**：新版前端会把真路径映射成短码再加密，JS 里能看到 `{"/guest/comm/config":"/g/conf", ...}` 这类表（`Ra`）。若存在，明文很可能是**短码**而非 `/…/api/v1/…` 全路径；但仍要以双重 base64 实测为准，不可只凭表断言。
- iv 与 key 都取**字符串的 ASCII 字节**（不是 hex 解码）。key 16 字符=128 位。
- 明文路径要带前导 `/`，不要带 `/api/v1`（中间件拼）。
- 网关必须走代理 + clash.meta UA 才出节点和 SU 头。
- 快速连发会偶发 405/403 假阴性，加 0.1~0.5s 间隔重试。
- **配置里的 `staticBaseUrl` 可能是死域名**（如 `frontend-api.<x>.lat` 本地/公网都不解析）：别去追直连，只走 `API_MIDDLEWARE_URL` 的中间件；直连该域常 nginx 404/502。
- **空壳 config 判据**：`/client/app/getConfig` 返 200 但 `proxies: {}` 为空且全文无 `uuid`（只有 mixed-port/proxy-groups 外壳）→ 是默认模板，不是真用户，勿计入增速。
