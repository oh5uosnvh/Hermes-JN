#!/usr/bin/env python3
"""区分 Sub-Store 实例是 PWA（无数据）还是 server 版（有 /api/sub）

用法:
    python3 substore_probe.py hosts.jsonl     # 每行 {"host":..., "port":...}

输出:
    PWA      —— 所有路径同一个 HTML，数据在浏览器 localStorage，服务端没东西可拿
    AUTH     —— /api/sub 返回 401，有后端，值得继续探认证/开放注册/越权
    SERVER   —— /api/sub 返回 JSON，直接读

代理统一走 127.0.0.1:7890；并发 20 足够，再高会被目标拦。
"""
import sys, json, requests, urllib3
from concurrent.futures import ThreadPoolExecutor, as_completed
urllib3.disable_warnings()

P = {"http": "http://127.0.0.1:7890", "https": "http://127.0.0.1:7890"}
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

API_PATHS = ["/api/sub", "/api/subs", "/api/sub/", "/api/subs/",
             "/api/sub?token=", "/api/setting", "/api/settings",
             "/api/env", "/api/user", "/download/sub"]

SS_MARKERS = ("Sub-Store", "Sub Store", "sub-store", "substore", "/api/sub")


def probe(r):
    h, port = r["host"], r["port"]
    out = {**r, "flavor": None, "api_ok": []}
    for sch in ("http", "https"):
        base = f"{sch}://{h}:{port}"
        try:
            root = requests.get(base + "/", headers={"User-Agent": UA}, proxies=P,
                                verify=False, timeout=10, allow_redirects=True)
        except Exception:
            continue
        if root.status_code != 200:
            continue
        body = root.text[:100000]
        if not any(m in body for m in SS_MARKERS):
            continue
        out["flavor"] = "pwa?"
        for p in API_PATHS:
            try:
                a = requests.get(base + p, headers={"User-Agent": UA,
                                                    "Accept": "application/json"},
                                  proxies=P, verify=False, timeout=8)
                ct = (a.headers.get("content-type") or "").lower()
                if a.status_code == 200 and "json" in ct:
                    out["api_ok"].append(p)
                    out["flavor"] = "server"
                elif a.status_code == 401:
                    out["api_ok"].append(p + " (401)")
                    out["flavor"] = "auth"
            except Exception:
                pass
        if out["flavor"] == "pwa?":
            # 对所有路径都回同一个 HTML = 真 PWA，没有后端
            try:
                t = requests.get(base + "/zzz-nope-12345", headers={"User-Agent": UA},
                                 proxies=P, verify=False, timeout=8)
                out["pwa_confirmed"] = (len(t.content) == len(root.content))
            except Exception:
                pass
        break
    return out


def main():
    rows = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8") if l.strip()]
    hits = []
    with ThreadPoolExecutor(max_workers=20) as ex:
        for f in as_completed([ex.submit(probe, r) for r in rows]):
            try:
                res = f.result()
            except Exception:
                continue
            if res.get("flavor"):
                hits.append(res)
                print(f"  {res['flavor']:8s} {res['host']}:{res['port']} {res['api_ok'][:2]}",
                      file=sys.stderr)
    server = [h for h in hits if h["flavor"] in ("server", "auth")]
    print(json.dumps({"probed": len(rows), "ss_like": len(hits),
                      "server": len(server),
                      "server_list": [f"{h['host']}:{h['port']}" for h in server]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
