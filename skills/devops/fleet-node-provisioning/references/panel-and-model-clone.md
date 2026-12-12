# 同款化：Panel 安装、模型克隆、Telegram 接入

目标：把一台刚跑完 `deploy.sh` 的节点，变成「和指挥机一模一样的副手」——能登录、能推理、能被 bot 派单、能在网页面板里改模型。

## 一、Hermes Panel v3（AI 接入管理，端口 8787）

它是个单文件 stdlib HTTP 面板，作用只有一件：编辑 `~/.hermes/config.yaml` 的 provider / model，测活，然后重启网关生效。

文件清单（从已装节点整份取，不要重写）：

| 路径 | 说明 |
|---|---|
| `/opt/hermes-panel/panel.py` | 主程序（读 `HERMES_CONFIG`，默认 `~/.hermes/config.yaml`） |
| `/opt/hermes-panel/token` | 登录口令（20 字节） |
| `/opt/hermes-panel/venv` | 依赖只有 `ruamel.yaml`（保留注释的 YAML 写回） |

```bash
ssh root@<ip> 'mkdir -p /opt/hermes-panel'
scp -q /opt/hermes-panel/panel.py /opt/hermes-panel/token root@<ip>:/opt/hermes-panel/
```

节点上装依赖 + 单元（写本地脚本再 `scp` 执行，见 SKILL.md Pitfall 6）。**venv 必须在本机重建，不能整份 tar 拷贝**：venv 的 site-packages 落在 `lib/python3.13/site-packages`，拷到 python3.12 的机器上 `venv/bin/python --version` 照样打印 3.12（那是符号链接，指向系统解释器），但 `import ruamel` 直接 `ModuleNotFoundError`，表现为服务 `activating` 几秒后退出、`curl 8787` 返 000。只拷 `panel.py` + `token`，venv 用目标机 `python3 -m venv` 重建（缺 `python3-venv` / `python3-pip` 先 apt 装，Ubuntu 24.04 默认没有）。装完 `sha256sum panel.py` 与已装节点比对，确认各机跑的是同一个面板版本与同一个 `token`（同一个 token 是设计如此，不用各机重发）。

```bash
python3 -m venv /opt/hermes-panel/venv
/opt/hermes-panel/venv/bin/pip install -q ruamel.yaml
chmod 600 /opt/hermes-panel/panel.py /opt/hermes-panel/token
cat > /etc/systemd/system/hermes-panel.service <<'UNIT'
[Unit]
Description=Hermes AI Panel
After=network.target
[Service]
ExecStart=/opt/hermes-panel/venv/bin/python /opt/hermes-panel/panel.py
Restart=on-failure
RestartSec=3
Environment=PANEL_PORT=8787
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload && systemctl enable --now hermes-panel
```

验证必须**从指挥机打公网地址**，不能只 `curl 127.0.0.1`——本机 200 只说明进程活着，不代表云防火墙放行：

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://<pub-ip>:8787/     # 要 200
```

拿到非 200 先分清**两层**，别一律归到云防火墙：

1. **主机防火墙**：`ufw status` 是否 active、`iptables -L INPUT -n` 有没有 DROP。机器内部干净（`ufw inactive` + `INPUT policy ACCEPT`）就说明不是这层，改 iptables 没用。
2. **服务商端口映射 / 安全组**：判据是「`ss -tlnp` 里 sshd 只监听 22，但风哥给的连接端口是 26460」——这台是 NAT 前置，只有被显式映射的端口才通。从指挥机逐端口探一遍画出通路（`for p in 22 80 443 8080 8787; do timeout 6 bash -c "echo > /dev/tcp/<ip>/$p" && echo "$p 通" || echo "$p 不通"; done`），只通那两个映射过的话，结论就确定了。

按层处置：主机防火墙自己开；映射/安全组只能让风哥在服务商控制台加一条**外部 8787 → 内部 8787/TCP**（Lightsail 是 Networking → IPv4 Firewall，NAT 型 VPS 是端口映射表）。报告时把「本机 200、外网 000」和逐端口探测结果一起给，他照着加一条即可；只说「被墙了」他没法动手。

## 二、模型/provider 跨机克隆

`~/.hermes/config.yaml` 里 `model.provider` 引用的是顶层 `providers:` 映射里的键。**只搬 `model:` 段会得到 `Unknown provider`**，而网关仍然 active、Telegram 仍然连上——典型的「在跑但不干活」。

正确做法（密钥不落在命令行里）：

```bash
# 指挥机：导出 model + providers 到临时文件（600），scp 过去
python3 - <<'PY'
import json, yaml
c = yaml.safe_load(open('/root/.hermes/config.yaml'))
json.dump({'model': c.get('model'), 'providers': c.get('providers')}, open('/tmp/prov_conf.json','w'))
PY
chmod 600 /tmp/prov_conf.json
scp -q /tmp/prov_conf.json root@<ip>:/tmp/

