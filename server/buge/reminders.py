"""Versioned reminders and a browser-independent SMTP delivery worker."""
import argparse
import hashlib
import hmac
import logging
import os
import secrets
import smtplib
import ssl
import time
from datetime import datetime, timedelta
from email.message import EmailMessage
from pathlib import Path

from .database import Store, get, rows, save, setting, set_setting
from .models import TZ
from .planner import identity, stamp

logger = logging.getLogger('buge.reminders')


class Mailer:
    @property
    def configured(self):
        has_server = bool(os.environ.get('BUGE_SMTP_HOST') and os.environ.get('BUGE_SMTP_FROM'))
        has_credentials = not os.environ.get('BUGE_SMTP_USER') or bool(os.environ.get('BUGE_SMTP_PASSWORD'))
        return has_server and has_credentials

    def send(self, recipient, subject, body, message_id):
        message = EmailMessage()
        message['From'] = os.environ['BUGE_SMTP_FROM']
        message['To'] = recipient
        message['Subject'] = subject
        message['Message-ID'] = f'<{message_id}@buge.local>'
        message.set_content(body)
        host = os.environ['BUGE_SMTP_HOST']
        use_ssl = os.environ.get('BUGE_SMTP_SSL', 'false').lower() == 'true'
        port = int(os.environ.get('BUGE_SMTP_PORT', '465' if use_ssl else '587'))
        transport = smtplib.SMTP_SSL if use_ssl else smtplib.SMTP
        options = {'timeout': 8}
        if use_ssl:
            options['context'] = ssl.create_default_context()
        with transport(host, port, **options) as smtp:
            if not use_ssl:
                smtp.starttls(context=ssl.create_default_context())
            username = os.environ.get('BUGE_SMTP_USER')
            if username:
                smtp.login(username, os.environ.get('BUGE_SMTP_PASSWORD', ''))
            smtp.send_message(message)


def public_settings(connection, mailer):
    return {'timezone': 'Asia/Shanghai', 'email': setting(connection, 'email', ''),
            'email_verified': setting(connection, 'email_verified', False),
            'email_enabled': setting(connection, 'email_enabled', False),
            'smtp_configured': mailer.configured}


def target_time(connection, reminder):
    task = get(connection, 'task', reminder['task_id'])
    if not task or task['status'] not in ('todo', 'doing'):
        return None
    if reminder['target'] == 'deadline':
        return stamp(task['deadline_at']) if task.get('deadline_at') else None
    block = get(connection, 'calendar_block', reminder.get('block_id'))
    if not block or block.get('task_id') != task['id']:
        return None
    return stamp(block['start_at'])


def reschedule(connection, task_id, now, target=None, block_id=None):
    for reminder in rows(connection, 'reminder'):
        if reminder['task_id'] != task_id or reminder['status'] == 'cancelled':
            continue
        if target and reminder['target'] != target:
            continue
        if block_id and reminder.get('block_id') != block_id:
            continue
        timestamp = target_time(connection, reminder)
        reminder['generation'] += 1
        reminder['sent_at'] = None
        reminder['error'] = None
        if timestamp and timestamp > now:
            due = timestamp-timedelta(minutes=reminder['lead_min'])
            reminder['due_at'] = due.isoformat()
            reminder['status'] = 'failed' if due < now else 'pending'
            if due < now:
                reminder['error'] = '提前提醒时点已过，请选择立即提醒或减少提前分钟数后重新设置。'
        else:
            reminder['status'] = 'cancelled'
        save(connection, 'reminder', reminder)


def cancel_for_task(connection, task_id):
    for reminder in rows(connection, 'reminder'):
        if reminder['task_id'] == task_id and reminder['status'] in ('pending', 'failed', 'uncertain'):
            reminder.update(status='cancelled', generation=reminder['generation']+1)
            save(connection, 'reminder', reminder)


def request_verification(connection, email, now, mailer):
    if not mailer.configured:
        raise ValueError('尚未配置 SMTP；请按启动说明配置邮件通道后再验证邮箱。')
    previous = setting(connection, 'email_challenge')
    if previous and stamp(previous['requested_at'])+timedelta(seconds=60) > now:
        raise ValueError('验证码已发送，请稍后再试。')
    code = f'{secrets.randbelow(1000000):06d}'
    salt = secrets.token_hex(16)
    challenge = {'email': email, 'salt': salt, 'digest': hashlib.sha256((salt+code).encode()).hexdigest(),
                 'expires_at': (now+timedelta(minutes=10)).isoformat(), 'requested_at': now.isoformat(), 'attempts': 0}
    mailer.send(email, '不鸽 Buge 邮箱验证', f'验证码：{code}\n10 分钟内有效。', 'verify-'+identity())
    set_setting(connection, 'email_challenge', challenge)


