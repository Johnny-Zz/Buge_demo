"""Exercise actual TLS SMTP plus the independent worker using a local inbox."""
import os
from pathlib import Path
import queue
import re
import shutil
import socketserver
import ssl
import subprocess
import sys
import threading
from datetime import datetime, timedelta
from email import policy
from email.parser import BytesParser

import pytest
from fastapi.testclient import TestClient

from buge.app import create_app
from buge.models import TZ


def test_tls_smtp_verification_and_independent_worker_delivery(tmp_path, monkeypatch):
    openssl = shutil.which('openssl')
    if not openssl:
        pytest.skip('TLS SMTP test requires openssl to create a disposable local certificate')
    cert, key = tmp_path/'cert.pem', tmp_path/'key.pem'
    subprocess.run([openssl, 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
                    '-keyout', str(key), '-out', str(cert), '-subj', '/CN=localhost',
                    '-addext', 'subjectAltName=DNS:localhost'], check=True, capture_output=True)
    inbox = queue.Queue()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.wfile.write(b'220 localhost ESMTP\r\n')
            self.wfile.flush()
            while line := self.rfile.readline():
                command = line.split(b' ', 1)[0].strip().upper()
                if command in (b'EHLO', b'HELO'):
                    self.wfile.write(b'250 localhost\r\n')
                elif command in (b'MAIL', b'RCPT', b'RSET'):
                    self.wfile.write(b'250 OK\r\n')
                elif command == b'DATA':
                    self.wfile.write(b'354 End with dot\r\n')
                    self.wfile.flush()
                    body = []
                    while (part := self.rfile.readline()) not in (b'.\r\n', b''):
                        body.append(part[1:] if part.startswith(b'..') else part)
                    inbox.put(BytesParser(policy=policy.default).parsebytes(b''.join(body)))
                    self.wfile.write(b'250 Accepted\r\n')
                elif command == b'QUIT':
                    self.wfile.write(b'221 Goodbye\r\n')
                    self.wfile.flush()
                    return
                else:
                    self.wfile.write(b'502 Unsupported\r\n')
                self.wfile.flush()

    server = socketserver.ThreadingTCPServer(('127.0.0.1', 0), Handler)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    for name, value in {
        'BUGE_SMTP_HOST': 'localhost', 'BUGE_SMTP_PORT': str(server.server_address[1]),
        'BUGE_SMTP_SSL': 'true', 'BUGE_SMTP_FROM': 'buge@example.test', 'SSL_CERT_FILE': str(cert),
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv('BUGE_SMTP_USER', raising=False)
    worker = None
    try:
        with TestClient(create_app(tmp_path/'data')) as client:
            result = client.post('/api/planner/email/request-verification', json={'email': 'student@example.test'})
            assert result.status_code == 200, result.text
            verification = inbox.get(timeout=5)
            code = re.search(r'验证码：(\d{6})', verification.get_content()).group(1)
            assert client.post('/api/planner/email/verify', json={'code': code}).status_code == 200
            assert client.patch('/api/planner/settings', json={'email_enabled': True}).status_code == 200
            deadline = (datetime.now(TZ)+timedelta(minutes=5)).isoformat()
            item = client.post('/api/planner/tasks', json={'title': '关页投递集成验收', 'deadline_at': deadline}).json()
            result = client.post('/api/planner/reminders', json={
                'task_id': item['id'], 'target': 'deadline', 'lead_min': 10, 'send_now': True,
            })
            assert result.status_code == 200, result.text
        # HTTP client is now closed. Only the standalone worker and TLS inbox run.
        worker = subprocess.Popen([sys.executable, '-m', 'buge.reminders', '--data-dir', str(tmp_path/'data')],
                                  cwd=Path(__file__).resolve().parents[1], env=os.environ.copy(),
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        delivered = inbox.get(timeout=12)
        assert '关页投递集成验收' in delivered['Subject']
        assert delivered['To'] == 'student@example.test'
        assert '计划开始' not in delivered.get_content()
    finally:
        if worker:
            worker.terminate()
            worker.wait(timeout=10)
        server.shutdown()
        server.server_close()
