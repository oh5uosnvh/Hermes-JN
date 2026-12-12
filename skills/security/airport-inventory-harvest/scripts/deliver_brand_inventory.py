#!/usr/bin/env python3
"""Merge probe results into a brand-level airport inventory (CSV + XLSX).

Usage:
    python3 deliver_brand_inventory.py --probe-out out/all --out-prefix airport_inventory

Input:  <probe-out>/results.csv  (probe_airports.py output, one row per host)
Output: <prefix>.csv / <prefix>.xlsx / <prefix>_summary.json

Rules:
  * one row per BRAND, not per domain — AFF channels give a brand many domains;
  * media/evaluation sites are filtered out, they are not airports;
  * "线路检测" / "官网" / "加速器" / "客户端" suffixes are stripped before
    grouping, otherwise 一翻云 and 一翻云 线路检测 count as two airports;
  * report both numbers: surviving brands AND surviving domains.
"""
import argparse
import csv
import json
import re
import sys
from collections import defaultdict

SUFFIX = re.compile(r"\s*(线路检测|线路测速|官网|官方网站|加速器|客户端|机场官网|"
                    r"专线|机场)$", re.I)
MEDIA_NAME = re.compile(r"(测评|评测|导航|推荐|指南|资讯|精选|汇总|大全|百科|wiki|"
                        r"排行榜|榜单|对比|教程|优惠码|测评站|博客)", re.I)
MEDIA_HOST = re.compile(r"(jichang|jichangk|clash|vpn|fanqiang|tizi|proxy|nav|"
                        r"daohang|ranking|rank|blog|wiki|news|baike)", re.I)


def norm_brand(name, host):
    n = (name or "").strip()
    for _ in range(3):
        n2 = SUFFIX.sub("", n).strip()
        if n2 == n:
            break
        n = n2
    if not n or n.lower() == host or re.match(r"^[\w.-]+\.[a-z]{2,}$", n, re.I):
        label = host.split(".")[0]
        if label in ("www", "vip", "api", "wep", "www1", "go", "sub"):
            parts = host.split(".")
            label = parts[1] if len(parts) > 1 else host
        n = label
    return n.strip()


def brand_key(name):
    return re.sub(r"[\s\-_·|｜:：,，.。()（）\[\]【】]+", "", name.lower())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe-out", required=True)
    ap.add_argument("--out-prefix", default="airport_inventory")
    args = ap.parse_args()

    src = f"{args.probe_out}/results.csv"
    # results.csv carries a UTF-8 BOM: without utf-8-sig the first key is
    # "\ufeffhost" and every host lookup silently returns empty.
    rows = list(csv.DictReader(open(src, encoding="utf-8-sig")))
    if not rows:
        print("no probe rows", file=sys.stderr)
        return 1

    groups = defaultdict(list)
    dropped_media = []
    for r in rows:
        host = (r.get("host") or "").strip()
        if not host:
            continue
        name = (r.get("name") or "").strip()
        if MEDIA_NAME.search(name) or (MEDIA_HOST.search(host) and r.get("state") != "alive"):
            dropped_media.append(r)
            continue
        groups[brand_key(norm_brand(name, host))].append((norm_brand(name, host), host, r))

    out_rows = []
    for key, items in groups.items():
        brand = max((i[0] for i in items), key=len)
        hosts = sorted({i[1] for i in items}, key=lambda h: (len(h), h))
        alive = [i for i in items if i[2].get("state") == "alive"]
        best = (alive or items)[0][2]
        out_rows.append({
            "机场名称": brand,
            "主域名": hosts[0],
            "全部域名": ",".join(hosts),
            "状态": best.get("state", ""),
            "存活域名数": f"{len(alive)}/{len(hosts)}",
            "HTTP": best.get("status", ""),
            "协议": best.get("scheme", ""),
            "最终URL": best.get("final_url", ""),
            "名称来源": best.get("name_from", ""),
            "采集来源": best.get("source", ""),
            "响应字节": best.get("bytes", ""),
            "耗时ms": best.get("elapsed_ms", ""),
            "备注": "",
        })

    out_rows.sort(key=lambda r: (r["状态"] != "alive", r["机场名称"].lower()))
    fields = list(out_rows[0].keys())
    with open(f"{args.out_prefix}.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(out_rows)

    alive_brands = [r for r in out_rows if r["状态"] == "alive"]
    alive_hosts = sorted({h for r in alive_brands for h in r["全部域名"].split(",")})
    dead = [r for r in out_rows if r["状态"] != "alive"]
    states = defaultdict(int)
    for r in rows:
        states[r.get("state", "")] += 1

    summary = {
        "probe_rows": len(rows),
        "unique_hosts_probed": len({r["host"] for r in rows}),
        "brands": len(out_rows),
        "alive_brands": len(alive_brands),
        "alive_hosts": len(alive_hosts),
        "dead_or_other_brands": len(dead),
        "states": dict(states),
        "dropped_media_rows": len(dropped_media),
        "named_from_page": sum(1 for r in rows
                              if r.get("name_from") in ("title", "og", "h1", "settings")),
    }
    json.dump(summary, open(f"{args.out_prefix}_summary.json", "w"),
              ensure_ascii=False, indent=2)

    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
        wb = Workbook()
        ws = wb.active
        ws.title = "存活机场"
        ws.append(fields)
        for c in ws[1]:
            c.font = Font(bold=True)
        for r in alive_brands:
            ws.append([r[f] for f in fields])
        ws.freeze_panes = "A2"
        widths = {"机场名称": 20, "主域名": 30, "全部域名": 55,
                  "最终URL": 45, "采集来源": 35}
        for i, f in enumerate(fields, 1):
            ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = widths.get(f, 12)

        ws2 = wb.create_sheet("未存活与异常")
        ws2.append(["机场名称", "域名", "状态", "HTTP", "备注"])
        for c in ws2[1]:
            c.font = Font(bold=True)
        for r in dead:
            ws2.append([r["机场名称"], r["主域名"], r["状态"], r["HTTP"], r["备注"]])
        wb.save(f"{args.out_prefix}.xlsx")
    except ImportError:
        print("openpyxl missing — xlsx skipped", file=sys.stderr)

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
