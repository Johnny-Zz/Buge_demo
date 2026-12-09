from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from buge.app import create_app

NOW = '2026-11-12T16:30:00+08:00'


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path, clock=lambda: datetime.fromisoformat(NOW))) as c:
        yield c


def task(client, **fields):
    response = client.post('/api/planner/tasks', json={'title': '比赛材料', **fields})
    assert response.status_code == 200, response.text
    return response.json()


def state(client):
    response = client.get('/api/planner/state?date=2026-11-12')
    assert response.status_code == 200, response.text
    return response.json()


def window(client, start='19:30', end='20:30'):
    response = client.put('/api/planner/availability', json={'windows': [
        {'weekday': 4, 'start': start, 'end': end},
    ]})
    assert response.status_code == 200, response.text


def test_title_only_persists_and_blank_title_rejected(client):
    item = task(client, title='  写报告  ')
    assert item['title'] == '写报告'
    assert item['deadline_at'] is None
    assert state(client)['tasks'][0]['id'] == item['id']
    assert client.post('/api/planner/tasks', json={'title': '  '}).status_code == 422


def test_incomplete_information_never_fabricates_capacity(client):
    task(client, deadline_date='2026-11-13', remaining_min=90)
    data = state(client)
    assert data['capacities'] == []
    assert any(r['reason'] == 'incomplete' for r in data['risks'])
    assert not any(r.get('shortfall_min') for r in data['risks'])


def test_capacity_does_not_double_count_own_confirmed_block(client):
    window(client)
    item = task(client, deadline_at='2026-11-13T20:00:00+08:00', remaining_min=90)
    assert state(client)['capacities'][0]['shortfall_min'] == 30
    response = client.post('/api/planner/blocks', json={
        'kind': 'task', 'task_id': item['id'],
        'start_at': '2026-11-12T19:30:00+08:00', 'end_at': '2026-11-12T19:50:00+08:00',
    })
    assert response.status_code == 200, response.text
    result = state(client)
    assert result['capacities'][0]['shortfall_min'] == 30
    assert result['capacities'][0]['planned_min'] == 20
    assert result['tasks'][0]['remaining_min'] == 90
    assert result['tasks'][0]['deadline_at'] == item['deadline_at']


def test_multiple_tasks_cannot_reuse_shared_minutes(client):
    window(client)
    for duration in (45, 30):
        task(client, remaining_min=duration, deadline_at='2026-11-12T20:30:00+08:00')
    risks = state(client)['risks']
    shared = next(r for r in risks if r['reason'] == 'shared_capacity')
    assert shared['shortfall_min'] == 15


def test_conflict_reports_exact_overlap_and_endpoint_touch_is_allowed(client):
    window(client, '16:00', '21:00')
    fixed = client.post('/api/planner/blocks', json={
        'kind': 'fixed', 'title': '实验课',
        'start_at': '2026-11-12T17:00:00+08:00', 'end_at': '2026-11-12T18:00:00+08:00',
    })
    assert fixed.status_code == 200
    item = task(client)
    payload = {'kind': 'task', 'task_id': item['id'],
               'start_at': '2026-11-12T17:30:00+08:00', 'end_at': '2026-11-12T18:30:00+08:00'}
    response = client.post('/api/planner/blocks', json=payload)
    assert response.status_code == 409
    assert '17:30' in response.json()['detail'] and '18:00' in response.json()['detail']
    payload.update(start_at='2026-11-12T18:00:00+08:00', end_at='2026-11-12T18:30:00+08:00')
    assert client.post('/api/planner/blocks', json=payload).status_code == 200


def test_true_fixed_events_can_conflict_and_cannot_hide_existing_task(client):
    item = task(client)
    body = {'kind': 'task', 'task_id': item['id'], 'start_at': '2026-11-12T19:00:00+08:00',
            'end_at': '2026-11-12T20:00:00+08:00'}
    assert client.post('/api/planner/blocks', json=body).status_code == 200
    body.update(kind='fixed', task_id=None, title='临时活动')
    assert client.post('/api/planner/blocks', json=body).status_code == 200
    assert len(state(client)['blocks']) == 2
    assert any(r['reason'] == 'conflict' for r in state(client)['risks'])


def test_expired_block_does_not_complete_task_and_done_requires_action(client):
    item = task(client, deadline_at='2026-11-12T16:00:00+08:00')
    assert client.post('/api/planner/blocks', json={
        'kind': 'task', 'task_id': item['id'], 'start_at': '2026-11-12T14:00:00+08:00',
        'end_at': '2026-11-12T15:00:00+08:00',
    }).status_code == 200
    data = state(client)
    assert data['tasks'][0]['status'] == 'todo'
    assert any(r['reason'] == 'overdue' for r in data['risks'])
    updated = client.patch('/api/planner/tasks/'+item['id'], json={'status': 'done', 'revision': item['revision']})
    assert updated.status_code == 200
    assert updated.json()['completed_at'] == NOW
    assert state(client)['risks'] == []


