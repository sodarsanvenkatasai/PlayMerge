# PlayMerge implementation reference

## 0. Execution Flow Diagram

```mermaid
flowchart TD
  Home["GET / redirects /matches/"] --> List["GET /matches/?city=Hyderabad&seats=4<br/>#filters id_city id_date id_seats id_players"]
  List --> Search["Filters → search<br/>state OPEN, hidden=False, cutoff_at gt now,<br/>confirmed lte F(capacity) minus seats<br/>city=slugify(city), starts_at in IST day, order starts_at,id"]
  Search --> Page["matches/list.html · matches, filters, page_obj, query, filtered<br/>#results a#match-id"]
  Search --> Audience["players ALL / WOMEN / MEN → filter audience · WITH_WOMEN / WITH_MEN / MIXED → reported totals gt 0"]
  Audience --> Totals["with_lineup · Sum bookings__women, bookings__men where status CONFIRMED<br/>unreported = confirmed minus women_total minus men_total"]
  Totals --> Page
  Totals --> Detail
  Totals --> Host
  Create --> Type["#id_audience, #id_women, #id_men · counts bounded by host_size → host booking"]
  Detail --> EditCounts["summary.before and mine → .edit-lineup form[data-command=lineup] · booking_id women men → POST /api/matches/{id}/lineup/"]
  EditCounts --> API
  Page --> Layout[".view-select button[data-layout] → #results toggles list-layout<br/>pm-layout local preference · aria-pressed · same server query"]
  Auth --> SignupEmail["POST /accounts/signup/ · SignupForm #id_recovery_email required"]
  Settings --> LinkEmail["GET or POST /accounts/email/ · LinkForm #id_email and #id_password · personal account only"]
  Auth --> Forgot[".forgot-link → GET or POST /accounts/forgot-password/ · EmailForm #id_email"]
  Forgot --> Lookup["RecoveryEmail.filter address · normalized email → user_id or empty"]
  Lookup --> Challenge["EmailChallenge UUID · address_key + purpose · attempts · sent_at · digest<br/>session email_challenge · transaction.on_commit → mailbox.send for eligible users"]
  SignupEmail -->|valid form| SignupSaved["Atomic User save + Preferences.update_or_create user, pending_email · no code"]
  SignupSaved -->|redirect /accounts/login/| Auth
  LinkEmail -->|password verified| Delivery{"No SMTP for a real inbox?"}
  Delivery -->|yes| Pending["Preferences.update_or_create user, pending_email · no code → /accounts/settings/"]
  Pending -->|can_verify_pending · Verify email| LinkEmail
  Delivery -->|no| Challenge
  Challenge --> CheckCode["GET or POST /accounts/verify-email/ · #id_code · step, channel, address, wait, expired, link_mode<br/>session-bound row · five attempts · 5 min"]
  CheckCode -->|button data-wait · action resend after 30 s| Challenge
  CheckCode -->|link| Verified["RecoveryEmail.update_or_create by user · clear Preferences.pending_email → /accounts/settings/ or /accounts/login/"]
  CheckCode -->|reset| Grant["approved_at + new digest → /accounts/new-password/ · 5 min"]
  Grant --> ChangePassword["#id_new_password1 and #id_new_password2 · NewPasswordForm.save · retire challenges → /accounts/login/"]
  Auth --> Reveal["button.reveal → aria-controls field id · toggles password display locally"]
  Page --> Detail["GET /matches/{id}/ · visible(user).get(pk=id)<br/>match, summary, mine, host, sizes, cap_inr,<br/>can_join, interest, all_sizes, reason"]
  Auth["/accounts/login/<br/>POST session + CSRF · PlayerLogin ignores next"] --> Mine["GET /me/ · hosted, joined, invitations, history<br/>#invitations a → match details"]
  Mine --> Detail
  Mine --> Host
  Page --> Create["GET /matches/new/ · form<br/>#publish-form → POST /matches/new/"]
  Create --> Publish["ScheduleForm · host_size lt capacity<br/>get_or_create(host,request_id) + Booking + Event<br/>303 Location /matches/{id}/"]
  Publish --> Detail
  List --> Size["form.page-size select#limit + Apply → GET /matches/?limit=6, 12 or 24<br/>per_page → Paginator, page_obj, query; default 12"]
  Host --> EditExtras["GET or POST /matches/{id}/host/meetup/ · OPEN or LOCKED<br/>meeting_form #id_upi_id, proof_form #id_proof #id_payment_picture #id_share_payment, has_proof, proof_version → Meetup and Proof"]
  Detail --> Active["Confirmed roster in OPEN or LOCKED → #meetup · meeting"]
  Active --> Directions["#map-link → Maps pin or search · #directions → Google Maps dir destination"]
  Active --> Proof["#proof-link → GET /matches/{id}/proof/ · Proof by match, private JPEG"]
  Active --> Picture["#payment-picture-link → GET /matches/{id}/payment-picture/ · roster leader, payment_jpeg present and host or share_payment"]
  Active --> Box["meeting.authority_name, meeting.authority_phone → #call-authority → tel link when supplied"]
  Active --> Phone["Guest #my-contact → /matches/{id}/contact/ · guest, form<br/>POST saves or clears Booking.contact_phone and contact_whatsapp"]
  Phone --> Host
  Ledger --> Pay["Unpaid guest Due, saved upi_id → payment.qr and #upi-pay<br/>upi://pay am = amount_paise / 100 · #copy-upi copies ID"]
  Ledger --> Reviews["COMPLETED → /matches/{id}/reviews/ · rows, stars, received<br/>POST player, score, comment → update_or_create match, author, player"]
  Auth --> Settings["/accounts/settings/ · shared, available, recovery_address, number, verify_number, unread_alerts"]
  Settings --> InboxLink["Open alerts → GET /me/alerts/"]
  Settings --> Wa["#wa-number → send_phone → Verify · #wa-code → verify_phone<br/>Preferences.whatsapp_number after approval"]
  Write --> Inbox["Alert by user → /me/alerts/ · items · POST sets seen=True"]
  Inbox --> Send["deliver_alerts → queued alerts for verified subscribers → Twilio template"]
  Create --> Meet["meeting_form · #id_address #id_map_pin #id_phone #id_whatsapp #id_authority_name #id_authority_phone<br/>Meetup created in publish transaction"]
  Host --> Edit["#edit-meetup → GET or POST /matches/{id}/host/meetup/<br/>match, meeting_form · #meetup-form · host=user, state OPEN or LOCKED<br/>select_for_update · Meetup.update_or_create · record meetup → host"]
  Detail --> Private["summary.mine and state OPEN or LOCKED<br/>meeting = Meetup.objects.filter(match=match).first() formatted for #meetup"]
  Private --> Maps["#map-link → supplied Google Maps URL or maps/search query<br/>#call-host → tel, #whatsapp → wa.me if enabled"]
  Private -->|#message-host| Chat
  Host -->|".chat-link"| Chat
  Chat["GET or POST /matches/{id}/chat/{booking_id}/<br/>match, booking, host, other, lines, form · #chat-form"]
  Chat --> GateChat["OPEN or LOCKED · roster(match).filter(is_host=False,pk=booking_id)<br/>host or leader=user · recheck under match lock before insert"]
  GateChat --> Thread["#thread · booking.chat.select_related(sender).order_by(-id) latest 100<br/>POST redirects to chat · GET every 5 seconds while visible"]
  Detail --> Poll["GET /api/matches/{id}/ every 10s<br/>version, before, vacancies, mine → #notice or reload"]
  Detail --> Guest["#party-size + #cap → #join bookings<br/>#suggest interests · withdraw · #leave leave"]
  Detail --> Host["#manage → /matches/{id}/host/<br/>host_id=user.pk · bookings, interests, suggestions, match, now"]
  Host --> Optim["ACTIVE excluding confirmed leader IDs, order by id<br/>choose(vacancies, offers) → #groups and #invite<br/>invites with interest_ids and version"]
  Host --> Actions["#cancel cancel · #lock lock"]
  Guest --> API["POST /api/matches/{id}/{action}/<br/>session, X-CSRFToken, JSON request_id UUID"]
  Optim --> API
  Actions --> API
  API --> Tx["atomic · Match.objects.select_for_update().get(pk=pk)<br/>Command lookup by match,actor,request_id"]
  Tx --> Old{"Same action and payload<br/>already committed?"}
  Old -->|yes| Replay["Return stored result, no seat change"]
  Old -->|no| Gate["Check authorization, time, state and capacity<br/>bookings require confirmed + size lte capacity"]
  Gate -->|invalid| Error["Rollback → JSON code and message → #notice"]
  Gate -->|valid| Write["Update booking or interest, record Event and version on mutation<br/>store Command → commit → reload current URL"]
  Worker["start.py every 30s or manage.py lock_due<br/>filter state OPEN, cutoff_at lte now"] --> Lock["lock_roster under same match lock<br/>CONFIRMED order -is_host,id · split<br/>bulk_create Due, expire outstanding requests"]
  Gate -->|lock| Lock
  Lock --> Ledger["GET /matches/{id}/settlement/<br/>booking leader with Due + LOCKED, COMPLETED or emergency CANCELLED<br/>match, dues, is_host, outstanding, now · #ledger"]
  Detail --> Ledger
  Ledger -->|".paid receipts or #finish complete"| API
  Worker --> Ended{"LOCKED and ends_at lte now"}
  Ended -->|yes| Finish["COMPLETED · clear guest phones · /me/ history · reviews"]
  Gate -->|bookings| Account["Lock leader account · test confirmed OPEN or LOCKED bookings where starts_at lt end and ends_at gt start"]
  Account -->|free| Write
  Gate -->|leave| Queue["Pending interests with auto_cap equal to cap_paise in ID order · check whole group and account"]
  Queue --> Write
  Gate -->|emergency| Rain["cutoff_at lte now lt ends_at · cancel bookings · paid guest dues refund DUE"]
  Rain --> Ledger
  Ledger --> Action["POST /matches/{id}/settlement/{booking_id}/ · revision and action · host or owning leader only"]
  Action --> Evidence["GET /matches/{id}/settlement/{booking_id}/screenshot/ · private evidence"]
  Action --> ChatPay["GET or POST /matches/{id}/settlement/{booking_id}/chat/ · needs_chat · payment_only"]
  Action --> Provider["Worker reconciles gateway_ref with matching provider capture or refund status"]
```

