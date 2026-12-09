from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from fastapi.testclient import TestClient

from buge.app import create_app


def batch(*items):
    return {'request_id': str(uuid4()), 'items': list(items)}


def scheduled(title='写报告', **fields):
    return {'title': title, 'destination': 'task_schedule',
            'start_at': '2026-12-09T19:00:00+08:00',
            'end_at': '2026-12-09T20:00:00+08:00', **fields}


def test_import_creates_tasks_and_fixed_events_atomically_and_survives_restart(tmp_path):
    payload = batch({'title': '买笔记本', 'destination': 'inbox'}, scheduled(),
                    scheduled('项目会议', destination='fixed', repeat_weekly=True, notes='地点 A301',
                              start_at='2026-12-09T14:00:00+08:00', end_at='2026-12-09T15:00:00+08:00'))
    for iteration in range(2):
        with TestClient(create_app(tmp_path)) as client:
            response = client.post('/api/planner/imports', json=payload)
            assert response.status_code == 200, response.text
            assert len(response.json()['tasks']) == len(response.json()['blocks']) == 2
            state = client.get('/api/planner/state').json()
            assert len(state['tasks']) == 2
            assert len(state['all_task_blocks']) == len(state['fixed_rules']) == 1
            assert state['fixed_rules'][0]['notes'] == '地点 A301'


def test_import_conflict_rolls_back_every_item_and_can_be_corrected(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        payload = batch({'title': '不可部分保存', 'destination': 'inbox'}, scheduled(), scheduled('冲突任务'))
        assert client.post('/api/planner/imports', json=payload).status_code == 409
        assert client.get('/api/planner/state').json()['tasks'] == []
        payload['items'].pop()
        assert client.post('/api/planner/imports', json=payload).status_code == 200


def test_later_fixed_event_cannot_hide_conflict_with_imported_task(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        response = client.post('/api/planner/imports', json=batch(scheduled(), scheduled('课程', destination='fixed')))
        assert response.status_code == 409
        state = client.get('/api/planner/state').json()
        assert state['tasks'] == state['fixed_rules'] == []


def test_retry_is_idempotent_and_different_payload_cannot_reuse_saved_batch(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        payload = batch({'title': '只保存一次', 'destination': 'inbox'})
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(lambda _: client.post('/api/planner/imports', json=payload), range(3)))
        assert all(response.status_code == 200 for response in results)
        assert len({response.json()['tasks'][0]['id'] for response in results}) == 1
        payload['items'][0]['title'] = '网络重试后编辑'
        assert client.post('/api/planner/imports', json=payload).status_code == 409
        assert len(client.get('/api/planner/state').json()['tasks']) == 1


def test_import_rejects_missing_times_invalid_repeat_and_deadline_mismatch(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        invalid = [
            {'title': '无时间', 'destination': 'fixed'},
            scheduled(repeat_weekly=True),
            scheduled(destination='inbox'),
            scheduled(deadline_date='2026-12-10', deadline_at='2026-12-09T21:00:00+08:00'),
        ]
        for item in invalid:
            assert client.post('/api/planner/imports', json=batch(item)).status_code == 422
        assert client.get('/api/planner/state').json()['tasks'] == []


def test_older_fixed_blocks_without_notes_can_still_be_edited(tmp_path):
    from buge.database import Store, save
    with Store(tmp_path/'planner-real.db').transaction() as connection:
        save(connection, 'calendar_block', {'id':'old', 'kind':'fixed','title':'旧课程',
             'task_id':None, 'start_at':'2026-12-09T10:00:00+08:00',
             'end_at':'2026-12-09T11:00:00+08:00','repeat_weekly':False,'revision':1})
    with TestClient(create_app(tmp_path)) as client:
        response=client.patch('/api/planner/blocks/old',json={'title':'更新旧课程','revision':1})
        assert response.status_code == 200, response.text
        assert response.json()['notes'] == ''
