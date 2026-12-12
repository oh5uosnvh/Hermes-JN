#!/usr/bin/env python3
"""Generate the 账号本 txt deliverable (full-width ｜, filename=机场名, no brand in line)
from a scan json produced by collect_quanqiu.py / int_token_scan.py / segscan.py.

Usage: gen_books.py <scan.json> <out.txt> <机场名>

scan.json = list of records with keys: n, uuid, up, down, total(bytes), expire(epoch or empty), n_nodes, token_url
Emits lines:
  流量:已用:{used}GB/{total}GB｜到期:{YYYY-MM-DD|永久}｜节点:{n}｜订阅:{url}｜{uuid}
Sort: expiry desc (永久/最长 first), tie-break quota desc. used = (upload+download)/GB.
"""
import sys, json, datetime
GB = 1073741824
scan, out, name = sys.argv[1], sys.argv[2], sys.argv[3]
rows = [r for r in json.load(open(scan)) if r.get('uuid')]

def fmtg(v):
    v = round(v, 2)
    return str(int(v)) if v == int(v) else f"{v:.2f}"

def exp(e):
    try:
        e = int(e)
    except Exception:
        return '永久'
    if e <= 0:
        return '永久'
    return datetime.datetime.fromtimestamp(e, datetime.timezone.utc).strftime('%Y-%m-%d')

def used_gb(r):
    return (int(r.get('up') or 0) + int(r.get('down') or 0)) / GB

def total_gb(r):
    try:
        return int(r.get('total') or 0) / GB
    except Exception:
        return 0.0

def keyf(r):
    try:
        e = int(r.get('expire') or 0)
    except Exception:
        e = 0
    return (-(e if e > 0 else 9999999999), -total_gb(r))

rows.sort(key=keyf)
lines = [
    f"流量:已用:{fmtg(used_gb(r))}GB/{fmtg(total_gb(r))}GB\uff5c到期:{exp(r.get('expire'))}\uff5c"
    f"节点:{r.get('n_nodes')}\uff5c订阅:{r.get('token_url')}\uff5c{r['uuid']}"
    for r in rows
]
open(out, 'w', encoding='utf-8').write("\n".join(lines) + "\n")
print(f"{name}: {len(lines)} lines -> {out}")
