#!/usr/bin/env python3
"""Clash YAML -> 纯节点分享链接（vmess/vless/ss/trojan/hysteria2/tuic）

用法:
    python3 clash_to_links.py *.yaml [-o out.txt] [--no-filter]

输出: 一行一条链接，直接丢给 v2rayN / 小火箭「从剪贴板导入」。
去重 + 剔掉策略组占位和引流节点名。
"""
import sys, os, re, json, glob, base64, argparse, urllib.parse

BAD_NAME = ["telegram", "t.me", "youtube", "youtu.be", "网速", "广告", "公益", "引流",
            "官网", "地址发布", "剩余流量", "过期时间", "套餐", "节点选择", "自动选择",
            "漏网之鱼", "proxy", "direct", "reject", "全球直连", "国内",
            "🚀", "♻️", "🔯", "🇨🇳"]


def bad(name):
    n = (name or "").strip()
    if not n or len(n) > 80:
        return True
    low = n.lower()
    return any(b.lower() in low for b in BAD_NAME)


def qs(params):
    return "&".join(
        f"{k}={urllib.parse.quote(str(v), safe='')}"
        for k, v in params if v not in (None, "", False)
    )


def build_link(p):
    """单个 Clash proxy dict -> 分享链接"""
    t = (p.get("type") or "").lower()
    name = p.get("name", "")
    srv, port = p.get("server", ""), p.get("port", "")
    net = p.get("network", "tcp")
    tls = p.get("tls", False)
    sni = p.get("servername") or p.get("sni") or ""
    ws = p.get("ws-opts") or {}
    grpc = p.get("grpc-opts") or {}
    ropt = p.get("reality-opts") or {}
    host = p.get("host") or (ws.get("headers") or {}).get("Host", "")
    path = ws.get("path", "") or grpc.get("grpc-service-name", "")
    fp = p.get("client-fingerprint", "")

    if t == "vmess":
        obj = {"v": "2", "ps": name, "add": srv, "port": str(port), "id": p.get("uuid", ""),
               "aid": str(p.get("alterId", 0)), "scy": p.get("cipher", "auto"),
               "net": net, "type": "none", "host": host, "path": path,
               "tls": "tls" if tls else ""}
        if sni:
            obj["sni"] = sni
        return "vmess://" + base64.b64encode(
            json.dumps(obj, ensure_ascii=False).encode()).decode()

    if t == "vless":
        params = [("encryption", p.get("encryption", "none")),
                  ("security", "reality" if ropt else ("tls" if tls else "none")),
                  ("sni", sni), ("fp", fp), ("type", net), ("host", host), ("path", path),
                  ("pbk", ropt.get("public-key", "")), ("sid", ropt.get("short-id", "")),
                  ("flow", p.get("flow", ""))]
        return f"vless://{p.get('uuid','')}@{srv}:{port}?{qs(params)}#{urllib.parse.quote(name)}"

    if t == "trojan":
        # trojan 强制 TLS，即使配置里没写 tls: true
        params = [("security", "tls"), ("sni", sni), ("type", net),
                  ("host", host), ("path", path), ("fp", fp)]
        return f"trojan://{p.get('password','')}@{srv}:{port}?{qs(params)}#{urllib.parse.quote(name)}"

    if t == "ss":
        userinfo = base64.b64encode(
            f"{p.get('cipher','')}:{p.get('password','')}".encode()).decode().rstrip("=")
        plug = ""
        if p.get("plugin"):
            po = p.get("plugin-opts") or {}
            plug = "?plugin=" + urllib.parse.quote(
                f"{p['plugin']};" + ";".join(f"{k}={v}" for k, v in po.items()))
        return f"ss://{userinfo}@{srv}:{port}{plug}#{urllib.parse.quote(name)}"

    if t in ("hysteria2", "hy2"):
        params = [("sni", sni), ("insecure", "1" if p.get("skip-cert-verify") else ""),
                  ("obfs", p.get("obfs", ""))]
        pw = p.get("password") or p.get("auth") or ""
        return f"hysteria2://{pw}@{srv}:{port}?{qs(params)}#{urllib.parse.quote(name)}"

    if t == "tuic":
        params = [("sni", sni), ("alpn", "h3"),
                  ("congestion_control", p.get("congestion-controller", "bbr")),
                  ("udp_relay_mode", p.get("udp-relay-mode", "native"))]
        return (f"tuic://{p.get('uuid','')}:{p.get('password','')}@{srv}:{port}"
                f"?{qs(params)}#{urllib.parse.quote(name)}")

    return None


def parse_clash(text):
    """先试 yaml，失败用正则兜底（流式单行 YAML 很常见，非注水配置）"""
    try:
        import yaml
        d = yaml.safe_load(text)
        if isinstance(d, dict) and isinstance(d.get("proxies"), list):
            return d["proxies"]
    except Exception:
        pass
    text = text.replace("proxies:", "\nproxies:\n")
    nodes = []
    for ch in re.split(r"(?=[-]\s*name\s*:)", text):
        if "type:" not in ch:
            continue

        def g(k):
            m = re.search(rf'\b{k}\s*:\s*["\']?([^"\'\n,}}]+)', ch)
            return m.group(1).strip() if m else ""

        node = {"name": g("name"), "type": g("type"), "server": g("server"),
                "port": g("port"), "uuid": g("uuid"), "password": g("password"),
                "cipher": g("cipher"), "network": g("network") or "tcp",
                "tls": "tls: true" in ch.lower(),
                "servername": g("servername") or g("sni"),
                "client-fingerprint": g("client-fingerprint"), "flow": g("flow")}
        if node["server"] and node["port"]:
            nodes.append(node)
    return nodes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("-o", "--out", default="nodes_final.txt")
    ap.add_argument("--no-filter", action="store_true")
    a = ap.parse_args()

    files = a.files or sorted(glob.glob("*.yaml"))
    links, seen, stat = [], set(), {}
    for f in files:
        try:
            text = open(f, encoding="utf-8", errors="ignore").read()
        except Exception:
            continue
        for p in parse_clash(text):
            if not isinstance(p, dict):
                continue
            if not a.no_filter and bad(p.get("name", "")):
                continue
            try:
                lk = build_link(p)
            except Exception:
                continue
            if not lk or lk in seen:
                continue
            if "None" in lk.split("#")[0] or "@:" in lk:
                continue
            seen.add(lk)
            links.append(lk)
            t = p.get("type", "?")
            stat[t] = stat.get(t, 0) + 1

    open(a.out, "w").write("\n".join(links) + "\n")
    print(f"{len(links)} 条 -> {a.out}")
    print("协议:", stat)


if __name__ == "__main__":
    main()
