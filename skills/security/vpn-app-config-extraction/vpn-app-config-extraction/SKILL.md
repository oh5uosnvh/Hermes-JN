---
name: vpn-app-config-extraction
version: 1.0.0
author: 御风
license: MIT
description: Use when 要提取 VPN/代理 App 的真实节点配置（非公开订阅）。
metadata:
  hermes:
    tags: [vpn, frida, reverse, apk, decrypt, config]
    related_skills: [maoxiong-app-config-decrypt, apk-protocol-reverse]
---

# VPN App 真实配置提取（通用方法论）

适用：手里有一个代理/VPN 客户端 App，要拿到它**启动 VPN 时真正使用的**节点配置，
而不是官网那份公开订阅。通用流程，不绑定任何具体 App。

> 首先接受一个前提：**App 的订阅链接和 App 的实际配置往往不是同一份东西。**
> 公开订阅可能是 `hysteria2` 直连，而 App 内部走的是另一套协议（如 `anytls` + 每节点独立 SNI 伪装）。
> 用户说「不是 hy2 那个」时，指的是 App 内部那份。

## When to Use

- 要复现 App 的完整配置（节点 + 分流规则 + 内核参数）
- 公开订阅拿到的节点和 App 里看到的不一致
- 需要过 PoW / 验证码 / 设备绑定才能拿配置

## 第 0 步：先把「两份配置」分开

```bash
# 账号级普通订阅（多半是明文，直接能读）
GET <panel>/api/v2/user/dashboard/            → result.old_service_info.sub_link[0]

# App 自身配置（多半加密，客户端专用接口）
GET <panel>/api/v2/user/clash_link?encryption=v1
```

判据：两次响应的**字节数不一样**、**协议类型不一样**，就是两份东西。
不要拿 A 冒充 B——用户一眼能看出来。

## 第 1 步：定位配置落点

```bash
PKG=com.example.vpn
waydroid shell -- sh -c "find /data/data/$PKG /sdcard/Android/data/$PKG -maxdepth 3 -type f -printf '%s %p\n' 2>/dev/null | sort -rn | head -20"
```

高频位置：

| 路径 | 含义 |
|---|---|
| `files/mihomo/` 或 `files/<core>/` | 内核工作目录（配置、GeoIP、证书、控制器密钥） |
| `files/*.enc` | 加密后的配置缓存 |
| `files/service_core_setting.json` | 内核参数（端口 / secret / tun / dns） |
| `shared_prefs/FlutterSecureStorage.xml` | Flutter 密钥存储（值是 keystore 密文） |
| `shared_prefs/*.xml` | 普通设置，常含 `proxy-mode` / `auto-connect` |

`waydroid shell` 是 **root**；`adb shell` 是 uid 2000 读不到应用私有目录。先用 `waydroid shell -- id` 确认身份。

## 第 2 步：判加密格式

| 特征 | 格式 | 处理 |
|---|---|---|
| 以 `{` 开头，含 `version/iv/data/key_fp` | 自定义 JSON 信封 | AES-CBC/CTR，key 另找 |
| 以 `age-encryption.org/v1` 开头 | age (X25519) | 需私钥，基本无解 |
| 全 ASCII 且能 base64 解 | base64(IV + 密文) | 解完再判 |
| 以 `mixed-port:` / `port:` 开头 | **明文 YAML** | 直接读，先试这个 |
| 熵 ≈ 8.0 bit/byte | 已加密/压缩 | 计算熵判定，别猜 |

```python
import collections, math
c = collections.Counter(b); n = len(b)
ent = -sum((v/n)*math.log2(v/n) for v in c.values())   # 8.0 = 加密
```

**永远先试明文再试解密**：同一个 URL 不同次可能返回明文（服务端开关），
直接报「解密失败」会白忙。

## 第 3 步：密钥四来源（按命中率排序）

| # | 来源 | 怎么拿 | 可行性 |
|---|---|---|---|
| 1 | **硬编码常量** | `strings libapp.so \| grep -E '^[A-Za-z0-9+/]{43}=$'`，试 base64/hex 原文、`md5`、`sha256` | 高 |
| 2 | **Android Keystore**（flutter_secure_storage） | 磁盘上是 keystore 密文，**只能运行时 hook** `Cipher.doFinal` | 高（需 Frida） |
| 3 | **面板侧插件密码** | 不在 APK、不由账号派生 | **无解，别死磕** |
| 4 | **账号派生** | `md5/sha256/PBKDF2/HKDF` × `uuid/token/password_hash/email/device_id` | 低 |

### 判断「无解」的正确姿势

不要用「猜明文前缀」做校验——明文开头不保证一致，会把正确 key 判负。
用 **PKCS7 填充 oracle**（只依赖末块填充，与内容无关）：

