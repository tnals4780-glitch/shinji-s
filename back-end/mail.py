"""메일 보내기. WISYNC_SMTP_HOST가 없으면 보내지 않고 서버 창과 자료 폴더의 outbox.log에 남긴다."""
import logging
import os
import smtplib
import ssl
import time
from email.message import EmailMessage

from store import DATA

HOST = os.environ.get('WISYNC_SMTP_HOST', '')


def send(to, subject, text):
    """보냈거나 기록했으면 True, 메일 서버가 거절했으면 False."""
    if not HOST:
        note = f'\n[메일 연습] {time.strftime("%Y-%m-%d %H:%M:%S")}\n받는 사람: {to}\n제목: {subject}\n{text}\n'
        with open(DATA / 'outbox.log', 'a', encoding='utf-8') as file:
            file.write(note)
        print(note, flush=True)
        return True
    port = int(os.environ.get('WISYNC_SMTP_PORT') or 587)
    user = os.environ.get('WISYNC_SMTP_USER', '')
    message = EmailMessage()
    message['Subject'] = subject
    message['From'] = os.environ.get('WISYNC_SMTP_FROM') or user
    message['To'] = to
    message.set_content(text)
    context = ssl.create_default_context()
    try:
        if port == 465:
            server = smtplib.SMTP_SSL(HOST, port, timeout=15, context=context)
        else:
            server = smtplib.SMTP(HOST, port, timeout=15)
        with server:
            if port != 465:
                server.starttls(context=context)
            if user:
                server.login(user, os.environ.get('WISYNC_SMTP_PASSWORD', ''))
            server.send_message(message)
        return True
    except (OSError, smtplib.SMTPException):
        logging.exception('메일을 보내지 못했어요.')
        return False
