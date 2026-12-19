#!/usr/bin/env python3
"""Read latest stored report or trend table from local SQLite history."""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parent.parent


def load_data_dir(config_path: Path | None) -> Path:
    cfg_file = config_path or (
        SKILL_ROOT / "config.local.json"
        if (SKILL_ROOT / "config.local.json").exists()
        else SKILL_ROOT / "config.example.json"
    )
    cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
    raw = cfg.get("storage", {}).get("dataDir", "./data")
    p = Path(raw).expanduser()
    return p if p.is_absolute() else (SKILL_ROOT / p).resolve()


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect latest stored analytics report or history.")
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--mode", choices=("latest", "history"), default="latest")
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()

    data_dir = load_data_dir(args.config)
    if args.mode == "latest":
        latest = data_dir / "latest_mobile_report.txt"
        if not latest.exists():
            print("暂无历史日报，请先执行一次采集与 evaluate_douplus.py。")
            return 1
        print(latest.read_text(encoding="utf-8"))
        return 0

    db_path = data_dir / "douyin_monitor.sqlite"
    if not db_path.exists():
        print("暂无历史数据库。")
        return 1
    conn = sqlite3.connect(str(db_path))
    rows = conn.execute(
        """
        SELECT collected_at, video_id, action, score, budget_rmb, target_goal, launch_window
        FROM decisions
        ORDER BY collected_at DESC, score DESC
        LIMIT ?
        """,
        (args.limit,),
    ).fetchall()
    conn.close()
    if not rows:
        print("暂无决策记录。")
        return 0
    for r in rows:
        print(f"{r[0]} | {r[1]} | {r[2]} ({r[3]}分) | {r[4]}元 | {r[5]} | {r[6]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