def test_weekly_blocks_expand_across_midnight(client):
    assert client.post('/api/planner/blocks', json={
        'kind': 'fixed', 'title': '夜间课程', 'repeat_weekly': True,
        'start_at': '2026-11-05T23:30:00+08:00', 'end_at': '2026-11-06T00:30:00+08:00',
    }).status_code == 200
    blocks = state(client)['blocks']
    assert len(blocks) == 1
    assert blocks[0]['start_at'].startswith('2026-11-12T23:30')
    assert blocks[0]['end_at'].startswith('2026-11-13T00:30')


def test_stale_task_edit_rejected_and_risk_snooze_keeps_reason_visible(client):
    window(client)
    item = task(client, deadline_at='2026-11-13T20:00:00+08:00', remaining_min=90)
    url = '/api/planner/tasks/'+item['id']
    assert client.patch(url, json={'title': '新标题', 'revision': item['revision']}).status_code == 200
    assert client.patch(url, json={'title': '旧编辑', 'revision': item['revision']}).status_code == 409
    assert client.post('/api/planner/risk-preferences', json={
        'task_id': item['id'], 'reason': 'capacity', 'snooze_until': '2026-11-12T18:00:00+08:00',
    }).status_code == 200
    risk = next(r for r in state(client)['risks'] if r['reason'] == 'capacity')
    assert risk['snoozed'] is True


def test_default_uses_current_time_and_has_no_sample_data(tmp_path):
    from buge.models import TZ
    before = datetime.now(TZ)
    with TestClient(create_app(tmp_path)) as client:
        result = client.get('/api/planner/state').json()
    after = datetime.now(TZ)
    assert before <= datetime.fromisoformat(result['now']) <= after
    assert result['date'] == datetime.fromisoformat(result['now']).date().isoformat()
    assert result['tasks'] == result['blocks'] == result['availability'] == []
    assert not (tmp_path / 'planner-demo.db').exists()


def test_old_demo_cookie_uses_existing_personal_data_and_cannot_reset_it(tmp_path):
    from buge.database import Store, set_setting
    store = Store(tmp_path / 'planner-real.db')
    with store.transaction() as connection:
        set_setting(connection, 'email', 'saved@example.com')
        set_setting(connection, 'email_verified', True)
        set_setting(connection, 'email_enabled', True)
    with TestClient(create_app(tmp_path, clock=lambda: datetime.fromisoformat(NOW))) as client:
        item = task(client)
        client.cookies.set('buge_mode', 'demo')
        result = client.get('/api/planner/state').json()
        assert [t['id'] for t in result['tasks']] == [item['id']]
        assert result['settings']['email'] == 'saved@example.com'
        assert result['settings']['email_verified'] is True
        assert result['settings']['email_enabled'] is True
        assert client.post('/api/planner/demo/reset').status_code == 404
        assert client.post('/api/planner/mode', json={'demo_mode': True}).status_code == 404
        assert state(client)['tasks'][0]['id'] == item['id']


def test_clock_rollover_updates_today_but_preserves_explicit_date(tmp_path):
    current = datetime.fromisoformat('2026-11-15T23:59:59+08:00')
    with TestClient(create_app(tmp_path, clock=lambda: current)) as client:
        assert client.get('/api/planner/state').json()['date'] == '2026-11-15'
        current = datetime.fromisoformat('2026-11-16T00:00:01+08:00')
        result = client.get('/api/planner/state').json()
        assert result['date'] == '2026-11-16'
        assert result['now'] == current.isoformat()
        assert client.get('/api/planner/state?date=2026-11-10').json()['date'] == '2026-11-10'


def test_invalid_times_and_duration_rejected(client):
    assert client.post('/api/planner/tasks', json={'title': 'x', 'remaining_min': 0}).status_code == 422
    assert client.post('/api/planner/blocks', json={
        'kind': 'fixed', 'title': 'x', 'start_at': '2026-11-12T19:30:00',
        'end_at': '2026-11-12T18:30:00+08:00',
    }).status_code == 422


def test_all_task_blocks_remain_manageable_outside_visible_week(client):
    item = task(client)
    assert client.post('/api/planner/blocks', json={
        'kind': 'task', 'task_id': item['id'],
        'start_at': '2026-12-20T19:00:00+08:00', 'end_at': '2026-12-20T20:00:00+08:00',
    }).status_code == 200
    result = state(client)
    assert result['blocks'] == []
    assert len(result['all_task_blocks']) == 1