## 1. Reading the source

Use `config/urls.py` and `matches/urls.py` for URL resolution, `matches/views.py` for HTML contexts, `matches/api.py` for JSON validation, `matches/selectors.py` for read queries, `matches/services.py` for transactions and `matches/rules.py` for pure functions. Braces above represent a numeric primary key or one action. On the first sample, `/matches/1/host/` and `/api/matches/1/suggestions/` are working host routes. Every route uses its trailing slash.

The global template loads base.css, site.js, local Outfit and DM Sans fonts, and SVG symbols. The match finder and account poster share stadium.html. The CSS uses navy, blue and yellow, with mint badges for openings and warm badges for the last two spots. The default grid runs three columns above 1050px, two down to 761px and one below. Compact list rows switch to two internal columns at 870px. Sign-in and sign-up use a stacked layout at 760px. The graphic animates on entry only when motion is enabled. The header has stacking level 3, the skip link 5. The main title scales from 34px to 46px with separate poster and hero rules. The browser computes previews but only the server changes counts or amounts.

## 2. HTTP contract

Read `GET /api/matches/1/` for public totals, deadline and the caller's own booking. `GET /api/matches/1/suggestions/` requires the host. On POST use the exact action suffix, a session cookie, the page CSRF token as `X-CSRFToken` and `Content-Type: application/json`. Include a fresh `request_id` UUID for each new intention. Retry an uncertain submission with its original ID and payload.

