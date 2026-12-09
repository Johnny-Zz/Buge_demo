import os
import hashlib
import json
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from .database import Store, delete, get, rows, save, setting, set_setting
from .models import (TZ, AvailabilityInput, BlockInput, BlockPatch, EmailInput,
                     ImportBatch, ReminderInput, RiskPreference, SettingsPatch, TaskInput, TaskPatch, VerifyInput)
from .planner import analyze, expand_blocks, identity, overlap, stamp
from .reminders import (Mailer, cancel_for_task, public_settings, request_verification,
                        reschedule, target_time, verify_email)

PREFIX = '/api/planner'


def require(connection, table, record_id):
    record = get(connection, table, record_id)
    if record is None:
        raise HTTPException(404, '记录不存在，请刷新后重试。')
    return record


def check_revision(record, revision):
    if revision is not None and revision != record['revision']:
        raise HTTPException(409, '记录已经更新，请刷新后重新确认。')


def task_record(body: TaskInput):
    return {'id': identity(), **body.model_dump(mode='json', include=set(TaskInput.model_fields)),
            'status': 'todo', 'revision': 1, 'started_at': None, 'completed_at': None}


def validate(model, payload):
    try:
        return model.model_validate(payload).model_dump(mode='json')
    except ValidationError as error:
        raise HTTPException(422, '；'.join(e['msg'] for e in error.errors())) from error


def check_conflicts(connection, block, excluded_id=None):
    if block['kind'] == 'fixed':
        return
    tasks = {t['id']: t for t in rows(connection, 'task')}
    task = require(connection, 'task', block['task_id'])
    if task['status'] in ('done', 'cancelled'):
        raise HTTPException(409, '任务已完成或取消，请先更新执行状态。')
    others = [b for b in rows(connection, 'calendar_block') if b['id'] != excluded_id
              and (b['kind'] == 'fixed' or tasks.get(b['task_id'], {}).get('status') in ('todo', 'doing'))]
    for other in expand_blocks(others, stamp(block['start_at']), stamp(block['end_at'])):
        intersection = overlap(block, other)
        if intersection:
            start, end = intersection
            raise HTTPException(409, f"与「{other['title']}」冲突，重叠 {start:%m月%d日 %H:%M}–{end:%H:%M}。请选择其他时段。")


