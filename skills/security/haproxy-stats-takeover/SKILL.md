---
name: haproxy-stats-takeover
version: 1.0.0
description: "Use when 发现 HAProxy 统计面 401。弱口令→后端拓扑→出口 IP 池。"
author: 御风
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [haproxy, weak-password, infra, recon]
    related_skills: [origin-ip-discovery, port-service-discovery, hunt-brute-force]
---

# HAProxy 统计面打穿（弱口令 → 基础设施全图）

## When to Use

- 全端口扫描发现 HTTP 401 + `WWW-Authenticate: Basic realm="haproxy"`
- 目标是机场/代理/CDN 类业务（HAProxy 是它们的标配）

## 识别

```bash
curl -i http://TARGET:PORT/
# HTTP/1.1 401 Unauthorized
# Www-Authenticate: Basic realm="haproxy"   ← 铁证
```

## 弱口令字典（实测 103 组内命中）

**用户名**: admin, haproxy, efan/公司名, ops, root, monitor, stats, operator, yun
**密码**: 公司名=用户名（实测命中 `efanccyun:efanccyun`）、admin/123456/haproxy/password/公司名+年份/888888/Aa123456

关键规律：**小公司爱用「公司名:公司名」**，命中率比通用弱口令高。字典里必须有「公司名:公司名」这一组——先拿域名主标 / 品牌名当用户名和密码各试一次，再进通用字典。

## 打穿后的收获面

```bash
curl -u user:pass "http://TARGET:PORT/;csv" > stats.csv   # 399KB 全量拓扑
```

| 数据 | 用途 |
|---|---|
| frontend 列表 | 业务分区（地区/产品线）|
| backend server 域名 | **真实出口 IP 池**（dig 逐个解析）|
| req/s + 流量计数 | 业务规模、活跃用户量 |
| 端口全图 | anytls/其他协议端口段分布 |

拿到后端域名后立刻扩两类资产：
1. **dig 全部 backend 域名** → 真实出口 IP 池（frontend 永远只给中转 IP）
2. **DNS 变体枚举 relay/管理层**：backend 里出现 `relay141` 这类 server 名时，它通常不是公网域名，但 `relay141.<上游域>` / `relay141.efan.efan.men` 这类双段子域常常能解析——DNS 解析成功的 relay 主机 = 中继层真实 IP，比出口池价值更高。

## 边界确认

- 无 `stats admin` 时只能读不能写（enable/disable server 无效）
- HTML 页 form 只有 GET 搜索框 = 只读版
- `;csv` 后缀拿机器可读格式
- CSV 不含后端 server 的 address 列——真实 IP 必须靠 DNS 解析域名拿，HTML 版也一样隐藏

## 实测案例

efanccyun（2026-11-15）：64.178.123.130:1025，`efanccyun:efanccyun` 命中；
8 frontend（香港/台湾/新加坡/日本/美国/东泰台湾 VM 池）+ 61 个上游出口域名
（tt01-30.efan.men 等）→ dig 出 188.253.x / 185.220.239.x 真实出口池。
同机还暴露 105 个 anytls 端口（5601-5800）+ 4 个地区 frontend（7721/7741/7751/7761）。
后续从 backend server 名 `relay141` 出发，`relay141.efan.efan.men` 解析成功 → tt01.efan.men，
打通了 relay 层（203.175.13.x MikroTik 群）与出口层的对应关系。

## 相关技能

- `origin-ip-discovery` — 拿到域名后挖源站
- `port-service-discovery` — 前置全端口扫描
- `network-service-scan` — 拓扑拿到后对 relay/出口段做 masscan

## 支持文件

- `references/relay-exposure-playbook.md` — 拿到拓扑后逐层测绘 relay/出口层的完整 playbook：MikroTik Winbox 暴露面、anytls 密码不绑端口特性与记账陷阱、出口机防火墙判定方法、自研中继面板（/health 无认证泄露）的打法