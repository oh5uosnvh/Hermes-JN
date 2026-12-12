#!/usr/bin/env python3
"""出变体 D 交付: 一机场一文件夹, <机场名>.txt(全部) + <机场名>_有效.txt(仅有效)。
用法: build_v2.py dumpdir site_meta.json outdir
  行格式: 邮箱:密码哈希｜套餐｜流量:已用:{used}GB/{total}GB｜订阅url｜uuid
"""
import os, sys, json, glob, re, time, shutil
DUMP, META_P, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
now = int(time.time())
META = json.load(open(META_P, encoding="utf-8")) if os.path.exists(META_P) else {}
def safe(s): return re.sub(r'[^A-Za-z0-9._-]', '_', s)[:80]
def fsname(n): return re.sub(r'[<>:"/\\|?*\r\n\t]', '_', (n or "").strip()).strip(" ._")[:60]
def gb(x):
    try: return int(float(x or 0)) / 1073741824.0
    except: return 0.0
def iv(x):
    try: return int(float(x or 0))
    except: return 0
if os.path.isdir(OUT): shutil.rmtree(OUT)
os.makedirs(OUT); used = set(); index = []
for fp in sorted(glob.glob(DUMP + "/*.jsonl")):
    key = os.path.basename(fp)[:-6]
    site = next((b for b in META if safe(b) == key), None) or key
    name = fsname((META.get(site, {}).get("title") or "").strip()) or fsname(site.replace("https://", "").replace("http://", "").rstrip("/"))
    host = site.replace("https://", "").replace("http://", "").rstrip("/"); rows = []
    for line in open(fp, encoding='utf-8', errors='ignore'):
        try: d = json.loads(line)
        except: continue
        e = d.get("email")
        if not e: continue
        pw = d.get("password") or ""; pid = d.get("plan_id")
        pname = d.get("_plan_name") or (f"套餐{pid}" if pid not in (None, "", 0) else "无套餐")
        ug = gb(d.get("u")) + gb(d.get("d")); tg = gb(d.get("transfer_enable")); ea = iv(d.get("expired_at"))
        tok = d.get("token"); sub = f"https://{host}/api/v1/client/subscribe?token={tok}" if tok else "无"
        v = iv(d.get("transfer_enable")) > 0 and (ea > now or ea == 0) and iv(d.get("u")) + iv(d.get("d")) < iv(d.get("transfer_enable"))
        ep = f"{e}:{pw}" if pw else e
        rows.append((v, f"{ep}｜{pname}｜流量:已用:{ug:.2f}GB/{tg:.0f}GB｜{sub}｜{d.get('uuid') or ''}", ug))
    if not rows: continue
    fn = name or "unnamed"; base = fn; k = 2
    while fn in used: fn = f"{base}_{k}"; k += 1
    used.add(fn); folder = os.path.join(OUT, fn); os.makedirs(folder)
    valid = sorted([r for r in rows if r[0]], key=lambda r: r[2])   # 已用升序 = 剩余流量降序
    exp = sorted([r for r in rows if not r[0]], key=lambda r: -r[2])  # 已用降序
    open(os.path.join(folder, fn + ".txt"), "w", encoding='utf-8').write("\n".join(r[1] for r in valid + exp) + "\n")
    open(os.path.join(folder, fn + "_有效.txt"), "w", encoding='utf-8').write("\n".join(r[1] for r in valid) + "\n")
    index.append((fn, host, len(rows), len(valid), len(exp)))
index.sort(key=lambda x: -x[3])
with open(os.path.join(OUT, "_INDEX.tsv"), "w", encoding='utf-8') as f:
    f.write("机场名称\t站点\t总用户\t有效\t过期空号\n")
    for r in index: f.write("\t".join(map(str, r)) + "\n")
print(f"[v2] folders={len(index)} total={sum(r[2] for r in index)} valid={sum(r[3] for r in index)}")
