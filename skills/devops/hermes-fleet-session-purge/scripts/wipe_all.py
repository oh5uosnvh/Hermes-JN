#!/usr/bin/env python3
"""全清收尾：回复落地后删光会话表 + VACUUM 抹字节 + 清日志/缓存/回执/待发。

不含备份（全清模式下备份=残留）。SOUL.md / skills / config / auth / vault / cron /
/root/pentest / /root/apks 一律不动，留给风哥单独决定。

用法: wipe_all.py --delay 240
"""
import argparse, json, os, shutil, sqlite3, sys, time

TABLES = [
    "messages", "system_prompts", "sessions", "session_model_usage",
    "gateway_routing", "session_turn_leases", "compression_locks",
    "async_delegations", "delivery_obligations", "conversation_generations",
]
COUNTERS = ["sessions", "messages", "system_prompts"]
FTS = ["messages_fts", "messages_fts_trigram"]
CACHE_DIRS = ["terminal-output", "delegation", "documents", "images",
              "screenshots", "vision", "web", "partials", "audio", "videos"]


def home():
    return os.environ.get("HERMES_HOME") or os.path.expanduser("~/.hermes")


def wipe_db(db):
    if not os.path.exists(db):
        return "no db"
    c = sqlite3.connect(db, timeout=60)
    c.execute("PRAGMA busy_timeout=60000")
    with c:
        for t in TABLES:
            try:
                c.execute("delete from " + t)
            except sqlite3.Error as e:
                print("skip", t, e)
        for t in FTS:
            try:
                c.execute("insert into {0}({0}) values('rebuild')".format(t))
            except sqlite3.Error as e:
                print("fts", t, e)
    for stmt in ("PRAGMA wal_checkpoint(TRUNCATE)", "VACUUM"):
        try:
            c.execute(stmt)
        except sqlite3.Error as e:
            print(stmt, "->", e)
    after = {t: c.execute("select count(*) from " + t).fetchone()[0] for t in COUNTERS}
    c.close()
    return after


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--delay", type=int, default=0)
    a = ap.parse_args()
    if a.delay > 0:
        pid = os.fork()
        if pid:
            print("detached pid={}, wiping in {}s".format(pid, a.delay)); return 0
        os.setsid(); time.sleep(a.delay)

    h = home()
    db = os.path.join(h, "state.db")
    after = wipe_db(db)
    print("db after", after)

    # sessions.json 路由镜像归零
    mirror = os.path.join(h, "sessions", "sessions.json")
    if os.path.exists(mirror):
        try:
            d = json.load(open(mirror))
            json.dump({"_README": d.get("_README")}, open(mirror, "w"), ensure_ascii=False, indent=2)
            print("sessions.json zeroed")
        except (OSError, ValueError) as e:
            print("sessions.json skip", e)

    # 备份残留
    for f in os.listdir(h):
        if f.startswith("state.db.bak"):
            try: os.remove(os.path.join(h, f)); print("removed", f)
            except OSError: pass

    # 日志
    logs = os.path.join(h, "logs")
    shutil.rmtree(logs, ignore_errors=True); os.makedirs(logs, exist_ok=True)
    print("logs cleared")

    # 缓存痕迹
    cache = os.path.join(h, "cache")
    for d in CACHE_DIRS:
        shutil.rmtree(os.path.join(cache, d), ignore_errors=True)
        os.makedirs(os.path.join(cache, d), exist_ok=True)
    print("cache cleared")

    # 回执 / 待发
    for pat in ("telegram_update_receipts_",):
        for f in os.listdir(h):
            if f.startswith(pat):
                try: os.remove(os.path.join(h, f))
                except OSError: pass
    for d in ("pending_messages", "pending"):
        shutil.rmtree(os.path.join(h, d), ignore_errors=True)
    print("receipts/pending cleared")

    ok = all(v == 0 for v in after.values())
    print("VERDICT", "CLEAN" if ok else "RESIDUAL")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
