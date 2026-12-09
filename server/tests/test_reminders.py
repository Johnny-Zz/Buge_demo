from datetime import datetime, timedelta
import sqlite3

import pytest
from fastapi.testclient import TestClient

from buge.app import create_app
from buge.database import Store, rows
from buge.reminders import process_due

NOW = datetime.fromisoformat('2026-11-12T16:30:00+08:00')


class Mailbox:
    configured = True

    def __init__(self):
        self.messages = []

    def send(self, recipient, subject, body, message_id):
        self.messages.append((recipient, subject, body, message_id))


@pytest.fixture
def environment(tmp_path):
    clock = [NOW]
    mailbox = Mailbox()
    app = create_app(tmp_path, clock=lambda: clock[0], mailer=mailbox)
    with TestClient(app) as client:
        yield client, mailbox, clock, tmp_path


def verify(client, mailbox):
    assert client.post('/api/planner/email/request-verification', json={'email': 'student@example.test'}).status_code == 200
    code = mailbox.messages[-1][2].split('验证码：')[1][:6]
    assert client.post('/api/planner/email/verify', json={'code': code}).status_code == 200
    assert client.patch('/api/planner/settings', json={'email_enabled': True}).status_code == 200


def make_task(client):
    return client.post('/api/planner/tasks', json={'title': '交材料', 'deadline_at': (NOW+timedelta(minutes=10)).isoformat()}).json()


def test_due_reminder_delivered_without_browser_and_sent_once(environment):
    client, mailbox, clock, directory = environment
    verify(client, mailbox)
    item = make_task(client)
    response = client.post('/api/planner/reminders', json={'task_id': item['id'], 'target': 'deadline', 'lead_min': 5})
    assert response.status_code == 200, response.text
    clock[0] += timedelta(minutes=6)
    process_due(Store(directory/'planner-real.db'), clock[0], mailbox)
    process_due(Store(directory/'planner-real.db'), clock[0], mailbox)
    assert len(mailbox.messages) == 2
    reminders = client.get('/api/planner/state').json()['reminders']
    assert reminders[0]['status'] == 'sent'
    assert reminders[0]['sent_at'] == clock[0].isoformat()


def test_reschedule_and_complete_invalidate_old_reminder(environment):
    client, mailbox, clock, directory = environment
    verify(client, mailbox)
    item = make_task(client)
    result = client.post('/api/planner/reminders', json={'task_id': item['id'], 'target': 'deadline', 'lead_min': 5})
    assert result.status_code == 200
    assert client.patch('/api/planner/tasks/'+item['id'], json={
        'deadline_at': (NOW+timedelta(minutes=30)).isoformat(), 'revision': item['revision'],
    }).status_code == 200
    clock[0] += timedelta(minutes=6)
    process_due(Store(directory/'planner-real.db'), clock[0], mailbox)
    assert len(mailbox.messages) == 1
    assert client.patch('/api/planner/tasks/'+item['id'], json={'status': 'done'}).status_code == 200
    clock[0] += timedelta(hours=1)
    process_due(Store(directory/'planner-real.db'), clock[0], mailbox)
    assert len(mailbox.messages) == 1
    assert client.get('/api/planner/state').json()['reminders'][0]['status'] == 'cancelled'


def test_email_requires_verification_and_wrong_code_cannot_enable(environment):
    client, mailbox, _, _ = environment
    assert client.patch('/api/planner/settings', json={'email_enabled': True}).status_code == 409
    assert client.post('/api/planner/email/verify', json={'code': '000000'}).status_code == 422
    response = client.post('/api/planner/email/request-verification', json={'email': 'student@example.test'})
    assert response.status_code == 200
    assert 'code' not in response.json()
    assert client.patch('/api/planner/settings', json={'email_enabled': True}).status_code == 409


def test_past_reminder_time_requires_explicit_send_now(environment):
    client, mailbox, _, _ = environment
    verify(client, mailbox)
    item = make_task(client)
    body = {'task_id': item['id'], 'target': 'deadline', 'lead_min': 15}
    assert client.post('/api/planner/reminders', json=body).status_code == 409
    assert client.post('/api/planner/reminders', json={**body, 'send_now': True}).status_code == 200


def test_backup_restores_and_stale_reminders_do_not_send(environment, tmp_path):
    client, mailbox, clock, directory = environment
    verify(client, mailbox)
    item = make_task(client)
    assert client.post('/api/planner/reminders', json={'task_id': item['id'], 'target': 'deadline', 'lead_min': 5}).status_code == 200
    with sqlite3.connect(directory/'planner-real.db') as source, sqlite3.connect(tmp_path/'snapshot.db') as target:
        source.backup(target)
    clock[0] += timedelta(days=1)
    process_due(Store(tmp_path/'snapshot.db'), clock[0], mailbox)
    assert len(mailbox.messages) == 1
    with Store(tmp_path/'snapshot.db').transaction(False) as connection:
        assert len(rows(connection, 'task')) == 1
        assert rows(connection, 'reminder')[0]['status'] == 'cancelled'


