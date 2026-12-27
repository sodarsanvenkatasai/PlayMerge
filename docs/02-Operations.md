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
  S --> G["start.py · Waitress loopback · 64 connections, 6 threads, 11 MiB bodies"]
  G --> H1{"SecurityMiddleware then WhiteNoise<br/>Existing static file?"}
  H1 -->|yes| CSS["Return static file"]
  H1 -->|no| T{"TrafficGuard · CONTENT_LENGTH then REMOTE_ADDR<br/>general and write budgets, total and active slots"}
  T -->|rejected| B1["413, 429 or 503 · no session lookup or SQL<br/>API code and message or a plain page"]
  T -->|admitted| W["Waitress 127.0.0.1 · PM_PORT default 8765<br/>GET /matches/ → matches, filters, page_obj → #results"]
  W --> H["#match-1 → /matches/1/ → #manage → /matches/1/host/"]
  S --> L["30s worker · state OPEN, cutoff_at lte now<br/>select_for_update by pk → lock_roster → Due"]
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

Run migrations, `manage.py collectstatic --noinput` and `manage.py check --deploy`. Serve `config.wsgi:application` with a WSGI server behind the proxy using the settings below. Schedule `manage.py lock_due` once per minute using the same settings. Do not run the demo launcher on a public server.

Before accepting public signups, configure and test SMTP, shared rate limiting, monitoring, tested backups, privacy and incident handling, and appropriate host verification. Each Django process has independent counters. Plan how players contact their host and resolve cancellations after cutoff. The demo has no public deployment, payment gateway or automated identity checks.

## Recovery mail operations

Local setup and testing are in TESTING.md section 9. Delivery uses a bounded, in-process queue with two workers. A restart can interrupt delivery. Monitor failures and use a durable mail queue before a shared deployment. Expired codes fail validation immediately. Old challenge rows are pruned on subsequent code requests. Never publish the Windows profile, SMTP credentials, test messages or local key. See the [OWASP password reset guidance](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html) for operational review.

## 4. Traffic controls and capacity

The local launcher binds only to 127.0.0.1. Waitress uses six threads, 64 connections, a listen backlog of 64, 30 seconds of idle time with cleanup every five seconds, a 32 KiB header limit and an 11 MiB body limit to accommodate two 5 MiB images and form data. Django retains a 6 MiB cap on other routes. These server limits apply to the launcher. See [Waitress options](https://docs.pylonsproject.org/projects/waitress/en/stable/arguments.html).

After WhiteNoise serves static files, `config/traffic.py` checks dynamic requests before session, authentication or view queries. An accepted write spends one token in each row below. Reads only spend general and process tokens. Each bucket starts full and refills continuously up to its capacity.

| Scope | Initial burst | Refill per second | When busy |
|---|---:|---:|---|
| IPv4 address or IPv6 /64, all methods | 36 | 4 | 429, wait 1 s |
| Same source, methods other than GET, HEAD or OPTIONS | 16 | 2 | 429, wait 1 s |
| All sources in one application process | 60 | 25 | 503, wait 3 s |

At most five dynamic requests at once may be inside the downstream middleware and view in a process. If all five are in use, another request can receive 503 even with tokens left. The slot is released on return or exception, before the response finishes streaming. Rate decisions are atomic within one process. Client tracking retains up to 4,096 recently admitted sources. Shared Wi-Fi and carrier networks may share a limit. Restarting resets the buckets. Existing sign-in, recovery and action checks still apply.

The guard returns Retry-After on 429 and 503. It logs grouped rejection counts on the first denial and then on the next denial at least 30 seconds later. For complete totals, monitor status codes at the proxy. Live match and chat checks back off with jitter. A player must retry rejected writes manually. The browser keeps the command identifier on 429 or 5xx so the same payload can be retried safely. If a connection drops, check My games and settlement before retrying. Never send a second UPI transfer on the basis of an HTTP timeout.

### Before putting a public server online

The app limits work reaching views. Traffic can still fill network links or the server's connection queue. For public use, add managed DDoS protection and limit requests and connections upstream. Serve static files at the edge. Set shared limits across replicas, then tune against observed response times, rejected requests, worker usage and database connections. See [NGINX request limits](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html) and [OWASP denial of service guidance](https://cheatsheetseries.owasp.org/cheatsheets/Denial_of_Service_Cheat_Sheet.html).

The example assumes one trusted HTTPS proxy on the same secured host. It must overwrite X-Forwarded-For with one verified client address and X-Forwarded-Proto with the actual scheme. Restrict backend access to that proxy. Waitress then sets REMOTE_ADDR and the scheme. Leave PM_TRUST_PROXY unset for this example. Never trust arbitrary incoming forwarded headers. Without correct forwarding, all users may share the proxy's quota.

```text
waitress-serve --listen=127.0.0.1:8000 --threads=6 --connection-limit=64 --backlog=64 --channel-timeout=30 --cleanup-interval=5 --max-request-header-size=32768 --max-request-body-size=11534336 --trusted-proxy=127.0.0.1 --trusted-proxy-headers="x-forwarded-for x-forwarded-proto" config.wsgi:application
```

These are conservative starting values for one small server. The local tests do not establish public capacity. Use an isolated staging deployment and approved load limits before deciding how much traffic to admit.
