"""Run a disposable, password-protected, loopback-only PostgreSQL test cluster.
Optional dependency on Windows x64 (Python 3.11 / 3.12): pip install pgserver==0.1.4
"""

import os
import secrets
import socket
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    root = Path(__file__).resolve().parent.parent
    pg = Path(sys.prefix) / "Lib/site-packages/pgserver/pginstall/bin"
    if not (pg / "pg_ctl.exe").exists():
        raise SystemExit("Use the project venv with pgserver==0.1.4 installed")
    with tempfile.TemporaryDirectory(prefix="playmerge-pg-") as tmp:
        tmp = Path(tmp)
        db = tmp / "data"
        password = secrets.token_urlsafe(32)
        pwfile = tmp / "password"
        pwfile.write_text(password + "\n", encoding="ascii")

        def run(*cmd):
            subprocess.run(cmd, cwd=root, check=True)

        run(
            pg / "initdb.exe",
            "-D",
            db,
            "--username=pmtest",
            "--auth=scram-sha-256",
            "--encoding=UTF8",
            "--locale=C",
            "--pwfile=" + str(pwfile),
        )
        pwfile.unlink()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = str(sock.getsockname()[1])
        ctl = (pg / "pg_ctl.exe", "-D", db, "-w")
        run(*ctl, "-l", tmp / "db.log", "-o", f"-h 127.0.0.1 -p {port}", "start")
        try:
            env = dict(
                os.environ,
                PM_DB_NAME="playmergecheck",
                PM_DB_PORT=port,
                PM_DB_HOST="127.0.0.1",
                PM_DB_USER="pmtest",
                PM_DB_PASSWORD=password,
                PM_PRODUCTION="0",
                PM_PORTABLE_PG="1",
                PM_SSLMODE="disable",
            )
            import psycopg

            with psycopg.connect(
                host="127.0.0.1",
                port=port,
                user="pmtest",
                password=password,
                dbname="postgres",
                autocommit=True,
                sslmode="disable",
            ) as connection:
                connection.execute("CREATE DATABASE playmergecheck")
            subprocess.run(
                [sys.executable, "manage.py", "test", "matches", "-v", "2", "--noinput"],
                env=env,
                check=True,
                cwd=root,
            )
        finally:
            run(*ctl, "-m", "fast", "stop")


if __name__ == "__main__":
    main()
