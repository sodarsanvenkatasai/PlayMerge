"""Run browser checks against a temporary, independently seeded SQLite database."""

import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

root = Path(__file__).resolve().parent.parent
os.chdir(root)
with tempfile.TemporaryDirectory(prefix="pm-web-") as tmp:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    env = dict(
        os.environ,
        PM_DB_NAME="",
        PM_MAIL_TEST="1",
        PM_MAIL_DIR=str(Path(tmp) / "mail"),
        PM_WHATSAPP_ENABLED="0",
        PM_PRODUCTION="0",
        PM_LOCAL_DB=str(Path(tmp) / "test.sqlite3"),
        PM_PORT=port,
        PM_PYTHON=sys.executable,
    )
    server = subprocess.Popen([sys.executable, "start.py", "--no-browser"], env=env)
    try:
        for i in range(120):
            if server.poll() is not None:
                raise SystemExit("Demo server exited unexpectedly")
            try:
                with urlopen("http://127.0.0.1:" + port + "/matches/", timeout=2):
                    break
            except OSError:
                time.sleep(0.25)
        else:
            raise SystemExit("Demo server timeout")
        subprocess.run(["node", "scripts/browser.cjs"], env=env, check=True)
        subprocess.run([sys.executable, "manage.py", "audit_games"], env=env, check=True)
    finally:
        server.terminate()
        server.wait(timeout=15)
