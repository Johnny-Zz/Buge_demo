"""Date-relative demo data for the local planner.

The demo is intentionally generated at run time instead of being stored as a
static SQL dump. Deadlines, fixed events and reminders then stay meaningful
whenever the course demo is prepared.
"""
from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import date, datetime, time, timedelta
from pathlib import Path

from .database import Store, TABLES, save, set_setting
from .models import TZ


def _iso(value: datetime) -> str:
    return value.astimezone(TZ).isoformat(timespec='seconds')


def _task(record_id: str, title: str, status: str, *, due: datetime | None = None,
          date_only: date | None = None, remaining: int | None = None, notes: str = '',
          started_at: datetime | None = None, completed_at: datetime | None = None) -> dict:
    if due is not None and date_only is not None:
        raise ValueError('任务只能选择明确截止或日期截止')
    return {
        'id': record_id,
        'title': title,
        'deadline_date': (due.date() if due else date_only).isoformat() if (due or date_only) else None,
        'deadline_at': _iso(due) if due else None,
        'remaining_min': remaining,
        'notes': notes,
        'status': status,
        'revision': 1,
        'started_at': _iso(started_at) if started_at else None,
        'completed_at': _iso(completed_at) if completed_at else None,
    }


def _block(record_id: str, kind: str, title: str, start: datetime, end: datetime, *,
           task_id: str | None = None, repeat_weekly: bool = False, notes: str = '') -> dict:
    return {
        'id': record_id,
        'kind': kind,
        'title': title,
        'notes': notes,
        'task_id': task_id,
        'start_at': _iso(start),
        'end_at': _iso(end),
        'repeat_weekly': repeat_weekly,
        'revision': 1,
    }


def _window(record_id: str, weekday: int, start: str, end: str) -> dict:
    return {'id': record_id, 'weekday': weekday, 'start': start, 'end': end}


def _reminder(record_id: str, task_id: str, target: str, lead_min: int, due_at: datetime,
              block_id: str | None = None) -> dict:
    return {
        'id': record_id,
        'task_id': task_id,
        'block_id': block_id,
        'target': target,
        'lead_min': lead_min,
        'generation': 1,
        'status': 'pending',
        'error': None,
        'sent_at': None,
        'due_at': _iso(due_at),
    }


