#!/usr/bin/env python3
"""清空 Hermes 会话库 ~/.hermes/state.db（sessions / messages / system_prompts 等）。

用在做完 prune 之后：prune 跳过 open 会话，而 `hermes sessions delete` 对**当前正在跑
turn 的会话**会报 “active turn lease or compression lock” 直接拒绝，CLI 无 --force 可绕。
这个脚本直连 SQLite 硬删，绕开 lease 检查。

用法:
  python3 purge_state_db.py                 # 备份 + 立即硬删 + 校验
  python3 purge_state_db.py --delay 240     # 脱离终端，4 分钟后执行（让本轮回复先落地）
  python3 purge_state_db.py --db /path      # 指定库（默认 $HERMES_HOME/state.db）
  python3 purge_state_db.py --no-backup

注意: 本轮的会话行被删后，gateway 结束 turn 时用 INSERT ... ON CONFLICT DO UPDATE
写回，会**重建同一个 session id 的行**并带本轮消息。要最终 0 行，就在回复落地后用
--delay 再跑一次；之后没有新用户消息就不会再有写入。
"""
import argparse
import json
import os
import sqlite3
import sys
import time

TABLES = [
    "messages",
    "system_prompts",
    "sessions",
    "session_model_usage",
    "gateway_routing",
    "session_turn_leases",
    "compression_locks",
    "async_delegations",
    "delivery_obligations",
    "conversation_generations",
]
COUNTERS = ["sessions", "messages", "system_prompts"]
FTS = ["messages_fts", "messages_fts_trigram"]


def home_db() -> str:
    home = os.environ.get("HERMES_HOME") or os.path.expanduser("~/.hermes")
    return os.path.join(home, "state.db")


def counts(c):
    out = {}
    for t in COUNTERS:
        try:
            out[t] = c.execute(f"select count(*) from {t}").fetchone()[0]
        except sqlite3.Error as e:
            out[t] = f"err:{e}"
    return out


def backup(db: str) -> str:
    dst_path = f"{db}.bak.purge-{int(time.time())}"
    src = sqlite3.connect(db)
    dst = sqlite3.connect(dst_path)
    src.backup(dst)
    dst.close()
    src.close()
    return dst_path


def purge(db: str, do_backup: bool) -> int:
    if not os.path.exists(db):
        print(f"no such db: {db}")
        return 1
    if do_backup:
        print("backup ->", backup(db))
    c = sqlite3.connect(db, timeout=30)
    c.execute("PRAGMA busy_timeout=30000")
    print("before", counts(c))
    with c:
        for t in TABLES:
            try:
                c.execute(f"delete from {t}")
            except sqlite3.Error as e:
                print(f"skip {t}: {e}")
        for t in FTS:
            try:
                c.execute(f"insert into {t}({t}) values('rebuild')")
            except sqlite3.Error as e:
                print(f"fts {t}: {e}")
    after = counts(c)
    c.close()
    print("after ", after)

    mirror = os.path.join(os.path.dirname(db), "sessions", "sessions.json")
    if os.path.exists(mirror):
        try:
            data = json.load(open(mirror))
            readme = data.get("_README")
            json.dump({"_README": readme} if readme else {}, open(mirror, "w"), ensure_ascii=False, indent=2)
            print("sessions.json -> only _README")
        except (OSError, ValueError) as e:
            print("sessions.json skip:", e)

    ok = all(after.get(t) == 0 for t in COUNTERS)
    print("RESULT", "CLEAN" if ok else "RESIDUAL")
    return 0 if ok else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=home_db())
    ap.add_argument("--delay", type=int, default=0, help="秒；>0 则 fork 脱离终端延迟执行")
    ap.add_argument("--no-backup", action="store_true")
    a = ap.parse_args()

    if a.delay > 0:
        pid = os.fork()
        if pid:
            print(f"detached pid={pid}, will purge {a.db} in {a.delay}s")
            return 0
        os.setsid()
        time.sleep(a.delay)
    return purge(a.db, not a.no_backup)


if __name__ == "__main__":
    sys.exit(main())
