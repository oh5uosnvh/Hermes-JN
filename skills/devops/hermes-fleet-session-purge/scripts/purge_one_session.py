#!/usr/bin/env python3
"""删除单个会话（含当前活跃会话），延迟执行以让本轮回复先落地。

用法:
  python3 purge_one_session.py --session <id> [--delay 秒] [--db path]
延迟 >0 时 fork 脱离终端，sleep 后再删（绕开 gateway 写回）。
"""
import argparse, json, os, sqlite3, sys, time

def home_db():
    return os.path.join(os.environ.get("HERMES_HOME") or os.path.expanduser("~/.hermes"), "state.db")

SESS_KEY_TABLES = ["session_model_usage", "compression_locks"]
CONV_KEY_TABLES = ["session_turn_leases"]

def purge(db, sid):
    if not os.path.exists(db):
        print("no db:", db); return 1
    c = sqlite3.connect(db, timeout=30)
    c.execute("PRAGMA busy_timeout=30000")
    with c:
        nm = c.execute("delete from messages where session_id=?", (sid,)).rowcount
        ns = c.execute("delete from sessions where id=?", (sid,)).rowcount
        nu = 0
        for t in SESS_KEY_TABLES:
            try: nu += c.execute(f"delete from {t} where session_id=?", (sid,)).rowcount
            except Exception as e: print("skip", t, e)
        for t in CONV_KEY_TABLES:
            try: nu += c.execute(f"delete from {t} where conversation_id=?", (sid,)).rowcount
            except Exception as e: print("skip", t, e)
        for t in ("messages_fts", "messages_fts_trigram"):
            try: c.execute(f"insert into {t}({t}) values('rebuild')")
            except Exception as e: print("fts skip", t, e)
    left_m = c.execute("select count(*) from messages where session_id=?", (sid,)).fetchone()[0]
    left_s = c.execute("select count(*) from sessions where id=?", (sid,)).fetchone()[0]
    c.close()
    print(f"purged session={sid} msgs={nm} session={ns} related={nu} | left msgs={left_m} session={left_s}")
    return 0 if (left_m == 0 and left_s == 0) else 2

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True)
    ap.add_argument("--db", default=home_db())
    ap.add_argument("--delay", type=int, default=0)
    a = ap.parse_args()
    if a.delay > 0:
        pid = os.fork()
        if pid:
            print(f"detached pid={pid}, will purge {a.session} in {a.delay}s"); return 0
        os.setsid()
        time.sleep(a.delay)
    return purge(a.db, a.session)

if __name__ == "__main__":
    sys.exit(main())
