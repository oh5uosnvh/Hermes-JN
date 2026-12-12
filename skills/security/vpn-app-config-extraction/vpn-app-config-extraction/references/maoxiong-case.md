# 案例：猫熊网络（com.mxwljsq.quotahub / mxwljsq.com）

## 结论摘要

| 对象 | 结果 |
|---|---|
| 登录链（PoW + JWT） | ✅ 纯 Python 打通 |
| 公开订阅 `sub_link` | ✅ 明文，99 条 hysteria2 |
| App 自身配置 `clash_link?encryption=v1` | ❌ 按账号加密，密钥不可推导 |
| App 本地缓存 `config.enc` | ✅ 设备密钥可解，117 条 anytls |

## 1. 登录链（纯 Python）

```
POST /api/v2/captcha-key-v2   {"request_id": <UUIDv7>}
  → {id, cap_challenge_count:50, cap_difficulty:4}
PoW: challenge_i = f"{i}{cap_id}", 找 nonce 使 sha256(challenge+str(nonce)) 前 4 位为 "0"
POST /api/v2/captcha-key-v2-verify  {"cap_id":..., "solutions":[int×50]}
  → result.verify_token（5 分钟有效）
POST /api/v2/auth/account_login/login
  {"email","password","verify_token"}      ← 字段是 password，不是 passwd
  → result.access_token
```

坑：
- `request_id` 必须 **UUIDv7**，uuid4 报 `UUID version 7 expected`
- 网页版 `/auth/login` 也要 **JSON**（表单直接 422），字段同样是 `password`
- 登录有 IP 频率限制（`请求过于频繁`），换出口

## 2. 两份配置必须分开

```
GET /api/v2/user/dashboard/          → result.old_service_info.sub_link[0]
     ↑ 99 条 hysteria2，明文，201064B

GET /api/v2/user/clash_link?encryption=v1
     ↑ 117 条 anytls（App 真正用的），50400B 加密
       x-sub-fingerprint: 781dec10... / fe6981c0...（按账号不同）
```

`encryption=not_enc` 返回 0 字节（面板强制加密）。
`/api/v2/user/services/nodes/` 的 `anytls_link` 字段全是 `null`（故意不暴露）。

## 3. 为什么 `.bin` 解不开

已穷举（全部失败）：
- 40k 个 APK 字符串 × md5/sha256/sha1/raw16/raw32/sha256_16
- 账号标识（uuid / token / password_hash / email / device_id）× 各种 hash
- HKDF-SHA256（336 组合）、PBKDF2（450 组合）
- 包名 / 版本 / 签名派生
- 布局：CBC(iv 在头)、CBC(固定 iv)、CTR、GCM(12/16B nonce)、ChaCha20-Poly1305
- 判定用 **PKCS7 填充 oracle**（与明文内容无关，正确率 1/256 假阳性）

结论：密钥由**面板侧插件**持有，`x-sub-fingerprint` 是它的指纹。

## 4. App 本地缓存可解

```
/data/user/0/com.mxwljsq.quotahub/files/mihomo/config.enc
  {"version":1,"iv":"<b64 16B>","data":"<b64 50384B>","key_fp":"668e8cd34bacd974"}

plaintext = AES-256-CBC(key, iv) 去 PKCS7
key(b64)  = vXN77aKwZwnlz/nGOlARFWUKpcoGPv1+RheF1seYEi8=
sha256(key)[:8].hex() = 668e8cd34bacd974  ✅ 与 key_fp 一致
```

密钥来自 `flutter_secure_storage` 条目 `_mihomo_config_encryption_key_v1`，
**per-install 固定、与账号无关** → 任意账号登录一次后都能用同一把钥匙解。

取密钥方式：Frida hook `javax.crypto.Cipher.doFinal`，
点 Connect 时截获 `AES/GCM/NoPadding in=60 out=44`，`out` 的 base64 就是 32 字节密钥。

## 5. 环境侧（arm64 APK）

- APK 只有 `arm64-v8a`，x86_64 容器必须装 **libndk**（`casualsnek/waydroid_script`）
- App 的 mihomo 核心（arm64 Go）在 `ndk_translation` 下**必 SIGSEGV**，与配置解密无关
- Flutter + 纯 Dart 解密 → Java hook 不到，只能靠 `config.enc` 这条侧路

## 6. 产物

- `mxwl_full.py` —— 登录（纯 HTTP，已验证两账号）+ 配置提取（adb 驱动，含防呆：mtime 未变则拒绝输出）
- `maoxiong_config_standalone.py` —— 单文件自包含（内置密文+密钥，离线可跑）
- `mx_config.yaml` / `mx_nodes.txt` —— 117 条 anytls
- 实测：`mihomo -t` 通过，5/5 204，出口 `115.42.62.13`
