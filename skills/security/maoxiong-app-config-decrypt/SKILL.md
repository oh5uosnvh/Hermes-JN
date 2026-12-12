---
name: maoxiong-app-config-decrypt
description: Use when 要解猫熊网络 App 自身 VPN 配置（config.enc）。
---

# 猫熊网络 App 配置解密

## 目标
拿到 App 启动 VPN 用的 mihomo 配置（117 条 anytls），**不是**订阅那份 hy2。

## 关键路径
```
/data/user/0/com.mxwljsq.quotahub/files/mihomo/config.enc
/data/user/0/com.mxwljsq.quotahub/files/mihomo/config.yaml   ← 骨架，proxies 空
/data/user/0/com.mxwljsq.quotahub/files/service_core_setting.json
```

## 信封格式
```json
{"version":1,"iv":"<b64 16B>","data":"<b64 16N B>","key_fp":"<8B hex>"}
```

## 算法（已验证）
```
plaintext = AES-256-CBC(key, iv) 去 PKCS7
校验: sha256(key)[:8].hex() == key_fp
```

## 密钥怎么拿
密钥存在 **flutter_secure_storage**，条目名 `_mihomo_config_encryption_key_v1`，
值是 Android Keystore 保护的 AES-GCM 密文（磁盘上 60B = 44 密文 + 16 tag），**无法离线解**。

必须 Frida 在**运行中的 App 进程**里 hook `javax.crypto.Cipher.doFinal`，
点 Connect 时截获 GCM 解密结果（44B base64 字符串 = 32B 裸密钥）。

## 坑
- 设备 frida-server 17.x：`Java` 未定义，需 `frida-compile` + `frida-java-bridge` 打包注入
- `androidx.security.crypto.MasterKey` 被 R8 改名，`Java.use()` 报 ClassNotFoundException → 别重建 EncryptedSharedPreferences，直接 hook `Cipher`
- `frida-ps` 枚举不到 Waydroid 里的 App，但 `dev.attach(pid)` 可以；pid 用 `adb shell pidof` 取
- App 的 mihomo 核心（arm64 Go）在 ndk_translation 下必崩（SEGV_MAPERR），**不要为了解密去修核心或替换二进制**——解密发生在 App 侧，跟核心无关
- 拦截 `Cipher.doFinal` 时会看到一条 `AES/GCM/NoPadding in=60 out=44`，`out` 的 base64 就是 32 字节配置密钥；别因为它短就当作无关小包放过

## 两条订阅线必须分清（踩过）
| 来源 | 内容 | 加密 |
|---|---|---|
| `GET /api/v2/user/dashboard/` → `sub_link` | 99 条 **hysteria2** | 明文 |
| `GET /api/v2/user/clash_link?encryption=v1` | 117 条 **anytls**（App 自身 VPN 用） | 加密 `.bin` |

`.bin` **不是** `config.enc` 的 data 部分：两者明文内容相同（50372B YAML）但密文不同
（`config.enc` = JSON 信封里 16B iv + 50384B ct；`.bin` = 裸二进制 16B iv + 50384B ct），
`.bin` 熵 = 8.0 bit/byte。密钥由面板侧插件生成（`x-sub-fingerprint` 是它的指纹），
**无法从账号信息推导**。

穷举已做到底，别重复：40,264 条 APK 字符串 × 6 种派生（md5 / sha256 / sha1[:16] / raw16 / raw32 / sha256[:16]）
= **241,584 把密钥**，用 **PKCS7 填充 oracle** 判（末块解密后是合法填充即候选，再全量解密确认），零命中。
`x-sub-fingerprint` 也不是任何已知标识的 sha256（内容哈希、uuid、token、password_hash 全试过）。
`/api/v2/user/services/nodes/` 返回 120 个节点但 `anytls_link` / `vmess_link` / `hysteria2_link` **全是 null**，没有 API 捷径。
`encryption=not_enc` 返回 200 + 0 字节，不是可用出口。

> 穷举 `.bin` 时用 PKCS7 oracle 而不是「猜明文前缀」：`.bin` 的明文开头不保证与 `config.enc` 一致，
> 前缀假设会让正确的 key 判负。oracle 只依赖最后一个块的填充，与明文内容无关。