def verify_email(connection, code, now):
    challenge = setting(connection, 'email_challenge')
    if not challenge or challenge['attempts'] >= 5 or stamp(challenge['expires_at']) <= now:
        return False
    challenge['attempts'] += 1
    set_setting(connection, 'email_challenge', challenge)
    digest = hashlib.sha256((challenge['salt']+code).encode()).hexdigest()
    if not hmac.compare_digest(challenge['digest'], digest):
        return False
    set_setting(connection, 'email', challenge['email'])
    set_setting(connection, 'email_verified', True)
    set_setting(connection, 'email_enabled', False)
    set_setting(connection, 'email_challenge', None)
    return True



def delivery_target_valid(reminder, target, now):
    if target is None:
        return False
    if target > now:
        return True
    # Zero-lead reminders become due at the target itself. Allow one polling
    # window while rejecting expired restored records and changed targets.
    return (reminder['lead_min'] == 0 and stamp(reminder['due_at']) == target
            and now-target <= timedelta(seconds=60))


def process_due(store, now, mailer):
    """Claim before handoff. An interrupted/ambiguous handoff is never auto-retried."""
    with store.transaction() as connection:
        pending = [r for r in rows(connection, 'reminder')
                   if r['status'] == 'pending' and stamp(r['due_at']) <= now]
    for candidate in pending:
        with store.transaction() as connection:
            current = get(connection, 'reminder', candidate['id'])
            if not current or current['status'] != 'pending' or current['generation'] != candidate['generation']:
                continue
            target = target_time(connection, current)
            if not delivery_target_valid(current, target, now):
                current['status'] = 'cancelled'
                save(connection, 'reminder', current)
                continue
            settings = public_settings(connection, mailer)
            if not (settings['email_enabled'] and settings['email_verified'] and mailer.configured):
                continue
            current.update(status='uncertain', error='投递尚未确认，进程中断时请核对邮箱后再操作。')
            save(connection, 'reminder', current)
        # Serialize final revalidation and SMTP handoff with schedule mutations.
        # The local single-user app bounds this write lock with an 8-second SMTP timeout.
        with store.transaction() as connection:
            current = get(connection, 'reminder', candidate['id'])
            if current['status'] != 'uncertain' or current['generation'] != candidate['generation']:
                continue
            task = get(connection, 'task', current['task_id'])
            target = target_time(connection, current)
            settings = public_settings(connection, mailer)
            if not delivery_target_valid(current, target, now):
                current['status'] = 'cancelled'
            elif not (settings['email_enabled'] and settings['email_verified']):
                current.update(status='pending', error=None)
            else:
                try:
                    mailer.send(settings['email'], f"不鸽提醒 · {task['title']}",
                                f"{task['title']}\n{'截止时间' if current['target'] == 'deadline' else '计划开始'}："
                                f'{target:%Y-%m-%d %H:%M}（北京时间）\n请打开不鸽核对进度。',
                                f"reminder-{current['id']}-{current['generation']}")
                    current.update(status='sent', sent_at=now.isoformat(), error=None)
                except (smtplib.SMTPRecipientsRefused, smtplib.SMTPAuthenticationError, smtplib.SMTPSenderRefused,
                        ConnectionRefusedError):
                    current.update(status='failed', error='邮件通道拒绝投递，请检查通道设置后重新设置提醒。')
                except (OSError, smtplib.SMTPException):
                    current.update(status='uncertain', error='投递结果待核对，请先查看邮箱，避免重复投递。')
            save(connection, 'reminder', current)
            logger.info('reminder=%s generation=%s status=%s', current['id'], current['generation'], current['status'])


def main():
    parser = argparse.ArgumentParser(description='不鸽独立邮件提醒进程')
    parser.add_argument('--data-dir', type=Path, default=Path(os.environ.get('BUGE_DATA_DIR', 'data')))
    args = parser.parse_args()
    store = Store(args.data_dir/'planner-real.db')
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
    while True:
        try:
            process_due(store, datetime.now(TZ), Mailer())
        except Exception:
            # No exception text: SMTP errors may contain credentials or message data.
            logger.error('reminder_worker_failed')
        time.sleep(5)


if __name__ == '__main__':
    main()
