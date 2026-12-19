#!/usr/bin/env python3
"""Initialize private config.local.json from config.example.json safely."""

from __future__ import annotations

import shutil
from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    src = SKILL_ROOT / "config.example.json"
    dst = SKILL_ROOT / "config.local.json"
    if dst.exists():
        print(f"已存在本地配置：{dst}（未覆盖）")
        return 0
    shutil.copyfile(src, dst)
    print(f"已生成本地私有配置：{dst}")
    print("请编辑该文件填入你自己的账号、预算、相似达人与推送渠道参数（已被 .gitignore 忽略，不会提交到 Git）。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
