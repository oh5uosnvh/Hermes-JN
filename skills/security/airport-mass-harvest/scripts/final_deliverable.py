#!/usr/bin/env python3
"""机场 users 表交付生成器

一个目标一个文件，文件名=机场名，首行 `机场名 | 网站地址`，
有效账号在前（按剩余流量降序），`[过期号] 共N条` 分隔，过期/空号在后。

用法:
    final_deliverable.py <ALL_USERS.tsv> <site_meta.json> <outdir> [sub1.tsv sub2.tsv ...]

ALL_USERS.tsv 表头: site id email token uuid plan_id transfer_enable u d expired_at created_at
site_meta.json: {site: {"title": "...", "app_url": "...", "desc": "..."}}
sub*.tsv      : email \t token \t subscribe_url   (getSubscribe 补齐的，可多个)
"""
import os, re, sys, json, time, shutil, collections, datetime

if len(sys.argv) < 4:
    print(__doc__)
    sys.exit(1)

SRC, META_PATH, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
SUBFILES = sys.argv[4:]
now = int(time.time())
meta = json.load(open(META_PATH, encoding="utf-8")) if os.path.exists(META_PATH) else {}

# ---- 订阅映射 ----
submap = {}
for fp in SUBFILES:
    if not os.path.exists(fp):
        continue
    for line in open(fp, encoding="utf-8"):
        p = line.rstrip("\n").split("\t")
        if len(p) >= 3:
            submap[p[0]] = p[2]            # email -> url
            submap[f"{p[0]}|{p[1]}"] = p[2]  # email|token -> url

# ---- 读 users ----
sites = collections.OrderedDict()
with open(SRC, encoding="utf-8") as f:
    next(f, None)  # 表头
    for line in f:
        p = line.rstrip("\n").split("\t")
        if len(p) < 11:
            continue
        site, uid, email, token, uuid, plan, te, u, d, ea, ca = p[:11]
        sites.setdefault(site, []).append(dict(
            id=uid, email=email, token=token, uuid=uuid, plan=plan,
            te=te, u=u, d=d, ea=ea))

if os.path.isdir(OUT):
    shutil.rmtree(OUT)
os.makedirs(OUT)

# 中文后面不能跟 \b（汉字与汉字之间不算边界），用裸前缀
BADNAME = re.compile(
    r'^(v2board\d*|xboard|airport|机场|302|301|404|500|502|抱歉|站点已?暂停|'
    r'已关闭|已关停|注册关闭|关闭注册|维护中|forbidden|error|bad gateway|'
    r'not found|index|untitled|welcome)', re.I)
BADCH = re.compile(r'[<>:"|\\/*?\r\n\t]')


def clean_name(n):
    n = (n or "").strip()
    if not n or len(n) < 2 or BADNAME.match(n):
        return ""
    return BADCH.sub("_", n)[:60].strip(" ._")


def gb(x):
    try:
        return int(float(x or 0)) / 1073741824.0
    except Exception:
        return 0.0


def iv(x):
    try:
        return int(float(x or 0))
    except Exception:
        return 0


def fmt(r, sub):
    ea = iv(r["ea"])
    plan = r["plan"]
    parts = [r["email"],
             "套餐:" + ("无套餐" if plan in ("", "None") else f"id{plan}"),
             f"流量{gb(r['u']) + gb(r['d']):.2f}GB/{gb(r['te']):.0f}GB"]
    if ea <= 0:
        parts.append("到期永久")
    else:
        dt = (datetime.datetime.fromtimestamp(ea, datetime.timezone.utc)
              + datetime.timedelta(hours=8)).strftime("%Y-%m-%d")
        left = int((ea - now) / 86400)
        parts.append(f"到期{dt}(剩{left}天)" if left >= 0 else f"到期{dt}(已过期{-left}天)")
    if sub:
        parts.append(f"订阅:{sub}")
    if r["uuid"]:
        parts.append(f"uuid:{r['uuid']}")
    return "｜".join(parts)   # 全角竖线


index, tv, te_ = [], 0, 0
used = set()
for site, rows in sites.items():
    dom = site.replace("https://", "").replace("http://", "").rstrip("/")
    mt = meta.get(site, {}) or {}
    name = (clean_name(mt.get("title", ""))
            or clean_name((mt.get("desc") or "").split("\n")[0][:30])
            or dom)
    url = (mt.get("app_url") or "").strip() or ("https://" + dom)

    valid, dead = [], []
    for r in rows:
        sub = submap.get(f"{r['email']}|{r['token']}") or submap.get(r["email"], "")
        ea, te, used_b = iv(r["ea"]), iv(r["te"]), iv(r["u"]) + iv(r["d"])
        ok = te > 0 and (ea > now or ea == 0) and used_b < te
        (valid if ok else dead).append((fmt(r, sub), used_b, te))

    valid.sort(key=lambda x: -(x[2] - x[1]))
    dead.sort(key=lambda x: -x[1])

    fn = BADCH.sub("_", name)[:70]
    if fn in used:
        k = 2
        while f"{fn}_{k}" in used:
            k += 1
        fn = f"{fn}_{k}"
    used.add(fn)

    out = [f"{name} | {url}"]
    out += [v[0] for v in valid]
    if valid and dead:
        out.append(f"[过期号] 共{len(dead)}条")
    out += [e[0] for e in dead]

    with open(os.path.join(OUT, fn + ".txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")

    index.append((fn + ".txt", name, url, len(rows), len(valid), len(dead)))
    tv += len(valid)
    te_ += len(dead)

index.sort(key=lambda x: -x[4])
with open(os.path.join(OUT, "_INDEX.tsv"), "w", encoding="utf-8") as f:
    f.write("file\tairport_name\tsite_url\tusers\tvalid\texpired\n")
    for r in index:
        f.write("\t".join(str(x) for x in r) + "\n")

print(f"[+] {len(index)} 文件  有效 {tv}  过期/空号 {te_}  合计 {tv + te_}")
