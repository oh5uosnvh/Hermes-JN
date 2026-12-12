#!/usr/bin/env python3
"""Probe harvested airport sites: alive? what name does the page show?

Usage: probe_airports.py --raw-glob raw --out out [--workers 60]

Every request goes through curl with an explicit DoH resolver: airport
domains are heavy on CNAME chains and the local stub resolver misses a
lot of them. A DNS failure is its own state (`dns-fail`), never `dead`.

Name priority: settings.title > og:site_name > <title> segments > h1 >
listing-page hint > host label. A <title> equal to the hostname is a
JS-only shell, not a name.
"""
import argparse
import concurrent.futures
import csv
import html
import json
import os
import re
import subprocess
import tempfile
import time
from urllib.parse import urlparse

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

GENERIC = {
    "v2board", "xboard", "sspanel", "login", "sign in", "home", "index",
    "登录", "登入", "首页", "主页", "没有找到站点", "站点未找到", "welcome",
    "cloudflare", "just a moment...", "线路检测", "线路测速", "完成注册",
    "注册成功", "checking your browser ...", "security_verification",
}
PARKED = ("域名已过期", "此域名出售", "domain for sale", "buy this domain",
          "account suspended", "站点已关闭", "网站已关闭", "welcome to nginx",
          "it works!", "default page")


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def host_label(host):
    parts = [p for p in host.split(".") if p and p not in
             ("www", "com", "net", "org", "cc", "xyz", "top", "vip", "io", "co")]
    if not parts:
        return host
    label = parts[-1] if len(parts) == 1 else parts[-2]
    label = re.sub(r"\d{2,}$", "", label)
    return label.capitalize() if label.isascii() else label


def pick_name(body, hint):
    m = re.search(r"title\s*:\s*['\"]([^'\"\\]{1,80})['\"]", body)
    if m and clean(m.group(1)).lower() not in GENERIC:
        return clean(m.group(1)), "settings.title"
    m = re.search(r'og:site_name["\'][^>]*content=["\']([^"\']+)', body, re.I) or \
        re.search(r'content=["\']([^"\']+)["\'][^>]*og:site_name', body, re.I)
    if m and clean(m.group(1)).lower() not in GENERIC:
        return clean(m.group(1)), "og:site_name"
    m = re.search(r"<title[^>]*>(.*?)</title>", body, re.I | re.S)
    if m:
        raw = clean(m.group(1))
        for sep in ("｜", "|", " - ", " – ", "_", "—", "·", ":"):
            if sep in raw:
                for seg in raw.split(sep):
                    seg = seg.strip()
                    if seg and seg.lower() not in GENERIC:
                        return seg[:60], "title-seg"
        if raw and raw.lower() not in GENERIC:
            return raw, "title"
    m = re.search(r"<h1[^>]*>(.*?)</h1>", body, re.I | re.S)
    if m and clean(m.group(1))[:60].lower() not in GENERIC:
        return clean(m.group(1))[:60], "h1"
    if hint:
        return hint, "harvest"
    return "", "none"


def fetch(url, timeout=12):
    fd, path = tempfile.mkstemp(prefix="ap_")
    os.close(fd)
    try:
        cmd = ["curl", "-sS", "-L", "--compressed", "--max-time", str(timeout),
               "--connect-timeout", "8", "--doh-url", "https://1.1.1.1/dns-query",
               "-A", UA, "-H", "Accept-Language: zh-CN,zh;q=0.9",
               "-o", path,
               "-w", "%{http_code}\t%{url_effective}\t%{time_total}", url]
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 8)
        if p.returncode != 0:
            raise RuntimeError((p.stderr.strip().splitlines() or ["curl failed"])[-1])
        code, final, elapsed = (p.stdout.strip().split("\t") + ["", "", ""])[:3]
        with open(path, "rb") as f:
            body = f.read(600_000).decode("utf-8", "replace")
        return int(code) if code.isdigit() else 0, final, body, float(elapsed or 0)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def probe(row):
    url, hint = row["url"], clean(row.get("name") or "")
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    host = (urlparse(url).hostname or "").lower()
    rec = {"host": host, "url": url, "name_hint": hint, "source": row.get("source", ""),
           "final_url": "", "scheme": "", "status": "", "bytes": 0, "elapsed_ms": 0,
           "name": "", "name_from": "", "state": "", "note": ""}
    err = ""
    for scheme in ("https://", "http://"):
        try:
            status, final, body, elapsed = fetch(scheme + host + "/")
            low = body.lower()
            rec.update(final_url=final, scheme=scheme.rstrip(":/"), status=status,
                       bytes=len(body), elapsed_ms=int(elapsed * 1000))
            if any(m in low for m in PARKED):
                rec["state"] = "parked"
            elif "just a moment" in low or "cf-challenge" in low:
                rec["state"] = "challenge"
            elif status >= 400:
                rec["state"] = "error"
            elif len(body) < 400:
                rec["state"] = "empty"
            else:
                rec["state"] = "alive"
            name, src = pick_name(body, hint)
            if name and (name.lower() == host or host in name.lower()) and hint:
                name, src = hint, "harvest"
            if not name:
                name, src = host_label(host), "host-label"
            rec["name"], rec["name_from"] = name, src
            return rec
        except RuntimeError as e:
            err = str(e)[:60]
            if "resolve" in err.lower():
                rec["state"] = "dns-fail"
        except Exception as e:  # noqa: BLE001 - one host must not kill the sweep
            err = type(e).__name__
    rec["state"] = rec["state"] or "dead"
    rec["note"] = err
    rec["name"] = rec["name"] or hint or host_label(host)
    rec["name_from"] = rec["name_from"] or ("harvest" if hint else "host-label")
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-glob", default="raw")
    ap.add_argument("--out", default="out")
    ap.add_argument("--workers", type=int, default=60)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    rows = []
    for f in sorted(os.listdir(a.raw_glob)):
        if f.endswith(".jsonl"):
            for line in open(os.path.join(a.raw_glob, f), encoding="utf-8"):
                line = line.strip()
                if line:
                    try:
                        rows.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
    by_host = {}
    for r in rows:
        u = r.get("url") or ""
        if not u.startswith(("http://", "https://")):
            u = "https://" + u
        h = (urlparse(u).hostname or "").lower()
        if h and (h not in by_host or len(r.get("name") or "") > len(by_host[h].get("name") or "")):
            by_host[h] = dict(r, url=u)
    print(f"raw={len(rows)} hosts={len(by_host)}")

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as ex:
        futs = [ex.submit(probe, r) for r in by_host.values()]
        for i, fut in enumerate(concurrent.futures.as_completed(futs), 1):
            try:
                results.append(fut.result())
            except Exception as e:  # noqa: BLE001
                print("  probe error:", e)
            if i % 50 == 0:
                print(f"  {i}/{len(futs)}")

    results.sort(key=lambda r: (r["state"] != "alive", r["name"]))
    cols = ["host", "name", "name_from", "state", "status", "scheme", "final_url",
            "bytes", "elapsed_ms", "name_hint", "source", "url", "note"]
    with open(os.path.join(a.out, "results.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(results)
    json.dump(results, open(os.path.join(a.out, "results.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    states = {}
    for r in results:
        states[r["state"]] = states.get(r["state"], 0) + 1
    summary = {"raw_rows": len(rows), "unique_hosts": len(by_host),
               "states": states, "alive": states.get("alive", 0),
               "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    json.dump(summary, open(os.path.join(a.out, "summary.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