def create_app(data_dir=None, clock=None, mailer=None):
    directory = Path(data_dir or os.environ.get('BUGE_DATA_DIR', Path(__file__).parent.parent/'data'))
    # Keep the existing personal database, including verified email settings.
    # Historical demo cookies and files never select or overwrite personal data.
    store = Store(directory/'planner-real.db')
    mail = mailer or Mailer()
    app = FastAPI(title='不鸽 Buge 时间规划服务', version='1.0.0')

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request, error):
        return JSONResponse(status_code=422, content={'detail': '；'.join(e['msg'] for e in error.errors())})

    def now_for(request):
        return (clock() if clock else datetime.now(TZ)).astimezone(TZ)

    @contextmanager
    def transaction(request, write=True):
        with store.transaction(write) as connection:
            yield connection

    @app.get(PREFIX+'/health')
    def health():
        return {'ok': True, 'version': '1.0.0'}

    @app.get(PREFIX+'/state')
    def state(request: Request, date: date | None = None):
        now = now_for(request)
        selected = date or now.date()
        start = datetime.combine(selected-timedelta(days=selected.weekday()), time.min, TZ)
        end = start+timedelta(days=7)
        with transaction(request, False) as connection:
            tasks = rows(connection, 'task')
            blocks = rows(connection, 'calendar_block')
            windows = rows(connection, 'availability')
            preferences = {p['id']: p for p in rows(connection, 'risk_preference')}
            result = analyze(tasks, blocks, windows, now, start, end, preferences)
            return {'now': now.isoformat(), 'date': selected.isoformat(),
                    'tasks': tasks, 'all_task_blocks': [b for b in blocks if b['kind'] == 'task'],
                    'fixed_rules': [b for b in blocks if b['kind'] == 'fixed'],
                    'availability': windows, 'reminders': rows(connection, 'reminder'),
                    'settings': public_settings(connection, mail), **result}

    @app.post(PREFIX+'/tasks')
    def create_task(body: TaskInput, request: Request):
        with transaction(request) as connection:
            return save(connection, 'task', task_record(body))

    @app.post(PREFIX+'/imports')
    def import_items(body: ImportBatch, request: Request):
        payload = json.dumps(body.model_dump(mode='json')['items'], sort_keys=True, ensure_ascii=False)
        fingerprint = hashlib.sha256(payload.encode()).hexdigest()
        receipt_key = f'import:{body.request_id}'
        with transaction(request) as connection:
            receipt = setting(connection, receipt_key)
            if receipt:
                if receipt['fingerprint'] != fingerprint:
                    raise HTTPException(409, '这一批内容已经保存。请刷新任务列表核对，重新识别后可创建新的批次。')
                return receipt['result']
            created_tasks, created_blocks = [], []
            for item in body.items:
                task = None
                if item.destination != 'fixed':
                    task = save(connection, 'task', task_record(item))
                    created_tasks.append(task)
                if item.destination != 'inbox':
                    block = {'id': identity(), 'kind': 'task' if task else 'fixed',
                             'title': item.title, 'notes': item.notes, 'task_id': task['id'] if task else None,
                             'start_at': item.start_at.isoformat(), 'end_at': item.end_at.isoformat(),
                             'repeat_weekly': item.repeat_weekly, 'revision': 1}
                    check_conflicts(connection, block)
                    created_blocks.append(save(connection, 'calendar_block', block))
            # A later fixed event must also be checked against earlier task slots in this batch.
            for block in created_blocks:
                if block['kind'] == 'task':
                    check_conflicts(connection, block, block['id'])
            result = {'tasks': created_tasks, 'blocks': created_blocks}
            set_setting(connection, receipt_key, {'fingerprint': fingerprint, 'result': result})
            return result

    @app.patch(PREFIX+'/tasks/{task_id}')
    def update_task(task_id: str, body: TaskPatch, request: Request):
        updates = body.model_dump(mode='json', exclude_unset=True)
        with transaction(request) as connection:
            task = require(connection, 'task', task_id)
            check_revision(task, updates.pop('revision', None))
            old_deadline = task['deadline_at']
            old_status = task['status']
            if updates.get('deadline_at'):
                updates['deadline_date'] = stamp(updates['deadline_at']).date().isoformat()
            merged = {**task, **updates}
            fields = {key: merged[key] for key in TaskInput.model_fields}
            merged.update(validate(TaskInput, fields))
            if merged['status'] is None:
                raise HTTPException(422, '请选择有效的执行状态。')
            if merged['status'] != old_status:
                if merged['status'] == 'doing':
                    merged['started_at'] = now_for(request).isoformat()
                if merged['status'] == 'done':
                    merged['completed_at'] = now_for(request).isoformat()
                else:
                    merged['completed_at'] = None
                if merged['status'] == 'todo':
                    merged['started_at'] = None
            merged['revision'] += 1
            save(connection, 'task', merged)
            if merged['title'] != task['title']:
                for block in rows(connection, 'calendar_block'):
                    if block.get('task_id') == task_id:
                        block['title'] = merged['title']
                        save(connection, 'calendar_block', block)
            if merged['status'] in ('done', 'cancelled'):
                cancel_for_task(connection, task_id)
            elif old_deadline != merged['deadline_at']:
                reschedule(connection, task_id, now_for(request), target='deadline')
            return merged

    @app.post(PREFIX+'/blocks')
    def create_block(body: BlockInput, request: Request):
        with transaction(request) as connection:
            record = {'id': identity(), **body.model_dump(mode='json'), 'revision': 1}
            if record['kind'] == 'task':
                record['title'] = require(connection, 'task', record['task_id'])['title']
            check_conflicts(connection, record)
            return save(connection, 'calendar_block', record)

    @app.patch(PREFIX+'/blocks/{block_id}')
    def update_block(block_id: str, body: BlockPatch, request: Request):
        updates = body.model_dump(mode='json', exclude_unset=True)
        with transaction(request) as connection:
            block = require(connection, 'calendar_block', block_id)
            check_revision(block, updates.pop('revision', None))
            merged = {**block, **updates}
            merged.update(validate(BlockInput, {key: merged.get(key, field.default)
                                                for key, field in BlockInput.model_fields.items()}))
            check_conflicts(connection, merged, block_id)
            merged['revision'] += 1
            save(connection, 'calendar_block', merged)
            if block['task_id'] and stamp(block['start_at']) != stamp(merged['start_at']):
                reschedule(connection, block['task_id'], now_for(request), target='block', block_id=block_id)
            return merged

    @app.delete(PREFIX+'/blocks/{block_id}')
    def delete_block(block_id: str, request: Request):
        with transaction(request) as connection:
            block = require(connection, 'calendar_block', block_id)
            delete(connection, 'calendar_block', block_id)
            if block['task_id']:
                reschedule(connection, block['task_id'], now_for(request), target='block', block_id=block_id)
        return {'ok': True}

    @app.put(PREFIX+'/availability')
    def set_availability(body: AvailabilityInput, request: Request):
        with transaction(request) as connection:
            connection.execute('DELETE FROM availability')
            for window in body.windows:
                save(connection, 'availability', {**window.model_dump(mode='json'), 'id': identity()})
        return {'ok': True}

    @app.post(PREFIX+'/risk-preferences')
    def risk_preference(body: RiskPreference, request: Request):
        with transaction(request) as connection:
            if body.task_id != 'shared':
                require(connection, 'task', body.task_id)
            save(connection, 'risk_preference', {'id': f'{body.task_id}:{body.reason}', **body.model_dump(mode='json')})
        return {'ok': True}

    @app.post(PREFIX+'/reminders')
    def create_reminder(body: ReminderInput, request: Request):
        with transaction(request) as connection:
            require(connection, 'task', body.task_id)
            now = now_for(request)
            record = {**body.model_dump(mode='json', exclude={'send_now'}), 'id': identity(), 'generation': 1,
                      'status': 'pending', 'error': None, 'sent_at': None}
            if body.target == 'deadline' and body.block_id:
                raise HTTPException(422, '截止提醒无需选择执行块。')
            target = target_time(connection, record)
            if not target:
                raise HTTPException(422, '请先设置有效的明确截止或选择本任务的执行块。')
            if target <= now:
                raise HTTPException(409, '目标时间已过，请先更新任务时间。')
            due = target-timedelta(minutes=body.lead_min)
            if due < now and not body.send_now:
                raise HTTPException(409, '提前提醒时点已过，可以选择立即提醒或减少提前分钟数。')
            record['due_at'] = max(now, due).isoformat()
            for old in rows(connection, 'reminder'):
                if (old['task_id'], old['target'], old.get('block_id')) == (body.task_id, body.target, body.block_id):
                    record.update(id=old['id'], generation=old['generation']+1)
                    break
            return save(connection, 'reminder', record)

    @app.delete(PREFIX+'/reminders/{reminder_id}')
    def cancel_reminder(reminder_id: str, request: Request):
        with transaction(request) as connection:
            record = require(connection, 'reminder', reminder_id)
            record.update(status='cancelled', generation=record['generation']+1)
            save(connection, 'reminder', record)
        return {'ok': True}

    @app.patch(PREFIX+'/settings')
    def change_settings(body: SettingsPatch, request: Request):
        with transaction(request) as connection:
            if body.email_enabled and (not setting(connection, 'email_verified', False) or not mail.configured):
                raise HTTPException(409, '请先配置邮件通道并验证收件邮箱。')
            set_setting(connection, 'email_enabled', body.email_enabled)
            return public_settings(connection, mail)

    @app.post(PREFIX+'/email/request-verification')
    def request_email_code(body: EmailInput, request: Request):
        with transaction(request) as connection:
            try:
                request_verification(connection, body.email, now_for(request), mail)
            except ValueError as error:
                raise HTTPException(409, str(error)) from error
            except Exception as error:
                raise HTTPException(502, '邮件通道发送失败，请检查 SMTP 配置后重试。') from error
        return {'ok': True}

    @app.post(PREFIX+'/email/verify')
    def check_email_code(body: VerifyInput, request: Request):
        with transaction(request) as connection:
            success = verify_email(connection, body.code, now_for(request))
        if not success:
            raise HTTPException(422, '验证码无效或已过期，请重新核对。')
        return {'ok': True}

    return app
