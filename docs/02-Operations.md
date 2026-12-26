# Local databases and operation

## 0. Execution Flow Diagram

```mermaid
flowchart TD
  A["START.cmd · .venv/Scripts/python.exe start.py"] --> B{"PM_DB_NAME supplied?"}
  B -->|no| C["SQLite playmerge.sqlite3 · IMMEDIATE"]
  B -->|yes| D["PostgreSQL PM_DB_HOST and PM_DB_PORT"]
  C --> M["migrate → close_due under transaction"]
  D --> M
  M --> S["SQLite demo only · Match.objects.exists and publish_payload__demo filter<br/>seed_demo on empty or expired demo set"]
  S --> W["Waitress 127.0.0.1 · PM_PORT default 8765<br/>GET /matches/ → matches, filters, page_obj → #results"]
  W --> H["#match-1 → /matches/1/ → #manage → /matches/1/host/"]
  W --> L["30s worker · state OPEN, cutoff_at lte now<br/>select_for_update by pk → lock_roster → Due"]
  L --> R["/matches/1/settlement/ · dues, outstanding, now, is_host<br/>#ledger .paid → POST /api/matches/1/receipts/"]
```

## 1. Optional separate PostgreSQL instance

The double-click demo needs no Docker. For a local PostgreSQL development database install Docker Desktop, open PowerShell here in the project root and choose a new password. The included Compose file binds only to 127.0.0.1 port 55432. Keep the same password with the persistent volume. Do not reuse a real database or public credentials.

```powershell
$env:PM_DB_PASSWORD = Read-Host "New local database password"
$env:PM_DB_NAME = "playmerge"
$env:PM_DB_USER = "playmerge"
$env:PM_DB_PORT = "55432"
$env:PM_DB_HOST = "127.0.0.1"
$env:PM_SSLMODE = "disable"
$env:PM_PORT = "8771"
docker compose up -d --wait
$p = ".\.venv\Scripts\python.exe"
& $p manage.py migrate
& $p manage.py seed_demo
& $p manage.py test matches -v 2
& $p start.py
```

These variables apply to this shell and its child processes. Open http://127.0.0.1:8771/matches/ to distinguish the second server. Stop with Ctrl+C and use `docker compose stop`. Close the shell to return to the ordinary configuration. The Docker path is optional. The included disposable PostgreSQL test runner uses its own database engine, temporary credentials and port.

## 2. Staff and maintenance

Run `.\.venv\Scripts\python.exe manage.py createsuperuser` against the intended database. Use your own secure password and visit `/admin/`. Match records are read-only there except the hide and restore actions for staff with change permission. Use `manage.py audit_games` for a read-only consistency check. Use `manage.py lock_due` when running outside start.py. It is safe to repeat.

## 3. Before public hosting

Use a clean PostgreSQL database and a dedicated account. Keep local samples off it. Supply PM_PRODUCTION=1, a unique secret PM_SECRET_KEY from a secret store, PM_HOSTS as comma-separated domains without spaces, and the PM_DB_* variables. Use a trusted encrypted database connection such as PM_SSLMODE=verify-full with the correct CA. Terminate HTTPS at a reverse proxy. Enable PM_TRUST_PROXY=1 only when that proxy overwrites the forwarded protocol header and blocks direct backend access.

Run migrations, `manage.py collectstatic --noinput` and `manage.py check --deploy`. Serve `config.wsgi:application` with a WSGI server such as `waitress-serve --listen=127.0.0.1:8000 config.wsgi:application` behind the proxy. Schedule `manage.py lock_due` once per minute using the same settings. Do not run the demo launcher on a public server.

Before accepting public signups, configure and test SMTP, shared rate limiting, monitoring, tested backups, privacy and incident handling, and appropriate host verification. Current throttling uses process-local cache. Plan how players contact their host and resolve cancellations after cutoff. The demo has no public deployment, payment gateway or automated identity checks.

## Recovery mail operations

Local setup and testing are in TESTING.md section 9. Delivery uses a bounded, in-process queue with two workers. A restart can interrupt delivery. Monitor failures and use a durable mail queue before a shared deployment. Expired codes fail validation immediately. Old challenge rows are pruned on subsequent code requests. Never publish the Windows profile, SMTP credentials, test messages or local key. See the [OWASP password reset guidance](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html) for operational review.