| Suffix after /api/matches/1/ | Fields besides request_id | Result and restrictions |
|---|---|---|
| bookings/ | size, accepted_cap_paise, optional women and men, eligibility for restricted matches | 201, entire group, sufficient room, no other booking for this leader |
| lineup/ | booking_id, women, men | Confirmed leader edits only their own group before cutoff. Set both to zero to clear the report |
| interests/ | size, eligibility for restricted matches | 201, one active or invited request per leader. Allowed while full via the link |
| withdraw/ | interest_id | Withdraw caller's pending request |
| invites/ | interest_ids array, version | Host only. Current version, active requests, combined size must fit |
| leave/ | booking_id | Release caller's complete guest booking before cutoff |
| cancel/ | reason, 1–200 characters | Host cancels before cutoff. Confirmed groups see the reason |
| emergency/ | reason | Host cancels from cutoff until the scheduled end and starts refunds |
| report/ | reason | Confirmed guest flags a host receipt before play ends |
| lock/ | None | Host can freeze the roster once the deadline passes |
| receipts/ | booking_id | Host records a guest payment after locking, including after completion |
| complete/ | None | Host finishes a locked match after its end |

Example body for `POST /api/matches/1/bookings/` on an untouched sample as neha

```json
{"request_id":"35b57e8b-46da-4406-9b6c-441ae3f64370","size":2,"accepted_cap_paise":33334}
```