```python
prev, last = ct[-32:-16], ct[-16:]
def pkcs7_ok(p):
    n = p[-1]
    return 1 <= n <= 16 and p[-n:] == bytes([n]) * n
# 对每个候选 key：AES-CBC(prev).decrypt(last) 满足填充 → 再全量解密确认
```

跑完 20 万+ 候选零命中，就可以对用户下「面板侧密钥，不可推导」的结论，
并把**已解出的那份配置**作为交付物。

## 第 4 步：Frida hook 计划（17.x）

```javascript
// 17.x 已删全局 findExportByName
var f = Module.getGlobalExportByName('execve');        // 或
Process.getModuleByName('libc.so').findExportByName('execve');
```

| 目标 | hook 点 | 用途 |
|---|---|---|
| 配置密钥（Java 加密） | `javax.crypto.Cipher.doFinal`、`SecretKeySpec.$init`、`GCMParameterSpec.$init` | keystore 解密后的明文会出现在 `doFinal` 返回值 |
| 子进程 env | `execve` / `posix_spawn` 的 `envp` | 抓 `CLASH_AGE_SECRET_KEY` 一类 |
| 定位解析函数 | `open` / `openat` 打调用栈 | 路径带目标文件名时打栈 |
| 消息明文 | `java.io.OutputStream.write` / `InputStream.read` | 明文协议直接看 |
| 兜底 | 内存轮询扫 `proxies:` / `vless://` / `trojan://` / `hysteria2` | 明文只在内存里短暂出现 |

**必踩的坑**：

- **短输出不等于无关**：`AES/GCM/NoPadding in=60 out=44` 看着像心跳，`out` 的 base64 很可能就是 32 字节配置密钥。看到 `Cipher` 命中就 dump，别筛。
- **`frida-ps` 枚举不到 Waydroid 里的 App**，但 `dev.attach(pid)` 可以；pid 用 `adb shell pidof <pkg>`。
- **残留 frida-server 会 ptrace 住 zygote64**（`t (tracing stop)`），导致 App 进程起不来、`VpnService` 报 `EBADF`。先 `kill -9` 所有 frida-server 再操作。
- **`pkill -f "frida -H ..."` 会杀掉自己的 shell**（命令行里含同样字符串）。用 `systemctl stop <unit>` 或 `ps` 取 pid 再 kill。
- 纯 Dart 加密（`package:cryptography`）Java hook 不到 —— 改用内存轮询或反编译。

## 第 5 步：离线解密模板

```python
from Crypto.Cipher import AES, ChaCha20_Poly1305
from Crypto.Util.Padding import unpad

layouts = [
    ('cbc16',  lambda k,b: unpad(AES.new(k, AES.MODE_CBC, b[:16]).decrypt(b[16:]), 16)),
    ('ctr16',  lambda k,b: AES.new(k, AES.MODE_CTR, nonce=b'', initial_value=b[:16]).decrypt(b[16:])),
    ('gcm12',  lambda k,b: AES.new(k, AES.MODE_GCM, nonce=b[:12]).decrypt_and_verify(b[12:-16], b[-16:])),
    ('chacha12', lambda k,b: ChaCha20_Poly1305.new(key=k, nonce=b[:12]).decrypt_and_verify(b[12:-16], b[-16:])),
]
```

长度关系能直接排除布局：`len % 16 != 0` 的排除 CBC；`len = 12 + N + 16` 且 N 与已知明文等长 → 优先 GCM/ChaCha。

## 第 6 步：验证（不验不算完）

```bash
python3 -c "import yaml;d=yaml.safe_load(open('cfg.yaml'));print(len(d['proxies']))"
mihomo -t -f cfg.yaml                    # 必须 successful
mihomo -f cfg.yaml &                     # 起一个实例
curl -x http://127.0.0.1:7890 -o /dev/null -w '%{http_code}\n' https://www.gstatic.com/generate_204   # 要 204
curl -x http://127.0.0.1:7890 https://api.ipify.org    # 出口 IP ≠ 宿主
```

## 交付形态（用户偏好，硬性）

**一个 `.py` 文件，丢到任何目录都能跑出配置。** 不接受「请把某文件放过来」。

- 密钥可推导 → 现场算
- 密钥不可推导但有缓存密文 → **把密文 base64 内嵌进脚本**（配密钥常量），单文件自包含
- 仍要跑一次真实登录（PoW）校账号状态，并把原始密文拉下来存档，方便哪天钥匙泄露时替换
- 产物写**脚本同级目录**（用户明确要求），命名 `mx_config.yaml` / `mx_nodes.txt`

## 相关

- 具体案例（猫熊网络 / anytls / PoW 细节）：`maoxiong-app-config-decrypt`
- 环境准备（x86_64 跑 arm64 APK、起 tun0）：先看 `apk-protocol-reverse`；
  需要从零搭环境（binder 自编 / libndk 转译 / headless Waydroid）时按需现搭
