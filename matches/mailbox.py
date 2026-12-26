"""Email delivery for account recovery. No secrets in command arguments or logs."""

import json
import logging
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore

from django.conf import settings
from django.core.mail import EmailMessage, get_connection

pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="playmerge-mail")
slots = BoundedSemaphore(24)
logger = logging.getLogger(__name__)


def local_profile():
    return not settings.PRODUCTION and os.name == "nt" and settings.PM_GMAIL_FILE.is_file()


def mode():
    if not settings.PRODUCTION and settings.PM_MAIL_TEST:
        return "test"
    if settings.PM_SMTP_USER and settings.PM_SMTP_PASSWORD or local_profile():
        return "smtp"
    return "off" if settings.PRODUCTION else "test"


def credentials():
    if settings.PM_SMTP_USER and settings.PM_SMTP_PASSWORD:
        return settings.PM_SMTP_USER, settings.PM_SMTP_PASSWORD
    if not local_profile():
        raise ValueError("Missing sender")
    # Windows decrypts the credential under the local user's profile.
    command = (
        "$ErrorActionPreference='Stop';"
        "$c=Import-Clixml -LiteralPath (Join-Path $env:LOCALAPPDATA 'PlayMerge\\gmail.xml');"
        "@($c.UserName,$c.GetNetworkCredential().Password) | ConvertTo-Json -Compress"
    )
    ps = os.path.join(
        os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe"
    )
    result = subprocess.run(
        [ps, "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True,
        check=True,
        timeout=8,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return json.loads(result.stdout)


def deliver(channel, address, subject, body):
    if channel == "test" and not settings.PRODUCTION and address.endswith("@example.test"):
        settings.PM_MAIL_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
        conn = get_connection(
            "django.core.mail.backends.filebased.EmailBackend", file_path=settings.PM_MAIL_DIR
        )
        sender = "playmerge@example.test"
    elif channel == "smtp" and not address.endswith(".test"):
        sender, password = credentials()
        conn = get_connection(
            "django.core.mail.backends.smtp.EmailBackend",
            host=settings.PM_SMTP_HOST,
            port=settings.PM_SMTP_PORT,
            username=sender,
            password=password,
            use_tls=True,
            use_ssl=False,
            timeout=10,
        )
    else:
        raise ValueError("Delivery unavailable")
    if EmailMessage(subject, body, sender, [address], connection=conn).send() != 1:
        raise OSError("Delivery failed")


def send(address, subject, body):
    channel = mode()

    def job():
        try:
            deliver(channel, address, subject, body)
        except Exception:  # noqa: BLE001
            logger.warning(
                "PlayMerge email failed. Check sender configuration and connectivity."
            )
        finally:
            slots.release()

    if not slots.acquire(blocking=False):
        logger.warning("PlayMerge mail queue full")
        return
    if settings.PM_MAIL_SYNC:
        job()
    else:
        pool.submit(job)