def test_restarted_application_keeps_saved_task_and_availability(tmp_path):
    for iteration in range(2):
        with TestClient(create_app(tmp_path, clock=lambda: datetime.fromisoformat(NOW))) as client:
            if iteration == 0:
                task(client, title='重启后仍存在')
                window(client)
            else:
                assert state(client)['tasks'][0]['title'] == '重启后仍存在'
                assert len(state(client)['availability']) == 1


def test_block_edit_uses_latest_conflict_check(client):
    item = task(client)
    payload = {'kind': 'task', 'task_id': item['id'], 'start_at': '2026-11-12T19:00:00+08:00',
               'end_at': '2026-11-12T20:00:00+08:00'}
    block = client.post('/api/planner/blocks', json=payload).json()
    client.post('/api/planner/blocks', json={**payload, 'kind': 'fixed', 'task_id': None, 'title': '新活动',
                                         'start_at': '2026-11-12T20:00:00+08:00', 'end_at': '2026-11-12T21:00:00+08:00'})
    response = client.patch('/api/planner/blocks/'+block['id'], json={
        'start_at': '2026-11-12T20:30:00+08:00', 'end_at': '2026-11-12T21:30:00+08:00', 'revision': block['revision'],
    })
    assert response.status_code == 409
    assert state(client)['all_task_blocks'][0]['start_at'] == block['start_at']


def test_basic_flow_does_not_call_external_network(client, monkeypatch):
    import socket
    def forbidden(*_args, **_kwargs):
        pytest.fail('基础流程调用了外部网络')
    monkeypatch.setattr(socket, 'create_connection', forbidden)
    item = task(client, notes='<script>alert(1)</script>')
    window(client)
    assert state(client)['tasks'][0]['notes'] == '<script>alert(1)</script>'
    assert client.patch('/api/planner/tasks/'+item['id'], json={'status': 'done'}).status_code == 200


def test_after_deadline_block_does_not_hide_near_deadline(client):
    window(client, '19:30', '20:00')
    item = task(client, deadline_at='2026-11-12T19:00:00+08:00', remaining_min=60)
    assert client.post('/api/planner/blocks', json={
        'kind': 'task', 'task_id': item['id'], 'start_at': '2026-11-12T19:30:00+08:00',
        'end_at': '2026-11-12T20:00:00+08:00',
    }).status_code == 200
    result = state(client)
    assert {'near_deadline', 'capacity'} <= {r['reason'] for r in result['risks']}
    assert result['capacities'][0]['planned_min'] == 0


@pytest.mark.parametrize('status', ['done', 'cancelled'])
def test_inactive_task_blocks_stay_visible_without_conflicts(client, status):
    item = task(client)
    payload = {'kind': 'task', 'task_id': item['id'], 'start_at': '2026-11-12T19:00:00+08:00',
               'end_at': '2026-11-12T20:00:00+08:00'}
    assert client.post('/api/planner/blocks', json=payload).status_code == 200
    assert client.post('/api/planner/blocks', json={**payload, 'kind': 'fixed', 'task_id': None,
                                                  'title': '活动'}).status_code == 200
    assert client.patch('/api/planner/tasks/'+item['id'], json={'status': status}).status_code == 200
    result = state(client)
    assert len(result['blocks']) == 2
    assert all(block['conflicts'] == [] for block in result['blocks'])
    assert result['risks'] == []


def test_distant_visible_week_keeps_free_slots_and_fixed_occupancy(client):
    window(client, '19:00', '20:00')
    assert client.post('/api/planner/blocks', json={
        'kind': 'fixed', 'title': '远期活动', 'start_at': '2028-01-06T19:00:00+08:00',
        'end_at': '2028-01-06T19:30:00+08:00',
    }).status_code == 200
    result = client.get('/api/planner/state?date=2028-01-06').json()
    assert result['free_slots'] == [{'start_at': '2028-01-06T19:30:00+08:00',
                                      'end_at': '2028-01-06T20:00:00+08:00', 'minutes': 30}]


def test_disjoint_conflict_scan_stops_before_overlap_work(monkeypatch):
    from datetime import timedelta
    from buge import planner
    now = datetime.fromisoformat(NOW)
    blocks = [{'id': str(i), 'title': '安排', 'conflicts': [],
               'start_at': (now+timedelta(hours=i)).isoformat(),
               'end_at': (now+timedelta(hours=i, minutes=30)).isoformat()} for i in range(2000)]
    def unexpected_overlap(*args):
        pytest.fail('Disjoint sorted blocks need no overlap calculation')
    monkeypatch.setattr(planner, 'overlap', unexpected_overlap)
    assert all(not b['conflicts'] for b in planner.annotate_conflicts(blocks))