A successful fresh booking returns 201 with `booking_id`, `size`, `confirmed`, `vacancies`, `version` and `state`. Another group of three would then receive 409 GROUP_TOO_LARGE. Errors have `code` and `message`. Expect 400 for malformed input, 401 for missing login on protected API reads, 403 for CSRF or permissions, 404 for missing resources, 405 for a wrong method, 409 for a state conflict, 422 for incorrect fields and 429 for throttling. Django can reject CSRF before the action is reached.

## 3. Data and rules

| Record | What survives a restart |
|---|---|
| Match | Host, original payload and publish UUID, venue, time, count, capacity, amount, state, visibility and version |
| Booking | Leader, size, host flag, price cap, status and timestamps. One confirmed group per account per game |
| Interest | Size and leader. ACTIVE → INVITED → FULFILLED, WITHDRAWN or EXPIRED |
| Due | One frozen integer-paise amount per confirmed booking, payment flag, timestamp and recording user |
| Command | Successful response and payload keyed by match, actor and UUID. Same key with different input fails |
| Event | One entry per version for publication, changes and moderation. Failed operations roll back |

- One account represents a group. Individual friends need no account. Two different leaders could count the same real person. The host must verify attendance.
- A match is OPEN until frozen or cancelled. Full is derived from count. Guests can leave before cutoff even when full. LOCKED can become COMPLETED. CANCELLED is terminal. Hidden listings leave public search and block new joins. Existing participants retain access.
- Start must be more than an hour away and duration 30–240 minutes. Capacity is 2–30. At least one original player and one vacancy are required. Total ₹1–₹100,000. The cutoff is exactly 60 minutes before start.
- The maximum accepted price is ceil(total paise / original group). For ₹2,000 and six original players the cap is 33,334 paise. The displayed average is rounded. At lock, divmod(total, confirmed) determines a base price and the number of seats receiving one extra paise. Host seats come first, then booking ID. Six plus three gives ₹1,333.34 and ₹666.66. Six plus two plus two gives ₹1,200, ₹400 and ₹400.
- To recommend groups, scan active candidates by ID and update reachable seat totals in descending order. Each group is used once. Maximize the number filled and break ties by lexicographically earliest tuple of IDs. Invitations hold zero places. Confirming a booking rechecks the current capacity and resolves that leader's request.
- PostgreSQL locks the parent match row inside a transaction. SQLite uses IMMEDIATE transactions and serializes writers. Neither the browser estimate nor the polling interval is part of the integrity check.