# 节点：合并进自己的 config.yaml 后立刻删临时文件
ssh root@<ip> "python3 - <<'PY'
import json, os, yaml
d = json.load(open('/tmp/prov_conf.json'))
p = '/root/.hermes/config.yaml'
cfg = yaml.safe_load(open(p)) or {}
if d.get('providers'): cfg['providers'] = d['providers']
if d.get('model'): cfg['model'] = d['model']
yaml.safe_dump(cfg, open(p,'w'), allow_unicode=True, sort_keys=False, width=10**6)
os.remove('/tmp/prov_conf.json')
PY"
```

三层验证，缺一层都不算通：

```bash
# 1) 网络层：节点到上游
curl -s -o /dev/null -w '%{http_code} %{time_total}s\n' -H "Authorization: Bearer <key>" <base>/v1/models
# 2) 推理层：/v1/chat/completions 返回 200
# 3) 运行时层：hermes 自己能不能跑（provider 解析 + 工具链）
hermes -z "只回两个字：在线"          # 输出「在线」才算完
```

改完 config 后**必须重启网关**（网关只在启动时读配置），重启走「写脚本 → scp → `bash /root/x.sh`」。

## 三、Telegram 接入

```bash
# 接手前先确认归属（只读接口，别用 getUpdates 探测，会把别人的更新吃掉）
curl -s "https://api.telegram.org/bot<token>/getMe"            # 取 username
curl -s "https://api.telegram.org/bot<token>/getWebhookInfo"   # url 空 + pending 0 = 大概率没人抢

mkdir -p /root/.hermes && cat > /root/.hermes/.env <<'ENV'
TELEGRAM_BOT_TOKEN=<token>
TELEGRAM_ALLOWED_USERS=<owner user id>
ENV
chmod 600 /root/.hermes/.env

export PATH=/root/.local/bin:$PATH
hermes gateway install     # 首次：user service + linger，扛 SSH 登出
systemctl --user enable --now hermes-gateway
journalctl --user -u hermes-gateway -n 40 --no-pager | grep -iE 'connected to telegram|conflict|409'
```

`Connected to Telegram (polling mode)` 且**没有 409** = 接上且没人和它抢 token。有 409 就是另一台机在轮询同一个 bot，必须换 token。

## 四、交付清单（一次说全）

给风哥的验收消息里必须含：

1. 面板地址 `http://<pub-ip>:8787` + 口令（并提示「别和 SSH 密码同串」）
2. bot 用户名（`@xxx_bot`）+ 已放行的 user id
3. 三个服务状态：`hermes-gateway` / `hermes-panel` / `mihomo` 各自 active
4. `deploy_check.sh` 末尾那行 `Deployment readiness passed`
5. `hermes -z` 冒烟输出、上游 `/v1/models` 与 `/v1/chat/completions` 的状态码与耗时
6. 出口验证：直连 IP = 机器公网 IP，`-x 7890` = 节点 IP（两者相同说明 TUN 没关）
7. 待办：还需要他做的（云防火墙开端口、吊销聊天里出现过的 PAT、补另一台的登录方式）