@pytest.mark.parametrize('updates', [{}, {'title': '更新标题'}, {'end_at': '2026-11-12T17:00:00+08:00'}])
def test_block_nonstart_edits_do_not_rearm_sent_reminder(environment, updates):
    client, mailbox, clock, directory = environment
    verify(client, mailbox)
    item = make_task(client)
    block = client.post('/api/planner/blocks', json={
        'kind': 'task', 'task_id': item['id'], 'start_at': (NOW+timedelta(minutes=10)).isoformat(),
        'end_at': (NOW+timedelta(minutes=20)).isoformat(),
    }).json()
    reminder = client.post('/api/planner/reminders', json={
        'task_id': item['id'], 'target': 'block', 'block_id': block['id'], 'lead_min': 5,
    }).json()
    clock[0] += timedelta(minutes=6)
    process_due(Store(directory/'planner-real.db'), clock[0], mailbox)
    assert client.patch('/api/planner/blocks/'+block['id'], json=updates).status_code == 200
    process_due(Store(directory/'planner-real.db'), clock[0], mailbox)
    saved = client.get('/api/planner/state').json()['reminders'][0]
    assert saved['status'] == 'sent'
    assert saved['generation'] == reminder['generation']
    assert len(mailbox.messages) == 2


def test_reschedule_past_lead_requires_new_explicit_choice(environment):
    client, mailbox, clock, directory = environment
    verify(client, mailbox)
    item = make_task(client)
    assert client.post('/api/planner/reminders', json={
        'task_id': item['id'], 'target': 'deadline', 'lead_min': 5,
    }).status_code == 200
    assert client.patch('/api/planner/tasks/'+item['id'], json={
        'deadline_at': (NOW+timedelta(minutes=3)).isoformat(),
    }).status_code == 200
    process_due(Store(directory/'planner-real.db'), clock[0], mailbox)
    reminder = client.get('/api/planner/state').json()['reminders'][0]
    assert reminder['status'] == 'failed'
    assert '立即提醒' in reminder['error']
    assert len(mailbox.messages) == 1
    assert client.post('/api/planner/reminders', json={
        'task_id': item['id'], 'target': 'deadline', 'lead_min': 5, 'send_now': True,
    }).status_code == 200
    process_due(Store(directory/'planner-real.db'), clock[0], mailbox)
    assert len(mailbox.messages) == 2


@pytest.mark.parametrize('delay_seconds', [0, 5, 60])
def test_zero_lead_reminder_delivers_at_target_with_bounded_poll_lateness(environment, delay_seconds):
    client, mailbox, clock, directory = environment
    verify(client, mailbox)
    item = make_task(client)
    assert client.post('/api/planner/reminders', json={
        'task_id': item['id'], 'target': 'deadline', 'lead_min': 0,
    }).status_code == 200
    clock[0] = NOW+timedelta(minutes=10, seconds=delay_seconds)
    process_due(Store(directory/'planner-real.db'), clock[0], mailbox)
    process_due(Store(directory/'planner-real.db'), clock[0], mailbox)
    assert len(mailbox.messages) == 2
    assert client.get('/api/planner/state').json()['reminders'][0]['status'] == 'sent'


def test_zero_lead_reminder_stops_after_poll_lateness_window(environment):
    client, mailbox, clock, directory = environment
    verify(client, mailbox)
    item = make_task(client)
    assert client.post('/api/planner/reminders', json={
        'task_id': item['id'], 'target': 'deadline', 'lead_min': 0,
    }).status_code == 200
    clock[0] = NOW+timedelta(minutes=11, seconds=1)
    process_due(Store(directory/'planner-real.db'), clock[0], mailbox)
    assert len(mailbox.messages) == 1
    assert client.get('/api/planner/state').json()['reminders'][0]['status'] == 'cancelled'


@pytest.mark.parametrize('change', ['done', 'cancelled', 'deadline', 'cancel_reminder'])
def test_zero_lead_reminder_revalidates_changed_or_cancelled_target(environment, change):
    client, mailbox, clock, directory = environment
    verify(client, mailbox)
    item = make_task(client)
    reminder = client.post('/api/planner/reminders', json={
        'task_id': item['id'], 'target': 'deadline', 'lead_min': 0,
    }).json()
    if change == 'cancel_reminder':
        assert client.delete('/api/planner/reminders/'+reminder['id']).status_code == 200
    else:
        updates = {'deadline_at': (NOW+timedelta(minutes=30)).isoformat()} if change == 'deadline' else {'status': change}
        assert client.patch('/api/planner/tasks/'+item['id'], json=updates).status_code == 200
    clock[0] = NOW+timedelta(minutes=10, seconds=5)
    process_due(Store(directory/'planner-real.db'), clock[0], mailbox)
    assert len(mailbox.messages) == 1


def test_authenticated_smtp_requires_password_before_reporting_ready(monkeypatch):
    from buge.reminders import Mailer
    monkeypatch.setenv('BUGE_SMTP_HOST', 'smtp.qq.com')
    monkeypatch.setenv('BUGE_SMTP_FROM', 'sender@example.test')
    monkeypatch.setenv('BUGE_SMTP_USER', 'sender@example.test')
    monkeypatch.setenv('BUGE_SMTP_PASSWORD', '')
    assert Mailer().configured is False
    monkeypatch.setenv('BUGE_SMTP_PASSWORD', 'test-only-smtp-password')
    assert Mailer().configured is True
    monkeypatch.delenv('BUGE_SMTP_USER')
    monkeypatch.delenv('BUGE_SMTP_PASSWORD')
    assert Mailer().configured is True
