from datetime import datetime, timedelta
from pathlib import Path

import pytest

from buge.cli import backup, restore
from buge.database import Store, rows, save
from buge.models import TZ


def test_consistent_backup_and_restore_cancel_historical_pending(tmp_path):
    current = tmp_path/'current.db'
    snapshot = tmp_path/'snapshot.db'
    yesterday = (datetime.now(TZ)-timedelta(days=1)).isoformat()
    with Store(current).transaction() as connection:
        save(connection, 'task', {'id': 'original', 'title': '备份内容'})
        save(connection, 'reminder', {'id': 'old', 'due_at': yesterday, 'status': 'pending', 'generation': 1})
        save(connection, 'reminder', {'id': 'sent', 'due_at': yesterday, 'status': 'sent', 'generation': 1})
    backup(current, snapshot)
    with Store(current).transaction() as connection:
        save(connection, 'task', {'id': 'after-backup', 'title': '恢复前内容'})
    restore(snapshot, current)
    with Store(current).transaction(False) as connection:
        assert [t['id'] for t in rows(connection, 'task')] == ['original']
        reminders = {r['id']: r for r in rows(connection, 'reminder')}
        assert reminders['old']['status'] == 'cancelled'
        assert reminders['old']['generation'] == 2
        assert reminders['sent']['status'] == 'sent'
    previous = list(tmp_path.glob('current.db.before-restore-*'))
    assert len(previous) == 1
    with Store(previous[0]).transaction(False) as connection:
        assert len(rows(connection, 'task')) == 2


def test_restore_invalid_snapshot_does_not_overwrite_current(tmp_path):
    current = tmp_path/'current.db'
    with Store(current).transaction() as connection:
        save(connection, 'task', {'id': 'keep', 'title': '保留'})
    invalid = tmp_path/'invalid.db'
    import sqlite3
    with sqlite3.connect(invalid) as connection:
        connection.execute('CREATE TABLE unrelated(id INTEGER)')
    with pytest.raises(ValueError):
        restore(invalid, current)
    with Store(current).transaction(False) as connection:
        assert rows(connection, 'task')[0]['id'] == 'keep'
