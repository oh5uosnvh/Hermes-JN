#!/usr/bin/env python3
"""Seed pages -> candidate airport links.

Usage: harvest_links.py seeds.txt out.jsonl

A link is kept when its href looks like a registration/portal entry
(`register`, `auth/`, `?code=`) or its anchor text names a proxy service.
Media/code/social hosts are skipped: an aggregator links to other
aggregators, and those must never pad the airport list.
"""
import json
import re
import subprocess
import sys
from html import unescape
from urllib.parse import urlparse

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

SKIP_HOSTS = {
    "github.com", "raw.githubusercontent.com", "t.me", "telegram.org", "youtube.com",
    "youtu.be", "twitter.com", "x.com", "zhihu.com", "bilibili.com", "weibo.com",
    "baidu.com", "google.com", "cloudflare.com", "gstatic.com", "jsdelivr.net",
    "apple.com", "microsoft.com", "medium.com", "substack.com", "csdn.net",
}
SKIP_EXT = (".png", ".jpg", ".jpeg", ".svg", ".gif", ".css", ".js", ".ico", ".woff")
KEYWORDS = ("机场", "云", "加速", "梯", "vpn", "节点", "专线", "clash")
REG_MARKERS = ("register", "signup", "sign-up", "auth/", "?code=", "&code=", "#/reg")
GENERIC_ANCHOR = re.compile(r"(注册地址|官网|直达|立即注册|点击进入|访问|here|link)[:：]?", re.I)


def fetch(url, timeout=15):
    p = subprocess.run(
        ["curl", "-sS", "-L", "--compressed", "--max-time", str(timeout),
         "--doh-url", "https://1.1.1.1/dns-query", "-A", UA, url],
        capture_output=True, text=True, timeout=timeout + 10)
    return p.stdout if p.returncode == 0 else ""


def clean(s):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def harvest(page_url, html):
    out, page_host = [], (urlparse(page_url).hostname or "").lower()
    for m in re.finditer(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html, re.I | re.S):
        href, text = m.group(1).strip(), clean(m.group(2))
        low = href.lower()
        if not low.startswith("http") or low.endswith(SKIP_EXT):
            continue
        host = (urlparse(href).hostname or "").lower()
        if not host or host == page_host:
            continue
        if host in SKIP_HOSTS or any(host.endswith("." + h) for h in SKIP_HOSTS):
            continue
        looks_reg = any(k in low for k in REG_MARKERS)
        looks_name = any(k in text.lower() for k in KEYWORDS) and 1 < len(text) < 40
        if not (looks_reg or looks_name):
            continue
        name = text if not GENERIC_ANCHOR.fullmatch(text) else ""
        out.append({"name": name, "url": href, "source": page_url})
    return out


def main():
    seeds = [l.strip() for l in open(sys.argv[1], encoding="utf-8") if l.strip()]
    dst = sys.argv[2]
    seen, rows = set(), []
    for page in seeds:
        html = fetch(page)
        if not html:
            print(f"  skip: {page}")
            continue
        batch = harvest(page, html)
        for r in batch:
            h = (urlparse(r["url"]).hostname or "").lower()
            if h in seen:
                continue
            seen.add(h)
            rows.append(r)
        print(f"  {page} -> {len(batch)} links ({len(rows)} unique hosts)")
    with open(dst, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"wrote {len(rows)} -> {dst}")


if __name__ == "__main__":
    main()
