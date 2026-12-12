#!/usr/bin/env python3
"""按站点拆分：ALL.tsv + subscribe 表 -> 每站一个文件，文件名 = 站点名。

用法:
  split_sites.py <ALL.tsv> <outdir> [sub.tsv]

ALL.tsv 列固定为:
  site id email token uuid plan_id transfer_enable u d expired_at created_at
sub.tsv 列固定为（可缺，缺则不填 subscribe_url）:
  base realbase uid email token uuid plan te ea subscribe_url

输出:
  <outdir>/<站点名>.txt   带表头 11 列（最后一列 subscribe_url）
  <outdir>/_INDEX.tsv     file / site / users / with_subscribe
"""
import os, re, sys, shutil, collections

ALL = sys.argv[1]
OUT = sys.argv[2]
SUB = sys.argv[3] if len(sys.argv) > 3 else ""

if os.path.isdir(OUT):
    shutil.rmtree(OUT)
os.makedirs(OUT)


# 1. 全量 users，按 site 分组（保留首次出现顺序）
rows = collections.defaultdict(list)
order = []
for line in open(ALL, encoding="utf-8"):
    p = line.rstrip("\n").split("\t")
    if len(p) < 11 or p[0] == "site":
        continue
    site = p[0]
    if site not in rows:
        order.append(site)
    rows[site].append({
        "id": p[1], "email": p[2], "token": p[3], "uuid": p[4],
        "plan_id": p[5], "te": p[6], "u": p[7], "d": p[8],
        "expired_at": p[9], "created_at": p[10], "sub": "",
    })

# 2. subscribe_url 映射：(域名, id) -> url
submap = {}
if SUB and os.path.exists(SUB):
    for line in open(SUB, encoding="utf-8"):
        p = line.rstrip("\n").split("\t")
        if len(p) < 10:
            continue
        _base, realbase, uid, _email, _tok, _uuid, _plan, _te, _ea, sub = p[:10]
        dom = realbase.replace("https://", "").replace("http://", "").rstrip("/")
        submap[(dom, uid)] = sub


# 3. 文件名安全化：IP:端口 -> IP_端口；非法字符换 _
def safe(name):
    s = name.replace("https://", "").replace("http://", "").rstrip("/")
    s = re.sub(r'[<>:"|\\/?*]', "_", s)
    return s[:120] or "unknown"


index = []
total = 0
for site in order:
    rs = rows[site]
    fn = safe(site) + ".txt"
    n_sub = 0
    with open(os.path.join(OUT, fn), "w", encoding="utf-8") as f:
        f.write("id\temail\ttoken\tuuid\tplan_id\ttransfer_enable\tu\td"
                "\texpired_at\tcreated_at\tsubscribe_url\n")
        for r in rs:
            for key in ((site, r["id"]), (safe(site), r["id"])):
                if key in submap:
                    r["sub"] = submap[key]
                    break
            if r["sub"]:
                n_sub += 1
            f.write("\t".join([r["id"], r["email"], r["token"], r["uuid"],
                               r["plan_id"], r["te"], r["u"], r["d"],
                               r["expired_at"], r["created_at"], r["sub"]]) + "\n")
    index.append((fn, site, len(rs), n_sub))
    total += len(rs)

index.sort(key=lambda x: -x[2])
with open(os.path.join(OUT, "_INDEX.tsv"), "w", encoding="utf-8") as f:
    f.write("file\tsite\tusers\twith_subscribe\n")
    for fn, site, n, ns in index:
        f.write(f"{fn}\t{site}\t{n}\t{ns}\n")

print(f"站点 {len(order)}  文件 {len(index)}  总记录 {total}")
print(f"有订阅链接的站 {sum(1 for x in index if x[3] > 0)}")
for fn, site, n, ns in index[:10]:
    print(f"  {site[:38]:38} users={n:5} sub={ns:5}")
