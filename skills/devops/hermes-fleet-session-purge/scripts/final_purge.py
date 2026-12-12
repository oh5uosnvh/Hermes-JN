#!/usr/bin/env python3
"""全清收尾：回复落地后删掉本轮会话 + 把旧字节从磁盘抹掉 + 日志再扫一遍。

用在「全清 / 一丝不留」模式。会话表删完后 gateway 结束 turn 会 INSERT ... ON CONFLICT
写回同 id 的行，所以这一刀必须延迟到回复落地之后。

用法:
  python3 final_purge.py                      # 立即执行
  python3 final_purge.py --delay 240          # 4 分钟后执行
  python3 final_purge.py --db /path/state.db  # 指定库（默认 $HERMES_HOME/state.db）

不建备份：全清模式下备份本身就是残留，历史遗留的 state.db.bak.* 另行 rm。
输出最终计数与 VERDICT CLEAN/RESIDUAL。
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


def hermes_home() -> str:
    return os.environ.get("HERMES_HOME") or os.path.expanduser("~/.hermes")


def purge(db: str) -> int:
    if not os.path.exists(db):
        print("no such db:", db)
        return 1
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
    # -wal 里的旧页要 TRUNCATE 才截得掉；主库里的已删页要 VACUUM 才重排
    for stmt in ("PRAGMA wal_checkpoint(TRUNCATE)", "VACUUM"):
        try:
            c.execute(stmt)
        except sqlite3.Error as e:
            print(stmt, "->", e)
    after = {t: c.execute("select count(*) from " + t).fetchone()[0] for t in COUNTERS}
    c.close()
    print("after", after)

    home = os.path.dirname(db)
    mirror = os.path.join(home, "sessions", "sessions.json")
    if os.path.exists(mirror):
        try:
            data = json.load(open(mirror))
            json.dump({"_README": data.get("_README")}, open(mirror, "w"), ensure_ascii=False, indent=2)
            print("sessions.json -> only _README")
        except (OSError, ValueError) as e:
            print("sessions.json skip:", e)

    # 本轮回复会重新写日志，落地后再清一次
    logs = os.path.join(home, "logs")
    for root, _dirs, files in os.walk(logs):
        for f in files:
            try:
                os.remove(os.path.join(root, f))
            except OSError:
                pass
    os.makedirs(logs, exist_ok=True)
    print("logs cleared")

    ok = all(v == 0 for v in after.values())
    print("VERDICT", "CLEAN" if ok else "RESIDUAL")
    return 0 if ok else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(hermes_home(), "state.db"))
    ap.add_argument("--delay", type=int, default=0, help="秒；>0 则 fork 脱离终端延迟执行（让本轮回复先落地）")
    a = ap.parse_args()

    if a.delay > 0:
        pid = os.fork()
        if pid:
            print("detached pid={}, will purge {} in {}s".format(pid, a.db, a.delay))
            return 0
        os.setsid()
        time.sleep(a.delay)
    return purge(a.db)


if __name__ == "__main__":
    sys.exit(main())
