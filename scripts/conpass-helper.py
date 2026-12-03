#!/usr/bin/env python3
"""conPass 查询辅助脚本（仅服务器本地使用）。

后端账号 API 不返回 conPass，部署或排障时可用本脚本从数据库读取。
绝不把输出结果粘贴到公开仓库或聊天中。
"""
import argparse
import sqlite3


def main():
    ap = argparse.ArgumentParser(description="Query conPass from local panel DB")
    ap.add_argument("db", help="path to panel SQLite database")
    ap.add_argument("--username", help="query by username")
    ap.add_argument("--id", type=int, help="query by account id")
    args = ap.parse_args()

    conn = sqlite3.connect(args.db)
    if args.username:
        row = conn.execute(
            "select id,username,con_pass from account where username=?", (args.username,)
        ).fetchone()
    elif args.id:
        row = conn.execute(
            "select id,username,con_pass from account where id=?", (args.id,)
        ).fetchone()
    else:
        rows = conn.execute("select id,username,con_pass from account").fetchall()
        for r in rows:
            print("id=%s user=%s conPass=%s" % r)
        conn.close()
        return
    conn.close()
    if not row:
        print("not found")
        return
    print("id=%s user=%s conPass=%s" % row)


if __name__ == "__main__":
    main()
