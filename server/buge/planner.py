"""Deterministic interval and capacity rules. No model or network calls."""
from datetime import datetime, time, timedelta
from uuid import uuid4

from .models import TZ


def identity():
    return uuid4().hex


def stamp(value):
    return datetime.fromisoformat(value).astimezone(TZ)


def merge(intervals):
    result = []
    for start, end in sorted(intervals):
        if start >= end:
            continue
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(result[-1][1], end))
        else:
            result.append((start, end))
    return result


def subtract(intervals, occupied):
    result = merge(intervals)
    for block_start, block_end in merge(occupied):
        remaining = []
        for start, end in result:
            if block_end <= start or block_start >= end:
                remaining.append((start, end))
            else:
                if start < block_start:
                    remaining.append((start, block_start))
                if block_end < end:
                    remaining.append((block_end, end))
        result = remaining
    return result


def overlap(first, second):
    start = max(stamp(first['start_at']), stamp(second['start_at']))
    end = min(stamp(first['end_at']), stamp(second['end_at']))
    return (start, end) if start < end else None


def clipped(intervals, start, end):
    return merge((max(a, start), min(b, end)) for a, b in intervals)


def minutes(intervals):
    return sum(int((b-a).total_seconds() // 60) for a, b in merge(intervals))


def expand_blocks(blocks, start, end):
    result = []
    for block in blocks:
        first, last = stamp(block['start_at']), stamp(block['end_at'])
        duration = last-first
        occurrence = first
        if block.get('repeat_weekly') and first < start:
            weeks = max(0, (start-first-duration).days // 7)
            occurrence = first + timedelta(weeks=weeks)
        while occurrence < end:
            finish = occurrence+duration
            if finish > start:
                current = {**block, 'source_id': block['id'], 'start_at': occurrence.isoformat(),
                           'end_at': finish.isoformat(), 'conflicts': []}
                if block.get('repeat_weekly'):
                    current['id'] = f"{block['id']}@{occurrence.date()}"
                result.append(current)
            if not block.get('repeat_weekly'):
                break
            occurrence += timedelta(days=7)
    return sorted(result, key=lambda block: block['start_at'])


def availability_intervals(windows, start, end):
    result = []
    day = start.date()
    by_day = {weekday: [w for w in windows if w['weekday'] == weekday] for weekday in range(1, 8)}
    while day <= end.date():
        for window in by_day[day.isoweekday()]:
            a = datetime.combine(day, time.fromisoformat(window['start']), TZ)
            b = datetime.combine(day, time.fromisoformat(window['end']), TZ)
            result.append((max(a, start), min(b, end)))
        day += timedelta(days=1)
    return merge(result)


def intervals_of(blocks):
    return [(stamp(b['start_at']), stamp(b['end_at'])) for b in blocks]


def annotate_conflicts(blocks):
    ordered = sorted(blocks, key=lambda block: stamp(block['start_at']))
    for index, block in enumerate(ordered):
        block_end = stamp(block['end_at'])
        for other_index in range(index+1, len(ordered)):
            other = ordered[other_index]
            if stamp(other['start_at']) >= block_end:
                break
            intersection = overlap(block, other)
            if intersection:
                for first, second in ((block, other), (other, block)):
                    first['conflicts'].append({'id': second['id'], 'title': second['title'],
                                               'start_at': intersection[0].isoformat(),
                                               'end_at': intersection[1].isoformat()})
    return blocks


def analyze(tasks, raw_blocks, windows, now, view_start, view_end, preferences):
    active = {t['id']: t for t in tasks if t['status'] in ('todo', 'doing')}
    deadlines = [stamp(t['deadline_at']) for t in active.values() if t.get('deadline_at')]
    # Bound materialized weekly recurrences. Distant deadlines receive an explicit
    # incomplete assessment instead of an invented deficit or an unbounded loop.
    limit = now + timedelta(days=366)
    horizon = min(max([view_end, now+timedelta(days=7), *deadlines]), limit)
    relevant = [b for b in raw_blocks if b['kind'] == 'fixed' or b.get('task_id') in active]
    future = annotate_conflicts(expand_blocks(relevant, now, horizon))
    visible = expand_blocks(raw_blocks, view_start, view_end)
    visible_active = [b for b in visible if b['kind'] == 'fixed' or b.get('task_id') in active]
    annotate_conflicts(visible_active)
    available = availability_intervals(windows, now, horizon)
    free = subtract(available, intervals_of(future))
    capacities, risks = [], []

    def risk(task_id, reason, title, detail, **extra):
        preference = preferences.get(f'{task_id}:{reason}', {})
        until = preference.get('snooze_until')
        risks.append({'id': f'{task_id}:{reason}', 'task_id': task_id if task_id != 'shared' else None,
                      'reason': reason, 'title': title, 'detail': detail,
                      'snoozed': bool(until and stamp(until) > now),
                      'disabled': preference.get('disabled', False), **extra})

    raw_by_task = {}
    for block in raw_blocks:
        raw_by_task.setdefault(block.get('task_id'), []).append(block)
    usable_by_task = {}
    for block in future:
        if not block['conflicts']:
            usable_by_task.setdefault(block.get('task_id'), []).append(block)

    known = []
    for task_id, task in active.items():
        deadline = stamp(task['deadline_at']) if task.get('deadline_at') else None
        own_raw = raw_by_task.get(task_id, [])
        own = usable_by_task.get(task_id, [])
        if deadline and deadline <= now:
            risk(task_id, 'overdue', '截止已过，核对处理进度', '可以确认完成、修正已变更的截止，或取消这项任务。')
            continue
        if own_raw and any(stamp(b['end_at']) <= now for b in own_raw):
            risk(task_id, 'check_completion', '计划时段已过，进度待核对', '请确认是否完成，或更新剩余时长后继续安排。')
        usable_own = clipped(intervals_of(own), now, deadline) if deadline else []
        if deadline and deadline-now <= timedelta(hours=48) and not usable_own:
            risk(task_id, 'near_deadline', '临近截止，尚未安排', '距离明确截止不足 48 小时，请选择执行时间或核对任务状态。')
        if not deadline or task.get('remaining_min') is None or not windows or deadline > limit:
            missing = []
            if not deadline:
                missing.append('具体截止时刻')
            if task.get('remaining_min') is None:
                missing.append('预计剩余时长')
            if not windows:
                missing.append('可用时间')
            if deadline and deadline > limit:
                missing.append('一年内的评估范围')
            risk(task_id, 'incomplete', '补充信息后可评估时间缺口', '请核对'+'、'.join(missing)+'；当前不计算具体时间缺口。')
            continue
        planned = minutes(clipped(intervals_of(own), now, deadline))
        capacity = minutes(merge([*clipped(free, now, deadline), *clipped(intervals_of(own), now, deadline)]))
        shortfall = max(0, task['remaining_min']-capacity)
        capacities.append({'task_id': task_id, 'available_min': capacity, 'planned_min': planned,
                           'shortfall_min': shortfall})
        known.append((deadline, task, planned))
        if shortfall:
            risk(task_id, 'capacity', f'至少还差 {shortfall} 分钟',
                 f"按已记录的安排，还需 {task['remaining_min']} 分钟，截止前可覆盖 {capacity} 分钟，"
                 f'其中已安排 {planned} 分钟。可补充空档、调整安排或修正剩余时长。', shortfall_min=shortfall)

    # Reserve each confirmed block once, then allocate the remaining shared free
    # minutes in earliest-deadline order. Allocation is an assessment, not a write.
    remaining_free = list(free)
    cumulative_shortfall = 0
    competing_ids = []
    for deadline, task, planned in sorted(known, key=lambda entry: (entry[0], entry[1]['id'])):
        demand = max(0, task['remaining_min']-planned)
        competing_ids.append(task['id'])
        used = []
        for start, end in clipped(remaining_free, now, deadline):
            allocation = min(demand, int((end-start).total_seconds()//60))
            if allocation:
                used.append((start, start+timedelta(minutes=allocation)))
                demand -= allocation
        remaining_free = subtract(remaining_free, used)
        cumulative_shortfall += demand
    if len(competing_ids) > 1 and cumulative_shortfall:
        risk('shared', 'shared_capacity', f'多项任务合计至少差 {cumulative_shortfall} 分钟',
             '这些任务共享同一批已知空档。按截止顺序分配后仍有缺口，请补充可用时间或调整工作量。',
             shortfall_min=cumulative_shortfall, task_ids=competing_ids)

    conflicted = {}
    for block in [*visible, *future]:
        if block['conflicts']:
            key = block.get('task_id') or 'shared'
            conflicted.setdefault(key, block)
    for task_id, block in conflicted.items():
        conflict = block['conflicts'][0]
        a, b = stamp(conflict['start_at']), stamp(conflict['end_at'])
        risk(task_id, 'conflict', '已有安排存在时间重叠',
             f"{block['title']} 与 {conflict['title']} 在 {a:%m月%d日 %H:%M}–{b:%H:%M} 重叠，请核对后调整。")
    visible_free = subtract(availability_intervals(windows, max(now, view_start), view_end),
                            intervals_of(visible_active))
    slots = [{'start_at': a.isoformat(), 'end_at': b.isoformat(), 'minutes': int((b-a).total_seconds()//60)}
             for a, b in visible_free]
    return {'blocks': visible, 'risks': risks, 'capacities': capacities, 'free_slots': slots}

