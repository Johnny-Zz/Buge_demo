#!/usr/bin/env python3
"""Write a complete, date-relative demo dataset into the local planner DB."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'server'))

from buge.demo_data import seed_demo  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description='不鸽演示数据生成器')
    parser.add_argument('--data-dir', type=Path, default=None,
                        help='数据目录，默认读取 BUGE_DATA_DIR 或 server/data')
    parser.add_argument('--backup', action='store_true',
                        help='覆盖前先把现有数据库备份到 backups/')
    parser.add_argument('--force', action='store_true',
                        help='已有业务数据时直接覆盖，不创建备份')
    args = parser.parse_args()

    configured = args.data_dir or os.environ.get('BUGE_DATA_DIR')
    data_dir = Path(configured) if configured else ROOT / 'server' / 'data'
    if not data_dir.is_absolute():
        data_dir = ROOT / data_dir

    try:
        result = seed_demo(data_dir, backup=args.backup, force=args.force)
    except ValueError as error:
        parser.exit(1, f'{error}\n')

    labels = {'todo': '待办', 'doing': '进行中', 'done': '已完成', 'cancelled': '已取消'}
    counts = ' / '.join(f"{labels.get(key, key)} {value}"
                        for key, value in result['status_counts'].items())
    print(f"演示数据已写入：{result['db_path']}")
    print(f"任务 {result['tasks']}（{counts}）")
    print(f"固定安排 {result['fixed_blocks']}，任务执行块 {result['task_blocks']}，"
          f"可用时段 {result['availability']}，提醒 {result['reminders']}")
    if result['backup_path']:
        print(f"原数据库备份：{result['backup_path']}")
    print('演示数据以生成当天为基准；跨天演示前重新运行 reset_demo.sh 即可刷新日期。')
    print('启动工作台：npm run dev:planner')


if __name__ == '__main__':
    main()
