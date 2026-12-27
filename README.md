# PlayMerge • Box cricket

A local web application for filling empty places in an already booked turf. One person books for each group. The host can find a combination that fills the most places and reconcile the final bill.

**Start on Windows** — Double-click **START.cmd** in this folder. Keep the console open. The browser opens [Find a game](http://127.0.0.1:8765/matches/). Press Ctrl+C in the console to stop. If prompted by File Explorer, confirm that file extensions are visible so you can distinguish START.cmd from start.py.

**First demo** — Sign in as `captain` with password `PitchDemo!42`. Open My games → Madhapur Turf → Manage. Invite the two suggested pairs. Open an InPrivate window and sign in as `meera` with the same password. Confirm two spots from My games. Sign out from the username menu, then repeat as `arjun`. The total changes from 6 to 8 to 10. See [TESTING.md](TESTING.md) for expected amounts and the settlement exercise.

## Host requirements

Provide an Indian host mobile number and a turf booking receipt when publishing. A saved receipt stays in place until replaced. Enter the box authority’s name and Indian mobile number with permission. Both fields are required. Confirmed group leaders see these details and the receipt while the match is open or locked. A separate payment picture is required. It stays private unless you enable sharing. Redact sensitive information before uploading. Uploading a picture never marks a player contribution as paid.

## Who’s playing

Use **Find a game → Players** to search by the host’s rule or the reported lineup. Open the match for confirmed group totals before joining. A host chooses **Open to all**, **Women only** or **Men only**. Players confirm eligibility themselves. Group counts are optional and public in aggregate. Ask before including others and leave any unreported spots blank. See TESTING.md section 10.

## Busy periods

PlayMerge limits simultaneous work and request rates before accessing player data. If the site asks you to wait, check My games before retrying a booking. Match and chat updates slow down automatically. See [traffic controls](docs/02-Operations.md#4-traffic-controls-and-capacity) and [tests](TESTING.md#11-traffic-protection).

## Player sign-in

Create an account and sign in with the new username and password. PlayMerge opens the **My games** dashboard after every player sign-in. Signup saves the recovery email as pending and sends no code. You can verify the address later in Settings to enable password resets.

## Password recovery

For an existing personal account, sign in and choose **Settings → Add recovery email**. Verify the address before signing out. New players must enter a valid recovery email at signup and verify it before using password reset. The shared demo accounts cannot register a recovery address.

You can register with a Gmail address before configuring a sender. Sign in with your username and password. Your address will appear as **Pending verification** in Settings. Once delivery is connected, choose **Verify email** and enter the code from your inbox to enable password recovery.

For Gmail, double-click **SETUP-GMAIL.cmd** and enter your sender account and its Google app password locally. Refresh the page. To practise without SMTP, create a test account with an address like `practice@example.test`. Local test messages go to `%LOCALAPPDATA%\PlayMerge\TestMail`. Only use a test address on a disposable test account.

See [email setup and testing](TESTING.md#9-email-password-reset) before trying **Forgot password?**.

## Read in this order

1. [Illustrated walkthrough](PlayMerge-Testing-Guide.pdf) and [manual and automated tests](TESTING.md).
2. [Source map and execution flow](docs/01-Implementation.md). This describes the runnable code, including URL patterns, templates and the transaction boundary.
3. [PostgreSQL and operations](docs/02-Operations.md). Use a separate database for a real deployment.
4. [Original development plan](docs/PlayMerge-Development-Guide.pdf) and [editable plan](docs/PlayMerge-Development-Guide.docx). These are design references. Use the current instructions above for file names, setup, routes and tests.

## Project layout

| Location | Responsibility |
|---|---|
| `templates/` | HTML pages for search, signup, sign-in, posting, joining, host controls and settlement |
| `static/` | Responsive CSS, vanilla JavaScript, local SVG assets. No frontend build required |
| `config/` | Django settings, URL entry point and WSGI |
| `matches/` | Models, migrations, forms, views, JSON actions, selection and cost rules, staff tools |
| `matches/tests/` | Rule, HTTP, transaction and concurrent booking tests |
| `matches/management/commands/` | Seed games, advance a sample, lock rosters, audit data |
| `scripts/` | Disposable PostgreSQL and browser test runners |
| `start.py` | Waitress launcher and a 30-second cutoff worker |

## Setup on another Windows PC

Install 64-bit Python 3.11 with the Python launcher. From an extracted source folder use PowerShell. The first install needs internet access.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\START.cmd
```

START.cmd can also create the environment and install the base requirements automatically. The optional development requirements add the portable PostgreSQL test runner. Do not copy a virtual environment across PCs.

## Match tools

See [the updated testing guide](TESTING.md#7-test-the-new-controls) for directions, private proof uploads, opt-in phone sharing, group payments, reviews and alerts. Use sections 7 and 8 for the latest controls and WhatsApp configuration. The PDF guides cover the earlier core booking flow.

Private data includes contact details, uploaded proof images, reviews and chat. Protect the database and its backups. Use fictional test data on the shared demo. UPI opens an external app or displays a payment QR. The host checks direct receipts manually. See [settlement and refunds](TESTING.md#12-settlement-and-refunds) for player evidence, disputes and the opt-in Razorpay adapter.

## Scope and privacy

- The local app uses SQLite, demo accounts and a loopback address. A copied local link only works on this PC. Do not expose the demo server, database or sample passwords to the internet.
- The app stores group counts, account names and settlement records. Players arrange the turf booking separately. PlayMerge does not verify individual friends or send SMS. Use My games → your match → Message host after booking. Hosts reply from Manage → Confirmed groups → Messages. Hosts can edit the full address, Google Maps pin, mobile and pictures from Manage → Edit address, proof & UPI. Use sample details in this shared demo. See TESTING.md for the walkthrough.
- Dates use Asia/Kolkata. Amounts are in Indian rupees. The local launcher sends WebSocket change notices. Visible match pages also check every ten seconds and chat every five seconds. Refresh lists and My games to see new entries.
- Keep `.local-key`, `.venv`, local databases and screenshots with real player information private. OneDrive may sync the Desktop folder. Avoid opening the same SQLite file on another computer. Use PostgreSQL for a shared service.
