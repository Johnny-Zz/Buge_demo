"""SQLite storage shared by the HTTP service and the reminder worker."""
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

TABLES = {'task', 'calendar_block', 'availability', 'reminder', 'risk_preference'}


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.transaction() as connection:
            for table in TABLES:
                connection.execute(f'CREATE TABLE IF NOT EXISTS {table} '
                                   '(id TEXT PRIMARY KEY, user_id TEXT NOT NULL DEFAULT \'local\', '
                                   'payload TEXT NOT NULL CHECK(json_valid(payload)))')
            connection.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
            connection.execute('PRAGMA user_version = 1')

    @contextmanager
    def transaction(self, write=True):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute('PRAGMA foreign_keys = ON')
            connection.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()


def rows(connection, table):
    assert table in TABLES
    return [json.loads(row['payload']) for row in connection.execute(f'SELECT payload FROM {table}')]


def get(connection, table, identity):
    assert table in TABLES
    row = connection.execute(f'SELECT payload FROM {table} WHERE id = ?', (identity,)).fetchone()
    return json.loads(row['payload']) if row else None


def save(connection, table, record):
    assert table in TABLES
    connection.execute(f'INSERT INTO {table}(id,payload) VALUES (?,?) '
                       'ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',
                       (record['id'], json.dumps(record, ensure_ascii=False)))
    return record


def delete(connection, table, identity):
    assert table in TABLES
    connection.execute(f'DELETE FROM {table} WHERE id=?', (identity,))


def setting(connection, key, default=None):
    row = connection.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
    return json.loads(row['value']) if row else default


def set_setting(connection, key, value):
    connection.execute('INSERT INTO settings(key,value) VALUES (?,?) '
                       'ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, json.dumps(value)))