## 登录链（纯 Python）
```
POST /api/v2/captcha-key-v2 {request_id: UUIDv7} → cap_id/50题/难度4
PoW: challenge_i = str(i)+cap_id, sha256 前4位为 0
POST /api/v2/captcha-key-v2-verify → verify_token
POST /api/v2/auth/account_login/login {email,password,verify_token} → access_token
GET  /api/v2/user/dashboard/ → sub_link
```

**网页版 `/auth/login` 是同一个 API，三个坑**（用户给的现成脚本就是死在这）：

| 坑 | 正确做法 |
|---|---|
| 用 `x-www-form-urlencoded` 发 | 必须 **JSON**，表单直接 `422 {"detail":[{"loc":["body"],"msg":"Field required"}]}` |
| 字段名 `passwd` | 实际是 **`password`**（`passwd` 报 missing） |
| 用 `uuid.uuid4()` 当 request_id | 必须 **UUIDv7**，否则 `UUID version 7 expected` |

登录成功后返回 `access_token`（JWT，ES256），可直接用作 `Authorization: Bearer`，不需要 cookie。
同一 IP 连续登录会 `请求过于频繁`，换出口（代理池）即可。

## 产物

### 交付形态：单文件自包含（用户明确要求）
> 「必须纯 py 脚本提取完整配置啊，直接内置之前缓存的密钥行不行呢？」

用户要的是**一个 `.py` 文件丢到任何目录都能跑出配置**，不接受「请把 config.enc 放过来」。
做法：把 `config.enc` 的**原始字节 base64 内嵌**进脚本（897 行、约 90KB），连同密钥常量：

```python
EMBEDDED_KEY_B64 = "vXN77aKwZwnlz/nGOlARFWUKpcoGPv1+RheF1seYEi8="   # sha256[:8] == 668e8cd34bacd974
EMBEDDED_ENC_B64 = ( "..."  # config.enc 原文的 base64 折行 )
```

解密优先级：本地 `config.enc`（可能更新）→ 内置密文（离线快照）。
即使全离线，也仍应跑一次真实登录（PoW）校账号状态、并把 `.bin` 拉下来存档，方便面板钥匙哪天后泄露时直接替换。
`--offline` 开关跳过联网只解内置快照。

### ⚠️ 内置快照必须先验账号，否则输出的是别人的配置

内置快照属于**某一个账号**。换号跑时如果 App 没为新账号重新下载 `config.enc`，
脚本会拿旧快照解出**上一个账号的 117 个节点**并打印「🎉 完成」——看似成功，实际全错。
（这会真实发生：UI 登录显示「已提交密码」但配置 mtime 没变。）

硬规则：**产物身份无法证明 = 非 0 退出，不是 warn 后继续。**

```python
# 三个判据至少过一个
1. config.enc mtime 必须变化（登录前记下，登录后轮询）
2. 响应头 x-sub-fingerprint 必须等于内置快照的指纹（按账号不同）
3. 解密出的节点 server/流量 与 dashboard 的账号信息对得上
```

内置快照脚本必须带 `--allow-snapshot` 这类显式开关才允许跳过校验，默认拒绝。

生成方式：用一个小生成器脚本把 `config.enc` base64 后按 96 字符折行注入模板，
不要手写 897 行（会漏字符且难 review）。

### 文件
`/root/apks/batch/maoxiong_config_standalone.py`（107KB，单文件）
```bash
python3 maoxiong_config_standalone.py -u <email> -p <pass> [--proxy http://127.0.0.1:7999]
python3 maoxiong_config_standalone.py --offline
```
产物写脚本同级目录：`mx_config.yaml` / `mx_nodes.txt` / `mx_sub.bin` / `mx_login.json`

实测：干净目录只有单个 `.py` 时，离线与在线两模式都产出 117 条 anytls，`mihomo -t` 通过，5/5 204，出口 115.42.62.13。

> 交付前先自查 `.bin` 是不是被服务端改回明文了：同一 URL 不同次返回的产物大小会变（50400B 密文 / 201064B 明文 YAML），
> 脚本必须先试纯明文 YAML 再试解密，否则会白白报错。
