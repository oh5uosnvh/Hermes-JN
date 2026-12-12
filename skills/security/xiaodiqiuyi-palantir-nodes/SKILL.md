---
name: xiaodiqiuyi-palantir-nodes
description: Use when 提取小地球仪/Palantir 机场节点。
version: 1.0.0
author: 御风
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [palantir, tivrook, xiaodiqiuyi, airport, vless, reality, conf3]
---

# 小地球仪 / Palantir (Tivrook) 节点提取

## 基本信息

| 项 | 值 |
|---|---|
| Android 包名 | 旧版 `com.gwaihir.palantir` (1.3.7, clash 内核) / 新版 `com.security.palantir` (sing-box) |
| API | `https://api.ahxwwl.com`，备份 `swift.knhqf.com` |
| 官网 | `www.xiaodiqiuyi.com.cn` / `.net`，登录页 `/login` (SPA, title=TivrookVPN) |
| 下载 | `https://api.ahxwwl.com/latest-apk` / `latest-dmg`（需带 UA+Referer，否则 403） |
| 配置发现 | `https://func-h-zjzprjsjzf.cn-hangzhou.fcapp.run/get_url` 明文返回 api/storage/website 域名 |

## 加密参数（从 mac 二进制 Tivrook.app 提取）

```
AES_KEY  = b"SWIFTFALCONSWIFTFALCONSWIFTFALCO"   # 原始常量是 44 字节 SWIFTFALCON×4，AES 取前 32
IV_SEED  = "registerswiftfalcon"                   # md5 迭代 1000 次取 hex 前 16 字符
IV       = b"ed9caead92d9086e"
```

mac 二进制定位：`Tivrook.app/Contents/MacOS/Tivrook` 文件偏移 0x3cd570 处两个 cstring 相邻（key 在前、seed 在后）。

## 登录（无需 token，直接返回 user 对象）

```
POST https://api.ahxwwl.com/user/login_v4
Content-Type: application/x-www-form-urlencoded
User-Agent: okhttp/5.0.0-alpha.7

body = "data=" + quote(AES_CBC_b64(json))
json = {"device_id","device_name","device_spec","device_os","lang","email","password"}
```

b64 每 76 字符插入 `\n`（服务端能容忍）。

响应直接含 `user.traffic.conf3` 和 `user.traffic.uuid`。也支持 `POST /auth` 拿 JWT（`Authorization: JWT <token>`）。

## conf3 结构

`traffic.conf3 = {region: [b64, ...]}`，共 8 地区 15 条。每条 b64 解出 AES-CBC 密文，解密后是节点 JSON：

- **Reality 型**：`{"add":"", "region":"de", "type":"vless", "host":"<真实服务器域名>", "port":N, "uuid":..., "servername":"www.swift.com", "publicKey":..., "shortId":..., "state":1}`
- **TLS 型**：`{"add":"<服务器地址>", "id":N, "port":N, "region":"xx", "servername":"<SNI 伪装域名>", "state":1, "type":"vless", "uuid":...}`

## ★ IV 有 bug：第一块 16 字节必然损坏

用上面的 IV 解密，**只有第一块 16 字节错，后面全对**（CBC 性质）。

- Reality 型明文第二块以 `ion"` 开头 → 补 `{"add": "", "reg` 即合法 JSON。**host/port/publicKey/shortId/servername 都完整，节点直接可用**（实测 5 个全部出网）。
- TLS 型明文第二块以域名开头 → add 的前 7 字符永久丢失，**该类型节点无法构造**（add 域名 NXDOMAIN，用 servername 顶替也不通）。

试过的无效路径：seed 枚举（1..5000 × 数十个候选词）、key 窗口/iv 窗口组合、IV=密文首块、uuid/md5 派生、crt.sh 子域查询 —— 全部无果。要拿全 15 个节点必须从 App 运行时 dump 配置。

时间段注意：`user/login_v4` 每次调用都算一次登录，脚本可反复跑。设备信息（device_id/name/spec/os）硬编码成别人脚本里的那组（bf038f788e4d61ec / star2gltechn / SM-S9210 / Android12）能过，不必用账号已绑设备。

## ★ conf3 里只有 5 个地区是真的

机场实际只卖 hk/sg/jp/us/de。conf3 里其余地区（uk/ru/tr 等）是残留脏数据，按地区白名单过滤掉，别往报告里列（风哥明确纠正过）。白名单外静默跳过；白名单内 `state=0` 的标记为已停用（de 经常有一条 state=0、servername=app.swiftfalcon.app 的 443 备用）。

## ★ 第一块为什么救不回来（试过，别再试）