def _build(now: datetime) -> dict:
    today = now.date()

    def at(offset: int, hour: int, minute: int) -> datetime:
        return datetime.combine(today + timedelta(days=offset), time(hour, minute), TZ)

    def weekday_offset(target: int) -> int:
        return target - today.weekday()

    def next_weekday(target: int, hour: int, minute: int) -> datetime:
        candidate = at((target - today.weekday()) % 7, hour, minute)
        return candidate if candidate > now else candidate + timedelta(days=7)

    def today_or_tomorrow(hour: int, minute: int) -> datetime:
        candidate = at(0, hour, minute)
        return candidate if candidate > now else at(1, hour, minute)

    tasks = [
        _task('demo-task-01', '软件工程课设报告初稿', 'doing', due=at(3, 23, 59), remaining=480,
              notes='整合 SRS、设计、测试三章，先写主线再补图表。',
              started_at=now - timedelta(days=1)),
        _task('demo-task-02', '数据库课程设计 ER 图', 'todo', due=at(2, 23, 0), remaining=180,
              notes='补齐任务、时间块、提醒三组关系，导出 PNG 放进设计文档。'),
        _task('demo-task-03', '高等数学第 12 章作业', 'todo', due=at(1, 22, 0), remaining=90,
              notes='重点做曲线积分与格林公式。'),
        _task('demo-task-04', '英语六级听力训练', 'todo', due=at(5, 22, 0), remaining=120,
              notes='完成两套真题听力并整理错题。'),
        _task('demo-task-05', '数据结构实验报告', 'doing', due=at(3, 22, 0), remaining=150,
              notes='补充平衡树旋转过程的截图和复杂度分析。',
              started_at=now - timedelta(hours=6)),
        _task('demo-task-06', '组会汇报材料', 'todo', due=at(1, 14, 0), remaining=300,
              notes='本周进度、排程算法演示、下周计划，控制在 8 页内。'),
        _task('demo-task-07', '兼职排班表确认', 'done', due=at(-1, 18, 0), remaining=20,
              notes='已和店长确认周末班次。', completed_at=at(-1, 18, 20)),
        _task('demo-task-08', '社团活动海报', 'done', due=at(-2, 18, 0), remaining=60,
              notes='终稿已发社团群。', completed_at=at(-2, 16, 0)),
        _task('demo-task-09', '体测预约', 'done', due=at(-3, 12, 0), remaining=15,
              notes='预约周六上午第三批。', completed_at=at(-3, 11, 0)),
        _task('demo-task-10', '旧版群聊原型清理', 'cancelled', due=at(-4, 18, 0), remaining=120,
              notes='保留在 /legacy 作为过程材料，不再投入时间。'),
        _task('demo-task-11', '购买移动硬盘', 'cancelled', due=at(2, 20, 0), remaining=30,
              notes='先用现有备份盘，双十一后再看。'),
        _task('demo-task-12', '预约图书馆研讨室', 'todo', date_only=today + timedelta(days=4), remaining=20,
              notes='小组讨论用，具体时段待定。'),
        _task('demo-task-13', '整理问卷数据', 'done', due=at(-5, 18, 0), remaining=90,
              notes='44 份有效问卷已导出 CSV。', completed_at=at(-5, 17, 30)),
        _task('demo-task-14', '写周报', 'todo', due=next_weekday(4, 18, 0), remaining=60,
              notes='汇总本周完成项、风险和下周计划。'),
        _task('demo-task-15', '复习线性代数', 'todo', due=at(6, 22, 0), remaining=240,
              notes='特征值与二次型，配合课后题。'),
        _task('demo-task-16', '准备英语课堂展示', 'doing', due=at(3, 10, 0), remaining=120,
              notes='主题：AI 辅助学习；准备 5 分钟讲稿和 6 页幻灯片。',
              started_at=now - timedelta(hours=2)),
        _task('demo-task-17', '打印实验报告', 'todo', due=at(1, 12, 0), remaining=30,
              notes='去图书馆打印店，双面装订。'),
        _task('demo-task-18', '给导师发进度邮件', 'todo', due=today_or_tomorrow(18, 0), remaining=20,
              notes='附上本周提交记录和下周计划。'),
        _task('demo-task-19', '修复排程冲突 bug', 'done', due=at(-1, 12, 0), remaining=60,
              notes='写入前重查最新日程，冲突返回 409。', completed_at=at(-1, 20, 0)),
        _task('demo-task-20', '更新 README', 'done', due=at(-2, 12, 0), remaining=30,
              notes='补启动方式、验收命令和项目文档入口。', completed_at=at(-2, 11, 30)),
        _task('demo-task-21', '备份数据库', 'todo', due=today_or_tomorrow(23, 0), remaining=15,
              notes='演示前导出 SQLite 快照，确认恢复流程。'),
        _task('demo-task-22', '课程论文选题调研', 'todo', due=at(5, 22, 0), remaining=300,
              notes='对比三个选题的文献量和可实现性。'),
        _task('demo-task-23', '小组讨论记录整理', 'done', due=at(-3, 18, 0), remaining=45,
              notes='已同步到共享文档。', completed_at=at(-3, 19, 0)),
        _task('demo-task-24', '提交奖学金材料', 'todo', due=at(-1, 17, 0), remaining=30,
              notes='成绩单和证明材料已齐，等待提交。'),
        _task('demo-task-25', '提交竞赛报名表', 'todo', due=at(1, 10, 0), remaining=45,
              notes='需要指导教师签字后上传。'),
        _task('demo-task-26', '阅读《人月神话》第 3 章', 'todo', notes='图书馆借阅，计划周末读完。'),
    ]

    fixed = [
        _block('demo-fixed-calculus', 'fixed', '高等数学',
               at(weekday_offset(0), 8, 0), at(weekday_offset(0), 9, 40),
               repeat_weekly=True, notes='教室 A201'),
        _block('demo-fixed-datastructure', 'fixed', '数据结构',
               at(weekday_offset(0), 10, 0), at(weekday_offset(0), 11, 40),
               repeat_weekly=True, notes='实验楼 B305'),
        _block('demo-fixed-english', 'fixed', '大学英语',
               at(weekday_offset(1), 14, 0), at(weekday_offset(1), 15, 40),
               repeat_weekly=True, notes='语音室 C102'),
        _block('demo-fixed-operating-system', 'fixed', '操作系统',
               at(weekday_offset(3), 10, 0), at(weekday_offset(3), 11, 40),
               repeat_weekly=True, notes='教学楼 D401'),
        _block('demo-fixed-algorithm', 'fixed', '算法训练',
               at(weekday_offset(3), 19, 0), at(weekday_offset(3), 20, 30),
               repeat_weekly=True, notes='机房 E203'),
        _block('demo-fixed-club', 'fixed', '社团例会',
               at(weekday_offset(4), 18, 30), at(weekday_offset(4), 20, 0),
               repeat_weekly=True, notes='学生活动中心 302'),
        _block('demo-fixed-parttime', 'fixed', '图书馆兼职',
               at(weekday_offset(5), 9, 0), at(weekday_offset(5), 13, 0),
               repeat_weekly=True, notes='二楼服务台'),
    ]
    if today.weekday() not in (3, 4):
        fixed.append(_block('demo-fixed-meeting', 'fixed', '项目组会（临时）',
                            at(0, 19, 0), at(0, 20, 0),
                            notes='线上会议，讨论本周排程风险'))

    task_blocks = [
        _block('demo-block-conflict', 'task', '组会汇报材料',
               at(0, 19, 30), at(0, 20, 15), task_id='demo-task-06',
               notes='与今天的项目组会重叠，用于演示冲突提示'),
        _block('demo-block-report', 'task', '软件工程课设报告初稿',
               at(0, 20, 30), at(0, 22, 0), task_id='demo-task-01'),
        _block('demo-block-er', 'task', '数据库课程设计 ER 图',
               at(1, 20, 45), at(1, 21, 30), task_id='demo-task-02'),
        _block('demo-block-math', 'task', '高等数学第 12 章作业',
               at(1, 21, 30), at(1, 22, 0), task_id='demo-task-03'),
        _block('demo-block-datastructure', 'task', '数据结构实验报告',
               at(2, 20, 45), at(2, 21, 45), task_id='demo-task-05'),
        _block('demo-block-presentation', 'task', '准备英语课堂展示',
               at(2, 21, 45), at(2, 22, 30), task_id='demo-task-16'),
        _block('demo-block-backup', 'task', '备份数据库',
               at(0, 22, 15), at(0, 22, 30), task_id='demo-task-21'),
        _block('demo-block-done', 'task', '修复排程冲突 bug',
               at(-1, 19, 0), at(-1, 20, 0), task_id='demo-task-19'),
    ]

    availability = []
    for weekday in range(1, 6):
        availability.append(_window(f'demo-availability-{weekday}-1', weekday, '19:00', '22:30'))
    availability.extend([
        _window('demo-availability-6-1', 6, '14:00', '22:30'),
        _window('demo-availability-7-1', 7, '09:00', '12:00'),
        _window('demo-availability-7-2', 7, '14:00', '22:30'),
    ])

    reminders = [
        _reminder('demo-reminder-01', 'demo-task-01', 'deadline', 120,
                  at(3, 23, 59) - timedelta(minutes=120)),
        _reminder('demo-reminder-02', 'demo-task-02', 'deadline', 60,
                  at(2, 23, 0) - timedelta(minutes=60)),
        _reminder('demo-reminder-03', 'demo-task-05', 'block', 30,
                  at(2, 20, 45) - timedelta(minutes=30), block_id='demo-block-datastructure'),
        _reminder('demo-reminder-04', 'demo-task-16', 'block', 30,
                  at(2, 21, 45) - timedelta(minutes=30), block_id='demo-block-presentation'),
        _reminder('demo-reminder-05', 'demo-task-06', 'deadline', 60,
                  at(1, 14, 0) - timedelta(minutes=60)),
    ]

    return {'tasks': tasks, 'fixed': fixed, 'task_blocks': task_blocks,
            'availability': availability, 'reminders': reminders}


