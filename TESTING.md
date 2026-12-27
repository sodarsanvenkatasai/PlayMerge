# PlayMerge test checklist

## 1. Run the demo

Double-click **START.cmd** and leave the console open. Go to [the match list](http://127.0.0.1:8765/matches/). Clicking an HTML template in File Explorer bypasses the server and will not work. Stop a server you launched with Ctrl+C in its console.

Use a normal browser window for the host and an InPrivate / Incognito window for a player. Two ordinary tabs share sign-in cookies. Use the username menu to sign out when switching players. The shared **local demo** password is `PitchDemo!42`.

| Account | Starting role on the sample Madhapur Turf |
|---|---|
| captain | Host and six original players, including the host |
| ravi | Requested three places |
| meera and arjun | Two independent requests for two places each |
| neha and fielder | Available for direct joins and race tests |

The initial sample is [Madhapur Turf](http://127.0.0.1:8765/matches/1/). If you have already edited the sample or it is past cutoff, use the fresh-sample command below. Use the new number printed beside Madhapur Turf in place of 1 throughout this guide.

## 2. Fill four spots and split the bill

| Step | Action | Pass condition |
|---|---|---|
| 1 | Find a game → Hyderabad → 4 players → Find games. Leave date blank. | On the initial set only Madhapur Turf fits. Six of ten are confirmed. |
| 2 | Sign in as captain. Open My games → Hosting → Madhapur Turf. | The suggested pairs are meera and arjun. Together they fill four spots. Ravi alone fills three. |
| 3 | Choose Invite suggested groups. | Both requests become Invited. The count stays at six. |
| 4 | In the private window sign in as meera. Under My games click Invited. | The group size is two. The estimate is ₹500 for both players. The cap is ₹333.34 per player. |
| 5 | Tick the agreement and confirm. | Eight players, two openings. The captain's open match page updates in about ten seconds while visible. |
| 6 | Sign out as meera, sign in as arjun and repeat. | Ten players, no vacancy. ₹200 each. The game disappears from open search. |
| 7 | Before cutoff, have arjun choose Leave match. Confirm and check the host page. | Both places reopen. Eight remain. Search lists the game again. |
| 8 | As arjun open the same game and choose two players again. Confirm. | Ten players. Guest groups each owe ₹400. The host group's share is ₹1,200. |

## 3. Test settlement without waiting

Open PowerShell **inside the cricket folder**. The following command changes the time and locks only the selected seeded sample. It cannot be reversed through the app. Use it after step 8. It does not change your PC clock.

```powershell
.\.venv\Scripts\python.exe manage.py demo_settle 1
```

1. Sign in as captain and open [settlement for match 1](http://127.0.0.1:8765/matches/1/settlement/) or use Manage → View settlement on the selected match. Expect ₹800 outstanding.
2. Mark one ₹400 contribution received and confirm. Expect ₹400 remaining. Mark the other received. Expect ₹0. No money moves.
3. Sign in as a confirmed guest in the other window. Only that guest's group should be listed. An unrelated account cannot access the ledger.
4. The worker automatically closes ended games. If Finish match is still visible the host can also close it immediately. Check My games → History. Open it again to verify the frozen ledger persists.
5. Run `.\.venv\Scripts\python.exe manage.py audit_games`. Expect all counts, versions and ledgers to agree.

## 4. Publish your own game and test failures

1. Create an account with a free time slot. Choose Host a match. Enter Hyderabad, Madhapur, Weekend Oval, tomorrow 18:00 to 20:00 IST, ten total, six already playing, ₹2,000. Add the entrance address, host mobile, box authority name and mobile, sample receipt and payment picture as described in section 5. Publish. Expect four available. Copy the link.
2. Sign in as neha in another browser and open the copied link. Request an invite for three. Check My games and withdraw the request. The seat count stays at six.
3. For a manual race, use two independent browser profiles signed in as neha and fielder. Select three players on both pages and tick both agreements **before** confirming. Confirm in quick succession. One succeeds. The other sees a conflict or the updated count. Nine seats must be occupied. A final solo player can join. The PostgreSQL test below runs this race more precisely.
4. Try the host page as the guest by appending `host/` to the match URL. Expect access denied. Return as the host, open Cancel match, enter a reason and confirm. The game leaves search, booked groups can see the reason in History, and no ledger is created.
5. Try invalid times, a duration below 30 minutes, zero cost and an original group equal to capacity. Each fails validation. Test at mobile width using browser developer tools. Use Tab to check keyboard navigation.

## 5. Test host contact and the turf entrance

1. Sign in as captain. Choose My games → Hosting → Manage → Edit contact & directions. For an existing demo, the map initially shows only the neighbourhood. New listings require the address.
2. Enter the full turf address and gate. For a precise entrance, copy the turf pin using Google Maps → Share → Copy link, or paste latitude and longitude. An address without a pin opens a search. Check the destination yourself. The app cannot verify a physical venue.
3. Verify that a missing host mobile, receipt or payment picture blocks saving. Enter a sample Indian mobile and attach a harmless JPG, PNG or WebP receipt. Leave WhatsApp unchecked unless the host wants it. Check that either missing box authority field blocks saving. Enter a sample turf manager name and 10-digit Indian mobile number. Add a different sample image as the payment picture. Leave sharing off and save. Only use fictional data in shared demo accounts.
4. In a private window, sign in as neha. Check that the match page has no private details before joining. Requesting or receiving an invite alone should show no contact details.
5. Confirm a booking. Go to My games → Playing → the match. Under Contact & directions, verify the map and the address. Check the host call link, box authority contact and booking receipt. The payment picture should be hidden. As host, edit the match and enable payment picture sharing. Save without uploading another receipt. Confirm the guest sees both pictures. Turn sharing off and check that the guest loses access even with the picture URL. Opening a map or WhatsApp leaves the app. No message or call is sent automatically.
6. Choose Message host and send “Which gate?”. As captain, refresh Manage, then choose Messages next to neha. Reply “Gate 3”. The conversation refreshes every five seconds while open. A different guest cannot read it.
7. Sign in as neha and leave before cutoff. The message thread and directions should no longer be available to this account. Rejoining creates a new conversation.

## 6. Repeatable tests

Double-click **TEST.cmd**. It runs Django checks, migration drift checks and the suite in isolated databases. The SQLite pass skips the three PostgreSQL-only concurrency tests. With the included optional pgserver dependency the PostgreSQL pass runs the full suite. The command closes the disposable database on exit. The existing demo is preserved.

```powershell
# Run individual checks from this folder
.\.venv\Scripts\python.exe manage.py test matches -v 2
.\.venv\Scripts\python.exe scripts\check_postgres.py
.\.venv\Scripts\python.exe manage.py audit_games
# Add six new samples without deleting any old ones
.\.venv\Scripts\python.exe manage.py seed_demo --fresh
```

Optional browser automation requires Google Chrome, Node.js, and the Playwright library. The Python runner creates a temporary database, starts a separate server on an available loopback port and saves fresh screenshots in `.qa/`. Run the Python wrapper, which supplies the isolated environment.

```powershell
npm install --no-save --package-lock=false playwright
.\.venv\Scripts\python.exe scripts\browser_test.py
```

## 7. Test the new controls

1. On **Find a game**, use **Games per page** at the bottom and press **Apply**. Try 6, 12 and 24. Previous and Next appear only when the filtered results span those pages. Try the card and list views on a narrow screen.
2. Before locking a sample game, open **My games → Manage → Edit address, proof & UPI** as captain. Use a sample address, host mobile, box authority name and mobile, a pair of coordinates or a Google Maps link, a fictional UPI ID such as `demo@sample` and two sample images for the booking receipt and payment picture. Use JPG, PNG or WebP under 5 MB and 16 megapixels each. Crop out personal information. Save. Never send money to a test ID.
3. In a separate private window, join the game with a different account. Open **Contact & directions**. Check **View booking proof**, **Open in Google Maps** and **Get directions**. The pin link opens exactly as entered. Directions use coordinates if supplied and otherwise use the address. The proof is supplied by the host and requires manual review.
4. Select **Share my phone with host**. With a number you control, test the optional WhatsApp link. Avoid sharing private information with demo accounts. The host sees Call and any enabled WhatsApp link under **Confirmed groups**. Withdraw sharing and refresh the host view. A third unconfirmed account cannot view the proof or contact information.
5. Check **Alerts** after a join or message. Mark the messages read. The unread count should clear. Delivery to WhatsApp is optional and off by default.
6. Use the sample settlement procedure in section 3 after adding the UPI ID. Before marking a payment received, check the unpaid guest's settlement. The QR and **Open UPI app** link use that group's frozen amount. Check **Copy UPI ID**. Do not approve a transfer in a demo. On a real match the host must check their bank before choosing **Mark received**. Refresh the guest view and check the payment button disappears.
7. Once the host completes the game, choose **Rate players**. Give another group leader a score from 1 to 5 and an optional comment. Edit the score and check that the review count stays unchanged. The recipient can see your name and comment. Extra friends booked as a headcount have no separate profile.
8. Sign in with your username and password. Open **Settings** and check the unread count in **Alerts inbox**. Choose **Open alerts** to read the updates.

## 8. Optional WhatsApp delivery

Use a private deployment with HTTPS, personal logins and consent. Keep all credentials outside the source directory. Configure these environment variables on the server before starting it.

| Variable | Value |
|---|---|
| TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN | Twilio account credentials |
| PM_VERIFY_SID | Verify service for WhatsApp number verification |
| PM_WHATSAPP_FROM | Approved sender in international format with + and country code, without the whatsapp prefix |
| PM_CONTENT_SID | Approved content template with {{1}} for the match ID and {{2}} for the event title |
| PM_WHATSAPP_ENABLED | Set to 1 when ready to send. This may incur charges. |

Use **Settings → WhatsApp alerts**, give consent, confirm the password and verify the WhatsApp code. Use **Turn off WhatsApp** to unsubscribe. The local worker checks approximately every 30 seconds. In a separate deployment schedule `python manage.py deliver_alerts` regularly. Each run attempts up to ten queued events. A submitted event records the provider ID. Check delivery in the provider console. A failed or interrupted submission requires inspection before retrying to avoid duplicates. The automated test uses a simulated provider.

See [Twilio Verify](https://www.twilio.com/docs/verify/api/verification) and [WhatsApp templates](https://www.twilio.com/docs/whatsapp/tutorial/send-whatsapp-notification-messages-templates) for setup.

## 9. Email password reset

**Connect a sender for real email**

1. Use a Gmail account you control for outgoing mail. Follow [Google’s app password instructions](https://support.google.com/accounts/answer/185833?hl=en). This setup concerns the sender account only.
2. Double-click `SETUP-GMAIL.cmd` in the cricket folder. Enter the sender address and its 16-character app password without spaces on this computer. Never put the password in chat, a screenshot or project files. The setup saves the credential under your Windows profile in `%LOCALAPPDATA%\PlayMerge\gmail.xml` using Export-Clixml.
3. Refresh PlayMerge. The local test notice should disappear. Saving the credential does not send any mail. Verify an address you control to check delivery. If sending fails, check spam, the server log, network access and sender credentials. Running setup again replaces the sender profile.
4. As an alternative set `PM_SMTP_USER` and `PM_SMTP_PASSWORD` in the server environment before launch. These override the local credential. The defaults for `PM_SMTP_HOST` and `PM_SMTP_PORT` are `smtp.gmail.com` and `587` with STARTTLS. Production requires environment credentials. Windows profiles and local preview delivery are disabled there.

**Link an address first**

- Existing player — Sign in with your current password, open Settings → Add recovery email and submit your address and current password. Enter the six-digit code. Change email keeps the previous address until verification succeeds.
- New player — Leave the recovery email blank and confirm the form blocks signup. Enter a valid address. Confirm signup opens Sign in without sending a code. Sign in and check that My games opens even when the login URL includes a next parameter. Open Settings and choose Verify email to enable password recovery. Enter the code in that same browser.
- Each address can belong to only one verified player. An account with no verified email cannot be reset by email. If you are already locked out, contact the site owner for help verifying your identity.

**Test without sending real email**

On the local demo without a configured sender use a separate test user with `practice@example.test`. Press Windows + R, enter `%LOCALAPPDATA%\PlayMerge\TestMail` and open the newest .log in Notepad after each send. The messages contain codes. Keep this folder private. Only reserved @example.test addresses receive local test codes. Register with an address such as yourname@gmail.com to test pending signup. Sign in with your username, open Settings and check for Pending verification. No local code is issued for a real address. Connect a sender and choose Verify email in Settings before using that address for password reset. Anyone with local access to that mailbox can read test codes. Avoid using a test address on a real account. To change from a test address, sign in with your password after setting up Gmail and use Change email.

**Exercise the flow**

1. Sign out and open [Forgot password?](http://127.0.0.1:8765/accounts/forgot-password/). Enter the verified email. Only verified, active accounts receive a reset message. The page gives the same response for an unknown email.
2. Enter the most recent code within 5 minutes in the same browser. Resend becomes available after 30 seconds. Five failed attempts invalidate the code. There is a limit of five requests per address and purpose in 15 minutes.
3. Enter and confirm a different password within five minutes of verification. Sign in with it. Check that the old password fails, other sessions require sign-in again and the code cannot be reused.
4. The password change notification after a reset has no code. Real delivery requires the configured sender. Tests use a private temporary folder or a simulated transport.

## Troubleshooting

- **No open games** — Clear filters, check the local date and run the fresh-sample command. The old match URL still points to the old record.
- **Port unavailable** — Set `$env:PM_PORT='8770'` in PowerShell, run `.\START.cmd` in that shell and replace 8765 in links with 8770.
- **Login or CSRF error** — Refresh after changing accounts. Use separate browser profiles. Allow JavaScript, session storage and cookies on the loopback address.
- **Python unavailable** — Install Python 3.11 with the Windows launcher. Rebuild the environment as shown in README.md if the project moved.
- **PostgreSQL skipped** — Run `.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt` on Windows x64 with Python 3.11, then repeat TEST.cmd. If your PC blocks the temporary server, use the separate PostgreSQL instructions.
- **No lock after cutoff** — Keep START.cmd running or execute `.\.venv\Scripts\python.exe manage.py lock_due`. The server enforces the deadline on all bookings, including when the worker is delayed.

## 10. Player lineup

1. Host a new game with six players. Select **Open to all** and enter two women and three men. Check that the preview of unshared players says one.
2. In another browser, use **Find a game → Players → Women playing**. Check the match card and **Who’s playing** on its detail page before joining. **Women only** filters on the host’s rule, so this open game does not appear there.
3. Join as a group of two and optionally report one woman and one man with their permission. The totals should become three women, four men and one unshared spot. Use **Update my group’s lineup** to clear both counts. The original totals return with three unshared spots.
4. Try a women-only or men-only match. Confirm eligibility when requesting an invitation or joining. Counts remain optional. A group can never report more players than it booked.
5. A game with no reports shows **Lineup not shared**. Never assume that all confirmed players belong to a particular group from the match label alone.

## 11. Traffic protection

From the project folder run `.\.venv\Scripts\python.exe manage.py test matches.tests.test_traffic -v 2`. This uses simulated time, an in-memory gate and Django test clients. It sends no network load.

- With the clock frozen and each admitted slot released immediately, 100,000 read attempts from one address admit 36 and reject 99,964 with 429. The distinct-source test starts fresh, admits 60 and refuses 99,940 with 503. No simulated requests wait in a network queue.
- A separate test holds the first five slots during 12 simultaneous attempts. Seven receive 503. The guard releases slots even on exceptions. Rejected booking and receipt requests must not access the database.
- To test real row locking on a temporary PostgreSQL database, run `.\.venv\Scripts\python.exe scripts\check_postgres.py` with the optional test dependencies. Two players compete for the tenth place. One booking succeeds with 201 and the other gets 409. The confirmed total must stay at ten.

See [traffic controls and capacity](docs/02-Operations.md#4-traffic-controls-and-capacity). These are correctness tests. They cannot predict network throughput, latency or protection from a large distributed attack.

## 12. Settlement and refunds

Use fictional data in a disposable database. The Chrome walkthrough uses a temporary database. Never send a real transfer during a demo.

1. Open **Find a game** and choose four players. Check both size selectors after opening a result. Host the same time in another tab or join a second match that overlaps. The second commitment must fail. An adjacent slot may start at the exact end.
2. Choose **Waitlists** to see games where your group cannot fit yet. Choose your size and accept automatic booking with the displayed price cap. Have a guest leave before cutoff. Eligible groups are considered in request order and must fit together. An ordinary invitation request remains unbooked.
3. Try the same image twice when hosting or replacing one file. Expect an error. Different images still need a human check. A confirmed guest can report suspect proof from **Contact & directions**. Staff can review the report event in Django admin.
4. After cutoff open **View settlement**. A guest can submit a transaction reference and a redacted screenshot. The host can request a correction or confirm receipt. Test **Undo receipt** for a mistaken manual confirmation. Check another guest cannot see the screenshot.
5. Open **My games → History** after the end. Verify reviews work and the old receipt and directions have closed. An unsettled guest can still message the host privately from settlement. This new thread does not include the earlier match chat. A host who omitted their UPI ID can add it there once.
6. For a direct payment dispute, the player reports the issue and the host can approve a full refund. The host must actually send the money back, enter a reference and let the player confirm the credit. A correction request moves no money. After cutoff but before play ends, **Manage → Emergency cancellation** cancels play, waives unpaid balances and starts refunds for paid groups.
7. Use **My games → History → cancelled match → Payments & refunds** to track the result. A direct transfer already made but not acknowledged can still be submitted for review. A provider refund marked failed needs operator review.

### Optional provider checks

Direct UPI remains available by default. The optional Razorpay adapter is for one designated host who owns the merchant account. Never assign someone else's host ID or share credentials. Seeded demo games are excluded. Provider charges may apply.

- For a dedicated non-production database, set environment variables PM_RZP_HOST to the numeric host user ID, PM_RZP_KEY to that merchant's test key ID and PM_RZP_SECRET to its test secret. Restart PlayMerge. Use a new non-demo match and confirm **Razorpay test mode** appears. Keep secrets out of source and screenshots.
- A player requests a link from settlement. The worker creates or looks up the link and checks for one matching captured INR payment. The UI updates after worker reconciliation. Test a cancellation and verify the payment and full refund independently in the provider test dashboard. API tests use mock responses and cannot validate merchant activation.
- Live keys require production settings and explicit PM_RZP_LIVE=1. Use a separate database for test payments. In production schedule manage.py lock_due regularly. Keep merchant credentials stable while payments or refunds are pending. A timeout or mismatched amount must not be treated as success. Review pending cases in the merchant dashboard before retrying.
- See [Razorpay Payment Links](https://razorpay.com/docs/api/payments/payment-links) and [normal refunds](https://razorpay.com/docs/api/refunds/create-normal). See sections 8 and 9 above for WhatsApp and Gmail setup.