想把 Reality 节点的“已知明文”拿来做 mask，去修 TLS 型节点的首块 —— **不成立**：同一地区内相同明文的两条密文首块完全相同（说明 IV 是按组固定的），但 Reality 型与 TLS 型的首块并不共享同一 mask。说明两者明文前 9 字节并非都是 `{"add": "`，或网关按模板用了不同 IV。DNS 也不行：`n2nx.vnawl2nzma.com` 无泛解析，7 字符随机子域无法暴力。

结论：TLS 型节点（明文第一块里放 add 域名）**永久只能拿到后半截域名**，要完整地址只有真机 dump。

## 策略组必须能看到节点

客户模板里除 `🚀 节点选择` 外，其他服务组都只写 `proxies: [🚀 节点选择]`，风哥认为“策略组没节点，不合理”。生成时把所有引用 `🚀 节点选择` 的组都追加全部节点名（变成 `[🚀 节点选择, 香港01, …]`），`🛑 广告拦截`/`🎯 全球直连` 保持不动。

## 实测连通结果（2026-12-01 复测，修脏域名后 5/5 全通）

| 节点 | 结果 |
|---|---|
| 香港01 | OK ip=156.224.77.48 HK |
| 新加坡01 | OK ip=188.253.120.50 SG |
| 日本01 | OK ip=185.220.238.4 JP |
| 美国01 | OK ip=23.185.208.12 US |
| 德国01 | OK ip=156.226.175.103 DE |

## ★ 服务端脏数据：reality 节点 host 域名重复拼接

sg[1] 的明文里 `"host"` 直接就是 `gqm1hikvf.vnawl2nzma.comvnawl2nzma.com`（服务端自己拼错），用它连接会 SSL 握手失败，看上去像节点坏了。修法是取第一次出现的完整域名：

```python
def fix_host(h):
    for start in range(1, len(h) - 6):
        seg = h[start:]
        if len(seg) < 8: break
        if h.count(seg) >= 2:
            return h[:h.find(seg) + len(seg)]
    return h
```

修之前新加坡节点 3 次全失败，修之后一次通。**看到某个节点死活连不上先检查 host 是否有重复后缀。**

## 产物排版约定（风哥要求）

节点名不要加机场前缀，直接 `国家名+两位序号`（香港01/新加坡01/...）。排序按「综合解析」的 REGION_ORDER_CONFIG（香港、新加坡、日本、台湾、韩国、美国、英国、法国、德国…其余靠后）。yaml 用客户自己给的模板（内置 rule-providers 那一套），只注入 `proxies` 和 `🚀 节点选择` 组的成员。

## 节点可用性验证

Reality 节点必须带 `flow: xtls-rprx-vision`，缺了连不上（踩过）。mihomo 配置：

```yaml
- name: X, type: vless, server: <host>, port: N, uuid: <uuid>
  network: tcp, tls: true, udp: true, flow: xtls-rprx-vision
  servername: <sni>, client-fingerprint: chrome
  reality-opts: {public-key: <pbk>, short-id: <sid>}
```

判活用 `https://www.cloudflare.com/cdn-cgi/trace`（`api.ip.sb` 会 429）。

## APK 跑不起来（别重复踩）

新版/旧版都是 ARM-only + 壳，x86 容器全部失败：

| 环境 | 结果 |
|---|---|
| redroid 12 + libndk | `SIGSEGV in ndk_translation_HandleNoExec` |
| redroid 14 + libndk | 同上 |
| erstt 13.0.0_houdini_ChromeOS | `SIGSEGV` in arm64 libc 翻译区 |
| erstt 12.0.0_houdini_WSA | `native_bridge_initialize: couldn't find __native_bridge_config_static_tls` |
| 原始 APK | `libjiagu_64.so is for EM_X86_64 instead of EM_AARCH64`（需把 assets/libjiagu_x64.so 换成 a64 版重签才能过 ABI 检查） |

旧版加固：360 jiagu（assets/libjiagu_a64.so + libjiagu_x64.so + .jgapp + lib/arm64/libantitrace.so）。
新版加固：自研 `PALDPT3` 载荷（`assets/deae56ba...` 5.9MB 熵 8.0，mbedtls 解密，壳在 `libfa889cfcb3d8d863fab4a9ddee1c441a.so`）。

结论：想拿完整配置必须真 arm64 设备（安卓手机 adb / 云手机）。

## 产物

- 脚本：`/root/apks/xiaodiqiuoyi/小地球仪_节点提取.py`（单文件，input 邮箱密码，输出 vless_links.txt + clash.yaml）
- 样张：同目录 `xdy_vless_links.txt` / `xdy_clash.yaml`