def _existing_business_data(db_path: Path) -> bool:
    if not db_path.exists():
        return False
    with sqlite3.connect(db_path) as connection:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'task' not in tables:
            return False
        task_count = connection.execute('SELECT COUNT(*) FROM task').fetchone()[0]
        setting_count = 0
        if 'settings' in tables:
            setting_count = connection.execute(
                "SELECT COUNT(*) FROM settings WHERE key != 'demo_seed'").fetchone()[0]
        return task_count > 0 or setting_count > 0


def seed_demo(data_dir: Path, *, backup: bool = False, force: bool = False) -> dict:
    """Replace the planner database with a complete, date-relative demo set.

    Existing business data is protected unless the caller explicitly asks for a
    backup or a forced overwrite. The returned paths are absolute.
    """
    data_dir = Path(data_dir).resolve()
    db_path = data_dir / 'planner-real.db'
    now = datetime.now(TZ).replace(microsecond=0)
    backup_path = None

    if _existing_business_data(db_path):
        if not (backup or force):
            raise ValueError('数据库已有业务数据。请加 --backup 备份后重置，或 --force 明确覆盖。')
        if backup:
            stamp = datetime.now(TZ).strftime('%Y%m%d-%H%M%S-%f')
            backup_path = data_dir / 'backups' / f'planner-real-before-seed-{stamp}.db'
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(db_path) as source, sqlite3.connect(backup_path) as target:
                source.backup(target)

    data = _build(now)
    store = Store(db_path)
    with store.transaction() as connection:
        for table in TABLES:
            connection.execute(f'DELETE FROM {table}')
        connection.execute('DELETE FROM settings')
        for task in data['tasks']:
            save(connection, 'task', task)
        for block in [*data['fixed'], *data['task_blocks']]:
            save(connection, 'calendar_block', block)
        for window in data['availability']:
            save(connection, 'availability', window)
        for reminder in data['reminders']:
            save(connection, 'reminder', reminder)
        set_setting(connection, 'demo_seed', {'version': 1, 'seeded_at': _iso(now)})

    status_counts = Counter(task['status'] for task in data['tasks'])
    return {
        'db_path': str(db_path),
        'backup_path': str(backup_path) if backup_path else None,
        'tasks': len(data['tasks']),
        'status_counts': dict(sorted(status_counts.items())),
        'fixed_blocks': len(data['fixed']),
        'task_blocks': len(data['task_blocks']),
        'availability': len(data['availability']),
        'reminders': len(data['reminders']),
    }
