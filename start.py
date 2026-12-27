"""Local demo launcher. Bind only to loopback and keep the cutoff worker running."""

import os
import socket
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path
from urllib.request import urlopen


def main():
    os.chdir(Path(__file__).resolve().parent)
    if os.getenv("PM_PRODUCTION") == "1":
        raise SystemExit("For production use config.wsgi and schedule manage.py lock_due.")
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    port = int(os.getenv("PM_PORT", "8765"))
    host = "127.0.0.1"
    url = f"http://{host}:{port}/matches/"
    launch = "--no-browser" not in sys.argv
    with socket.socket() as check:
        if check.connect_ex((host, port)) == 0:
            with urlopen(url, timeout=4) as response:
                if b"PlayMerge home" not in response.read(50000):
                    raise SystemExit("Port in use. Set PM_PORT to another port.")
            print("PlayMerge already running at", url)
            if launch:
                webbrowser.open(url)
            return
    import django

    django.setup()
    from django.core.management import call_command
    from django.db import connections
    from waitress import create_server

    from matches.alerts import deliver
    from matches.gateway import reconcile
    from matches.models import Match
    from matches.services import close_due

    call_command("migrate", interactive=False, verbosity=0)
    close_due()
    if (
        not os.getenv("PM_DB_NAME")
        and "--no-seed" not in sys.argv
        and (
            not Match.objects.exists()
            or (
                Match.objects.filter(publish_payload__demo=True).exists()
                and not Match.objects.filter(publish_payload__demo=True, state="OPEN").exists()
            )
        )
    ):
        call_command("seed_demo")
    connections.close_all()
    from config.traffic import MAX_BODY, MAX_HEADER
    from config.wsgi import application
    from matches.live import launch as live_updates

    live_updates(port)
    server = create_server(
        application,
        host=host,
        port=port,
        threads=6,
        connection_limit=64,
        backlog=64,
        channel_timeout=30,
        cleanup_interval=5,
        max_request_header_size=MAX_HEADER,
        max_request_body_size=MAX_BODY,
        log_socket_errors=False,
    )

    def worker():
        while True:
            time.sleep(30)
            try:
                close_due()
                deliver()
                reconcile()
            except Exception:  # noqa: BLE001 - log worker failures and retry next cycle
                traceback.print_exc()
            finally:
                connections.close_all()

    threading.Thread(target=worker, daemon=True).start()
    print("PlayMerge is ready at", url, "  Press Ctrl+C here to stop.", flush=True)
    if launch:
        webbrowser.open(url)
    server.run()


if __name__ == "__main__":
    main()
