from fastapi.testclient import TestClient

from buge.app import create_app
from buge.demo_data import seed_demo


def test_demo_seed_covers_tasks_schedule_risks_and_reminders(tmp_path):
    result = seed_demo(tmp_path)
    assert result['tasks'] >= 20
    assert result['fixed_blocks'] >= 5
    assert result['task_blocks'] >= 5
    assert result['availability'] >= 5
    assert result['reminders'] >= 3
    assert result['status_counts']['todo'] > 0
    assert result['status_counts']['doing'] > 0
    assert result['status_counts']['done'] > 0
    assert result['status_counts']['cancelled'] > 0

    with TestClient(create_app(tmp_path)) as client:
        state = client.get('/api/planner/state').json()

    assert len(state['tasks']) == result['tasks']
    assert len(state['fixed_rules']) == result['fixed_blocks']
    assert len(state['all_task_blocks']) == result['task_blocks']
    assert len(state['availability']) == result['availability']
    assert len([r for r in state['reminders'] if r['status'] == 'pending']) == result['reminders']
    reasons = {risk['reason'] for risk in state['risks']}
    assert {'conflict', 'capacity', 'shared_capacity', 'near_deadline',
            'overdue', 'incomplete'} <= reasons
    assert state['settings']['email_enabled'] is False
    assert state['settings']['email'] == ''


def test_demo_seed_protects_existing_data_and_can_create_a_backup(tmp_path):
    seed_demo(tmp_path)
    try:
        seed_demo(tmp_path)
    except ValueError as error:
        assert '--backup' in str(error)
    else:
        raise AssertionError('已有业务数据时应拒绝无备份覆盖')

    result = seed_demo(tmp_path, backup=True)
    assert result['backup_path']
    assert (tmp_path / 'backups').is_dir()
    assert seed_demo(tmp_path, force=True)['tasks'] == result['tasks']
