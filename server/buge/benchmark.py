"""NF-01 course benchmark using an isolated, disposable database."""
import json
import platform
import statistics
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from time import perf_counter

from fastapi.testclient import TestClient

from .app import create_app
from .database import Store, save
from .models import TZ


def main():
    now = datetime(2026, 11, 12, 16, 30, tzinfo=TZ)
    with tempfile.TemporaryDirectory(prefix='buge-benchmark-') as directory:
        app = create_app(directory, clock=lambda: now)
        with Store(Path(directory)/'planner-real.db').transaction() as connection:
            for index in range(1000):
                task_id = f'task-{index}'
                save(connection, 'task', {
                    'id': task_id, 'title': f'验收任务 {index}', 'deadline_date': None, 'deadline_at': None,
                    'remaining_min': 30, 'status': 'todo', 'notes': '', 'revision': 1,
                    'started_at': None, 'completed_at': None,
                })
                day = now.replace(hour=8, minute=0)+timedelta(days=index//5-100, minutes=(index%5)*90)
                for number in range(2):
                    start = day+timedelta(minutes=number*30)
                    save(connection, 'calendar_block', {
                        'id': f'block-{index}-{number}', 'kind': 'task', 'title': f'验收任务 {index}',
                        'task_id': task_id, 'start_at': start.isoformat(),
                        'end_at': (start+timedelta(minutes=30)).isoformat(), 'repeat_weekly': False, 'revision': 1,
                    })
            for weekday in range(1, 8):
                save(connection, 'availability', {'id': str(weekday), 'weekday': weekday, 'start': '08:00', 'end': '22:00'})
        with TestClient(app) as client:
            for _ in range(5):
                client.get('/api/planner/state?date=2026-11-12')

            def sample(_index):
                began = perf_counter()
                result = client.get('/api/planner/state?date=2026-11-12')
                return ((perf_counter()-began)*1000, result.status_code)

            with ThreadPoolExecutor(max_workers=5) as executor:
                results = list(executor.map(sample, range(50)))
        durations = sorted(value for value, _ in results)
        p95 = durations[int(len(durations)*0.95)-1]
        errors = sum(status >= 500 for _, status in results)
        print(json.dumps({'tasks': 1000, 'blocks': 2000, 'concurrency': 5, 'warmup': 5, 'requests': 50,
                          'p50_ms': round(statistics.median(durations), 2), 'p95_ms': round(p95, 2),
                          'http_5xx': errors, 'target_passed': p95 <= 500 and errors == 0,
                          'environment': platform.platform(), 'python': platform.python_version(),
                          'transport': 'in-process HTTP ASGI TestClient'}, ensure_ascii=False, indent=2))
        if p95 > 500 or errors:
            raise SystemExit(1)


if __name__ == '__main__':
    main()
