#!/usr/bin/env python3
"""准备压测用的 401 条信息源：按编号（id）升序排列，默认筛选下恰好 401 条。

用法（在 backend/ 目录下）：
    .venv/bin/python scripts/seed_source_401.py                 # 写入 Store 默认库
    WORKBENCH_DB=/tmp/hv/wb.sqlite3 .venv/bin/python scripts/seed_source_401.py
    .venv/bin/python scripts/seed_source_401.py --reset         # 先清空 source 再写入
    .venv/bin/python scripts/seed_source_401.py --count 401 --last-name 末条唯一来源-401

最后一条来源的名称默认是 ``末条唯一来源-<count>``，便于“只匹配末条来源名称”的
竞态场景；其余来源名称为 ``压测信息源-{编号:04d}``。脚本只替换 source 模块记录，
其他模块的种子数据保持不动。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.store import store  # noqa: E402


def build_sources(count: int, last_name: str | None) -> list[dict]:
    last_name = last_name or f"末条唯一来源-{count}"
    rows: list[dict] = []
    for i in range(1, count + 1):
        if i == count:
            name = last_name
            source_type = "末页验证来源"
            url = f"https://last-source.example/{i}"
            frequency = "每日"
            owner = "值班末位"
            enabled = "是"
            remark = f"编号 {i} 的唯一末条来源，用于翻页与竞态核对"
            status = "已确认"
        else:
            name = f"压测信息源-{i:04d}"
            source_type = ["社交媒体", "社区论坛", "问答社区", "短视频平台", "行业站点"][i % 5]
            url = f"https://source-{i:04d}.example.com"
            frequency = ["每15分钟", "每小时", "每2小时", "每30分钟"][i % 4]
            owner = f"值班员{(i % 8) + 1:02d}"
            enabled = "是" if i % 7 else "否"
            remark = f"分页性能压测来源 {i}"
            status = ["已确认", "已确认", "待确认", "草稿"][i % 4]
        rows.append({
            "id": i,
            "status": status,
            "pending": status != "已确认",
            "abnormal": False,
            "源名称": name,
            "源类型": source_type,
            "URL": url,
            "采集频率": frequency,
            "负责人": owner,
            "是否启用": enabled,
            "备注": remark,
        })
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=401)
    parser.add_argument("--last-name", default=None)
    parser.add_argument("--reset", action="store_true", help="写入前替换整个 source 模块")
    args = parser.parse_args()

    db_path = os.environ.get("WORKBENCH_DB", str(store.path))
    rows = build_sources(args.count, args.last_name)

    import sqlite3
    from contextlib import closing

    with closing(store.connect()) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)"
        )
        existing = db.execute(
            "SELECT records FROM modules WHERE name='source'"
        ).fetchone()
        if existing is None:
            db.execute(
                "INSERT INTO modules (name, records) VALUES ('source', ?)",
                (json.dumps(rows, ensure_ascii=False),),
            )
            action = "inserted"
        elif args.reset:
            db.execute(
                "UPDATE modules SET records=? WHERE name='source'",
                (json.dumps(rows, ensure_ascii=False),),
            )
            action = "replaced"
        else:
            # 幂等：若已有同编号压测数据则整体替换为标准 401 序列。
            current = json.loads(existing[0])
            if len(current) == args.count and all(int(r.get("id", 0)) == i for i, r in enumerate(current, 1)):
                action = "already-ready"
            else:
                db.execute(
                    "UPDATE modules SET records=? WHERE name='source'",
                    (json.dumps(rows, ensure_ascii=False),),
                )
                action = "replaced"

    print(f"[{action}] source 模块已写入 {len(rows)} 条来源 -> {db_path}")
    print(f"首条 id={rows[0]['id']} name={rows[0]['源名称']}")
    print(f"末条 id={rows[-1]['id']} name={rows[-1]['源名称']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
