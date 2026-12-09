"""Consistent local backups and conservative recovery of pending reminders."""
import argparse
import sqlite3
from datetime import datetime
from pathlib import Path

from .database import Store, rows, save
from .models import TZ
from .planner import stamp


def backup(source: Path, destination: Path):
    if source.resolve() == destination.resolve():
        raise ValueError('备份目标须与原数据库不同')
    if not source.exists():
        raise ValueError('源数据库不存在')
    if destination.exists():
        raise ValueError('备份文件已存在，请使用新的文件名')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(source) as original, sqlite3.connect(destination) as copied:
        original.backup(copied)


def restore(snapshot: Path, target: Path):
    if not snapshot.exists() or snapshot.resolve() == target.resolve():
        raise ValueError('请选择存在且不同于目标的备份文件')
    with sqlite3.connect(snapshot) as source:
        if source.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('备份完整性检查失败')
        if source.execute('PRAGMA user_version').fetchone()[0] != 1:
            raise ValueError('不支持此数据库版本')
        expected = {'task', 'calendar_block', 'availability', 'reminder', 'risk_preference', 'settings'}
        actual = {row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not expected.issubset(actual):
            raise ValueError('备份缺少业务数据表')
        if target.exists():
            suffix = datetime.now(TZ).strftime('%Y%m%d-%H%M%S-%f')
            backup(target, target.with_name(target.name+'.before-restore-'+suffix))
        target.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(target) as destination:
            source.backup(destination)
    now = datetime.now(TZ)
    with Store(target).transaction() as connection:
        for reminder in rows(connection, 'reminder'):
            if reminder['status'] == 'pending' and stamp(reminder['due_at']) <= now:
                reminder.update(status='cancelled', generation=reminder['generation']+1,
                                error='从备份恢复的过时待发提醒已停用，请核对后重新设置。')
                save(connection, 'reminder', reminder)


def main():
    parser = argparse.ArgumentParser(description='不鸽本机数据库备份与恢复；恢复前须停止服务和提醒进程')
    parser.add_argument('operation', choices=['backup', 'restore'])
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    try:
        (backup if args.operation == 'backup' else restore)(args.source, args.destination)
    except (ValueError, sqlite3.Error) as error:
        parser.exit(1, f'{error}\n')
    print('备份完成' if args.operation == 'backup' else '恢复完成，请重启服务并核对提醒')


if __name__ == '__main__':
    main()