## 4. Evidence for a demo

Show the two-pair suggestion, both confirmations, the change after one pair leaves and the frozen ledger. Then run `TEST.cmd`. The five PostgreSQL concurrency tests use separate connections, synchronized threads and real commits. The optimizer test compares the result against all subsets across 2,304 inputs. See [TESTING.md](../TESTING.md) for the scenario and the optional Chrome run.

Suggested résumé wording after you have run and understood the code — Built a Django and JavaScript box-cricket platform for group bookings, vacancy matching and cost sharing. Verified concurrent PostgreSQL joins, retry handling and exact cost allocation with automated tests.

## 5. Contact and directions

The public page shows venue, area and city. Full addresses, map links, required host mobile and required box authority name and mobile are in a separate Meetup row. The publication record stores a keyed digest for retry comparison. The summary API and event log omit contact fields. Each confirmed non-host booking has an independent message thread with the host. A different guest, an invitation holder or a former participant cannot access that thread. Rejoining creates a new thread. Ending or cancelling the game closes player access. Records remain in the database. Account access restrictions cannot retract information someone already copied.

The shared meeting_card.html partial is loaded by the detail and host templates. meetup_fields.html serves publication and editing. base.css styles .contact-actions as wrapping links, the .single panel to 660px, .thread to 46vh with scrolling, and .bubble.own with a separate background. site.js responds to local WebSocket change notices, polls only on a visible conversation and preserves unfinished messages. The ordinary match page still refreshes on version changes. Refresh My games to see the current message totals.

## Participant features

The base template loads connect.css after base.css. It adjusts the pager, quick actions, payment images, alerts, reviews and compact breakpoints. The 540px and 375px rules reduce spacing on narrow screens. Access is checked in the views independently of button visibility.

- Receipt images are decoded, resized and saved as JPEG in Proof. A confirmed group leader can open them during OPEN and LOCKED. The host must supply a receipt and may replace it during these states. Proof.payment_jpeg holds a required separate payment picture. Only hosts can view it until they enable share_payment. Hosts can replace the payment picture. Older matches without a payment picture require one on the next contact edit. Both images are limited to 5 MB each and 16 megapixels. The app does not verify their contents or update the settlement ledger from them.
- Contact sharing is scoped to a booking and cleared when the guest leaves or the match ends. The host can supply a [Google Maps URL](https://developers.google.com/maps/documentation/urls/get-started) or coordinates. Private phone links and provider subscriptions are independent.
- [UPI intent](https://developers.google.com/pay/india/api/android/in-app-payments) starts a payment outside PlayMerge. Direct UPI requires host confirmation. A configured merchant checkout uses provider reconciliation. The payee ID cannot change after locking once set.
- A confirmed leader may rate each other leader once per completed game. The reviews page aggregates scores by recipient across games. Comments are available to the author and recipient.
- Login uses the Django username and password form. See TESTING.md sections 7 and 8 for notification preferences and optional WhatsApp delivery.

## Match audience and confirmed players

The audience is fixed at publication. ALL is open to all and is the default for existing games. WOMEN and MEN require an explicit eligibility value of 1 on bookings and interest requests. This is self-confirmation. No gender is inferred from a name or profile.

Optional women and men counts must be nonnegative integers and their sum cannot exceed the booking size. The service rejects counts that conflict with a restricted match. Only public match totals appear on the cards and detail page. The logged-in leader can edit their own group through the match page while bookings are open. Share counts only with consent, since changes to small groups may be identifiable. Leaving or cancelling clears the corresponding counts.

The shared lineup.html partial renders the audience and reported numbers. connect.css adjusts the search grid, labels, totals and two-column count inputs. site.js reports the remaining unshared count and checks the group size before submission. The API rechecks under the match lock. The polling version changes after an edit.
