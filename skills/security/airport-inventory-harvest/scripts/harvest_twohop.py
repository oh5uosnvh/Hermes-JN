#!/usr/bin/env python3
"""Two-hop airport harvester: index -> on-site detail pages -> outbound sites.

Usage:
    python3 harvest_twohop.py seeds.txt out.jsonl [--max-detail 400]

Why the one-hop `harvest_links.py` is not enough on ranking sites: they keep
the airport's own page on-site (/airports/<slug>, /review/<slug>, /brands/<x>)
and only put the registration link inside it. So this script walks same-host
detail pages (depth 1) and records the outbound link plus the brand name the
detail page shows.

Output rows: {"name","url","source","via"} (JSONL).
Verified: jichangk.com/review -> 206 detail pages -> 539 candidates / 24 hosts.
"""
import argparse
import concurrent.futures
import json
import re
import subprocess
import sys
from html import unescape
from urllib.parse import urljoin, urlparse

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

SKIP_HOSTS = {
    "github.com", "raw.githubusercontent.com", "gitee.com", "t.me", "telegram.org",
    "youtube.com", "youtu.be", "twitter.com", "x.com", "zhihu.com", "bilibili.com",
    "weibo.com", "baidu.com", "google.com", "bing.com", "cloudflare.com",
    "gstatic.com", "jsdelivr.net", "apple.com", "microsoft.com", "medium.com",
    "substack.com", "csdn.net", "juejin.cn", "facebook.com", "instagram.com",
    "tiktok.com", "wikipedia.org", "npmjs.com", "unpkg.com", "fonts.googleapis.com",
    "googletagmanager.com", "google-analytics.com", "cnzz.com", "51.la",
}
SKIP_EXT = (".png", ".jpg", ".jpeg", ".svg", ".gif", ".css", ".js", ".ico",
            ".woff", ".woff2", ".webp", ".mp4", ".pdf", ".zip")
DETAIL_PAT = re.compile(r"/(airports?|review|reviews|brands?|jichang|detail|p|post|"
                        r"ranking|rank|compare|topic|archives?)/", re.I)
CHROME = re.compile(r"^(首页|主页|关于|联系|隐私|条款|免责|登录|注册页面|更多|全部|"
                    r"上一页|下一页|返回|目录|导航|排行榜|评测|教程|指南|博客|"
                    r"home|about|contact|privacy|terms|login|more|next|prev)$", re.I)


def fetch(url, timeout=18):
    p = subprocess.run(
        ["curl", "-sS", "-L", "--compressed", "--max-time", str(timeout),
         "--doh-url", "https://1.1.1.1/dns-query", "-A", UA, url],
        capture_output=True, text=True, timeout=timeout + 8)
    return p.stdout if p.returncode == 0 else ""


def clean(s):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def links(html, base):
    """[(href, anchor_text)] resolved against base."""
    out = []
    for m in re.finditer(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html, re.S | re.I):
        href = m.group(1).strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        try:
            out.append((urljoin(base, href), clean(m.group(2))[:80]))
        except Exception:
            continue
    return out


def page_name(html, host):
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    title = clean(m.group(1)) if m else ""
    m2 = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.S | re.I)
    h1 = clean(m2.group(1)) if m2 else ""
    m3 = re.search(r'og:site_name"\s*content="([^"]+)"', html, re.I)
    og = clean(m3.group(1)) if m3 else ""
    for cand in (og, h1, *re.split(r"[|｜\-–_·:]", title)):
        c = (cand or "").strip()
        if not c or c.lower() == host.lower() or len(c) > 40:
            continue
        if c.lower() in ("v2board", "xboard", "sspanel", "登录", "首页", "welcome",
                         "just a moment...", "线路检测", "没有找到站点"):
            continue
        return c
    return ""


def crawl_seed(seed, max_detail, detail_cap=400):
    host = urlparse(seed).netloc.lower()
    html = fetch(seed)
    if not html:
        print(f"  !! {seed} fetch failed", file=sys.stderr)
        return [], 0
    cands, details = [], []
    for href, text in links(html, seed):
        h = urlparse(href).netloc.lower()
        path = urlparse(href).path.lower()
        if href.lower().endswith(SKIP_EXT):
            continue
        if h == host or h.endswith("." + host):
            if DETAIL_PAT.search(path) and href != seed:
                details.append((href, text))
            continue
        if h in SKIP_HOSTS or not text or CHROME.match(text):
            continue
        cands.append({"name": text, "url": href, "source": seed, "via": "index"})
    details = list(dict.fromkeys(details))[:detail_cap]
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        pages = list(ex.map(lambda t: (t[0], fetch(t[0]), t[1]), details))
    for url, body, anchor in pages:
        if not body:
            continue
        brand = page_name(body, host) or anchor
        found = 0
        for href, text in links(body, url):
            h = urlparse(href).netloc.lower()
            if h == host or h.endswith("." + host) or h in SKIP_HOSTS:
                continue
            if href.lower().endswith(SKIP_EXT) or CHROME.match(text or ""):
                continue
            cands.append({"name": brand or text, "url": href, "source": seed, "via": url})
            found += 1
        if found == 0:
            cands.append({"name": brand or anchor, "url": url, "source": seed, "via": "detail-only"})
    return cands, len(details)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("seeds")
    ap.add_argument("out")
    ap.add_argument("--max-detail", type=int, default=400)
    args = ap.parse_args()
    seeds = [s.strip() for s in open(args.seeds) if s.strip() and not s.startswith("#")]
    total = 0
    with open(args.out, "w", encoding="utf-8") as fh:
        for seed in seeds:
            cands, ndetail = crawl_seed(seed, args.max_detail)
            for c in cands:
                fh.write(json.dumps(c, ensure_ascii=False) + "\n")
            total += len(cands)
            print(f"  {seed} -> {len(cands)} candidates from {ndetail} detail pages")
    print(f"wrote {total} -> {args.out}")


if __name__ == "__main__":
    main()
