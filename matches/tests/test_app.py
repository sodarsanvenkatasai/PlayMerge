from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from matches.models import Booking, Command, Due, Match
from matches.services import close_due, execute, publish


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class PlayMergeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.host, self.a, self.b, self.c = [
            User.objects.create_user(name)
            for name in ["captain", "player1", "player2", "player3"]
        ]
        self.start = (timezone.localtime() + timedelta(days=2)).replace(
            hour=18, minute=0, second=0, microsecond=0
        )
        self.args = {
            "request_id": uuid4(),
            "city": "hyderabad",
            "area": "Madhapur",
            "venue": "Test Turf",
            "starts_at": self.start,
            "ends_at": self.start + timedelta(hours=2),
            "capacity": 10,
            "host_size": 6,
            "total_inr": Decimal(2000),
        }
        self.m = publish(self.host, self.args)
        self.api = f"/api/matches/{self.m.pk}/"
        self.url = f"/matches/{self.m.pk}/"

    def send(self, user, action, status=200, **params):
        self.client.force_login(user)
        params.setdefault("request_id", str(uuid4()))
        res = self.client.post(self.api + action + "/", params, content_type="application/json")
        self.assertEqual(res.status_code, status, res.content[:500])
        self.m.refresh_from_db()
        return res.json()

    def book(self, user, n, status=201, **extra):
        return self.send(user, "bookings", status, size=n, accepted_cap_paise=33334, **extra)

    @override_settings(PM_MAIL_TEST=True)
    def test_accounts(self):
        data = {
            "username": "demo_player",
            "recovery_email": "demo-player@example.test",
            "password1": "SaferExample$1",
            "password2": "SaferExample$1",
        }
        self.assertRedirects(
            self.client.post("/accounts/signup/", data), "/accounts/verify-email/"
        )
        self.assertRedirects(
            self.client.post(
                "/accounts/login/",
                {"username": data["username"], "password": data["password1"]},
            ),
            "/me/",
        )
        self.assertRedirects(self.client.post("/accounts/logout/"), "/matches/")
        self.assertEqual(self.client.get("/matches/new/").status_code, 302)

    def test_browse_and_search(self):
        self.assertRedirects(self.client.get("/"), "/matches/")
        self.assertContains(
            self.client.get(
                "/matches/", {"city": "Hyderabad", "seats": 4, "date": self.start.date()}
            ),
            "Test Turf",
        )
        for args in (
            {"seats": 5},
            {"city": "Delhi"},
            {"date": (self.start + timedelta(days=1)).date()},
        ):
            self.assertNotContains(self.client.get("/matches/", args), "Test Turf")
        self.assertContains(self.client.get(self.url), "Sign in to join")
        self.assertEqual(self.client.get(self.api).json()["cap_paise"], 33334)
        self.assertEqual(self.client.get(self.api + "suggestions/").status_code, 401)

    def test_schedule_validation_and_replay(self):
        self.client.force_login(self.host)
        form = dict(
            self.args,
            request_id=str(uuid4()),
            starts_at=self.start.strftime("%Y-%m-%dT18:00"),
            ends_at=self.start.strftime("%Y-%m-%dT20:00"),
            total_inr="2000.01",
            address="Test Block, Gate 1",
        )
        for overrides in (
            {"host_size": 10},
            {"total_inr": "0.99"},
            {"ends_at": form["starts_at"]},
            {"starts_at": "2000-01-01T10:00"},
            {"capacity": 31},
        ):
            self.assertContains(
                self.client.post("/matches/new/", dict(form, **overrides)), "errorlist"
            )
        for _ in range(2):
            self.assertEqual(self.client.post("/matches/new/", form).status_code, 303)
        self.assertEqual(Match.objects.count(), 2)
        self.assertContains(
            self.client.post("/matches/new/", dict(form, capacity=11)), "already used"
        )

    def test_ownership_and_duplicate(self):
        self.book(self.host, 1, 409)
        entry = self.book(self.a, 3)
        self.book(self.a, 1, 409)
        self.assertEqual(self.book(self.b, 3, 409)["vacancies"], 1)
        self.send(self.b, "leave", 404, booking_id=entry["booking_id"])
        self.send(self.b, "cancel", 403, reason="not my game")
        self.assertEqual(self.client.get(self.url + "host/").status_code, 403)
        self.assertEqual(self.client.get(self.api + "suggestions/").status_code, 403)
        self.send(self.a, "leave", booking_id=entry["booking_id"])
        self.assertEqual(self.m.confirmed, 6)
        self.book(self.b, 4)
        self.assertNotContains(self.client.get("/matches/"), "Test Turf")

    def test_replay(self):
        key = str(uuid4())
        self.assertEqual(
            self.book(self.a, 2, request_id=key), self.book(self.a, 2, request_id=key)
        )
        self.assertEqual(self.book(self.a, 1, 409, request_id=key)["code"], "KEY_REUSED")
        self.assertEqual(Command.objects.count(), 1)
        self.assertEqual(self.m.confirmed, 8)

    def test_malformed_and_csrf(self):
        url = self.api + "bookings/"
        secure = Client(enforce_csrf_checks=True)
        secure.force_login(self.a)
        self.assertEqual(secure.post(url, {}, content_type="application/json").status_code, 403)
        self.client.force_login(self.a)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {}).status_code, 400)
        for bad in ("[]", "{}", "broken"):
            self.assertEqual(
                self.client.post(url, bad, content_type="application/json").status_code, 400
            )
        for bad in (True, 0, -1, 1.5, "2", 31):
            self.book(self.a, bad, 422)
        self.send(self.a, "bookings", 409, size=1, accepted_cap_paise=20000)
        self.assertEqual(self.m.confirmed, 6)

    def test_request_invite_and_withdraw(self):
        ids = [
            self.send(user, "interests", 201, size=n)["interest_id"]
            for user, n in [(self.a, 3), (self.b, 2), (self.c, 2)]
        ]
        self.client.force_login(self.host)
        self.assertEqual(
            self.client.get(self.api + "suggestions/").json()["interest_ids"], ids[1:]
        )
        self.assertContains(self.client.get(self.url + "host/"), "Invite suggested groups")
        self.send(self.host, "invites", 409, interest_ids=ids, version=self.m.version)
        self.send(self.host, "invites", 409, interest_ids=ids[1:], version=1)
        self.send(self.host, "invites", interest_ids=ids[1:], version=self.m.version)
        self.assertEqual(self.m.confirmed, 6)
        self.client.force_login(self.b)
        self.assertContains(self.client.get("/me/"), "Invited")
        self.book(self.b, 2)
        self.send(self.c, "withdraw", interest_id=ids[2])
        self.assertEqual(self.m.interests.get(leader=self.b).status, "FULFILLED")

    def test_cancel(self):
        self.book(self.a, 1)
        self.send(self.host, "cancel", reason="Closed for rain")
        self.assertEqual(self.m.confirmed, 0)
        self.assertContains(self.client.get(self.url), "Closed for rain")
        self.book(self.b, 2, 409)
        self.assertNotContains(self.client.get(self.url), "Closed for rain")
        self.assertFalse(Due.objects.exists())

    def test_hidden_and_leave(self):
        first = self.book(self.a, 2)
        Match.objects.filter(pk=self.m.pk).update(hidden=True)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.book(self.b, 1, 404)
        self.send(self.a, "leave", booking_id=first["booking_id"])
        self.assertEqual(self.m.confirmed, 6)

    def test_cutoff_and_ledger(self):
        b = self.book(self.a, 3)
        self.send(self.host, "lock", 409)
        self.send(self.host, "receipts", 409, booking_id=b["booking_id"])
        with patch("matches.services.timezone.now", return_value=self.m.cutoff_at):
            self.book(self.b, 1, 409)
            self.send(self.a, "leave", 409, booking_id=b["booking_id"])
            self.send(self.host, "cancel", 409, reason="Too late")
            self.assertEqual(close_due(), 1)
            self.assertEqual(close_due(), 0)
            self.send(self.host, "complete", 409)
        self.assertEqual(sum(Due.objects.values_list("amount_paise", flat=True)), 200000)
        self.assertEqual(Due.objects.get(booking_id=b["booking_id"]).amount_paise, 66666)
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(self.url + "settlement/").status_code, 403)
        self.send(self.a, "receipts", 403, booking_id=b["booking_id"])
        self.assertEqual(len(self.client.get(self.url + "settlement/").context["dues"]), 1)
        with patch("matches.services.timezone.now", return_value=self.m.ends_at):
            self.send(self.host, "complete")
        for _ in range(2):
            self.send(self.host, "receipts", booking_id=b["booking_id"])
        self.assertEqual(self.m.events.filter(kind="receipts").count(), 1)
        self.assertEqual(self.client.get(self.url + "settlement/").context["outstanding"], 0)

    def test_demo_commands(self):
        from io import StringIO

        from django.core.management import call_command
        from django.core.management.base import CommandError

        self.host.set_password("PitchDemo!42")
        self.host.save()
        out = StringIO()
        for _ in range(2):
            call_command("seed_demo", stdout=out)
        samples = Match.objects.filter(publish_payload__demo=True)
        self.assertEqual(samples.count(), 6)
        with self.assertRaises(CommandError):
            call_command("demo_settle", self.m.id, stdout=out)
        sample = samples.get(venue="Madhapur Turf")
        call_command("demo_settle", sample.id, stdout=out)
        sample.refresh_from_db()
        self.assertEqual(sample.state, "LOCKED")
        call_command("audit_games", stdout=out)
        self.assertIn("ledgers agree", out.getvalue())

    def test_atomic_rollback(self):
        with (
            patch("matches.services.record", side_effect=RuntimeError),
            self.assertRaises(RuntimeError),
        ):
            execute(
                self.a, self.m.pk, "bookings", {"size": 2, "accepted_cap_paise": 33334}, uuid4()
            )
        self.m.refresh_from_db()
        self.assertEqual(self.m.confirmed, 6)
        self.assertEqual(Booking.objects.count(), 1)
        self.assertFalse(Command.objects.exists())

    def set_meetup(self):
        self.client.force_login(self.host)
        res = self.client.post(
            self.url + "host/meetup/",
            {
                "phone": "+91 98765 43210",
                "whatsapp": "on",
                "address": "Private gate 27, West Road",
                "map_pin": "17.445, 78.391",
            },
        )
        self.assertRedirects(res, self.url + "host/")
        self.m.refresh_from_db()

    def test_contact_visibility_and_booking_lifecycle(self):
        self.set_meetup()
        self.assertNotIn("9876543210", str(self.m.publish_payload))
        self.assertNotIn("9876543210", str(self.m.events.last().details))
        self.client.logout()
        for url in (self.url, self.api, "/matches/"):
            response = self.client.get(url)
            self.assertNotContains(response, "Private gate 27")
            self.assertNotContains(response, "9876543210")
        req = self.send(self.a, "interests", 201, size=1)
        self.send(
            self.host, "invites", interest_ids=[req["interest_id"]], version=self.m.version
        )
        self.client.force_login(self.a)
        self.assertNotContains(self.client.get(self.url), "Private gate 27")
        self.assertEqual(
            self.client.post(
                self.url + "host/meetup/", {"address": "Overwrite gate"}
            ).status_code,
            404,
        )
        b = self.book(self.a, 1)
        page = self.client.get(self.url)
        for value in (
            "tel:+919876543210",
            "https://wa.me/919876543210",
            "17.445%2C78.391",
            "Private gate 27",
        ):
            self.assertContains(page, value)
        self.assertNotContains(self.client.get(self.api), "9876543210")
        self.send(self.a, "leave", booking_id=b["booking_id"])
        self.assertNotContains(self.client.get(self.url), "Private gate 27")

    def test_map_validation_and_opt_in(self):
        self.client.force_login(self.host)
        url = self.url + "host/meetup/"
        fields = {"address": "Private Gate A & B", "phone": "9876543210"}
        for extra in [
            {"map_pin": "https://www.google.com.invalid/maps/x"},
            {"map_pin": "https://maps.app.goo.gl@invalid.example/foo"},
            {"map_pin": "91.1,78.1"},
            {"map_pin": "javascript:alert(1)"},
            {"phone": "555"},
            {"whatsapp": "on", "phone": ""},
        ]:
            self.assertContains(self.client.post(url, {**fields, **extra}), "errorlist")
        self.assertRedirects(self.client.post(url, fields), self.url + "host/")
        page = self.client.get(self.url)
        self.assertContains(page, "Private+Gate+A+%26+B")
        self.assertNotContains(page, "wa.me/")
        self.assertRedirects(
            self.client.post(
                url,
                {
                    "address": "Door 1, new entrance",
                    "map_pin": "https://maps.app.goo.gl/TestLink123",
                },
            ),
            self.url + "host/",
        )
        page = self.client.get(self.url)
        self.assertContains(page, "https://maps.app.goo.gl/TestLink123")
        self.assertNotContains(page, "tel:")

    def test_private_message_threads(self):
        one = self.book(self.a, 1)["booking_id"]
        two = self.book(self.b, 1)["booking_id"]
        url = self.url + f"chat/{one}/"
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {"text": "Other guest"}).status_code, 404)
        self.client.force_login(self.a)
        self.assertRedirects(self.client.post(url, {"text": "Near <gate>?"}), url)
        self.assertContains(self.client.get(self.url), "Message host")
        self.client.force_login(self.host)
        self.assertContains(self.client.get(url), "Near &lt;gate&gt;?")
        self.assertNotContains(self.client.get(self.url + f"chat/{two}/"), "Near")
        self.assertRedirects(self.client.post(url, {"text": "Go to door 9"}), url)
        self.assertContains(self.client.get(self.url + "host/"), "Messages (2)")
        self.client.force_login(self.a)
        self.assertContains(self.client.get(url), "Go to door 9")
        self.send(self.a, "leave", booking_id=one)
        self.assertEqual(self.client.get(url).status_code, 404)
        next_id = self.book(self.a, 1)["booking_id"]
        self.assertNotContains(self.client.get(self.url + f"chat/{next_id}/"), "Go to door 9")

    def test_locked_and_completed_access(self):
        self.set_meetup()
        booking = self.book(self.a, 1)["booking_id"]
        url = self.url + f"chat/{booking}/"
        with patch("matches.services.timezone.now", return_value=self.m.ends_at):
            self.assertEqual(close_due(), 1)
            self.assertContains(self.client.get(self.url), "Private gate 27")
            self.assertEqual(self.client.get(url).status_code, 200)
            self.send(self.host, "complete")
        self.client.force_login(self.a)
        self.assertNotContains(self.client.get(self.url), "Private gate 27")
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_directions_proof_and_sharing(self):
        import io

        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image

        from matches.models import Proof

        self.client.force_login(self.host)
        url = self.url + "host/meetup/"
        photo = self.url + "proof/"
        opts = {
            "address": "The park, west entrance",
            "map_pin": "17.445,78.391",
            "upi_id": "test@bank",
        }
        invalid = SimpleUploadedFile("x.png", b"bad file")
        self.assertContains(self.client.post(url, {**opts, "proof": invalid}), "readable JPG")
        self.assertFalse(Proof.objects.exists())
        b = io.BytesIO()
        Image.new("RGB", (60, 40)).save(b, "PNG")
        self.assertRedirects(
            self.client.post(
                url, {**opts, "proof": SimpleUploadedFile("test.png", b.getvalue())}
            ),
            self.url + "host/",
        )
        self.client.force_login(self.a)
        self.assertEqual(self.client.get(photo).status_code, 404)
        self.assertNotContains(self.client.get(self.url), "test@bank")
        row = self.book(self.a, 2)
        img = self.client.get(photo)
        self.assertEqual(img["Content-Type"], "image/jpeg")
        self.assertIn("no-store", img["Cache-Control"])
        self.assertContains(self.client.get(self.url), "destination=17.445%2C78.391")
        contact = self.url + "contact/"
        self.assertRedirects(
            self.client.post(contact, {"phone": "9812345678", "whatsapp": "on"}), self.url
        )
        self.client.force_login(self.host)
        self.assertContains(self.client.get(self.url + "host/"), "https://wa.me/919812345678")
        self.book(self.b, 1)
        self.assertNotContains(self.client.get(self.url), "9812345678")
        self.client.force_login(self.a)
        self.assertRedirects(self.client.post(contact, {"action": "remove"}), self.url)
        self.assertFalse(Booking.objects.get(pk=row["booking_id"]).contact_phone)
        self.send(self.a, "leave", booking_id=row["booking_id"])
        self.assertEqual(self.client.get(photo).status_code, 404)
        self.client.force_login(self.host)
        self.client.post(url, {**opts, "delete_proof": 1})
        self.assertFalse(Proof.objects.exists())

    def test_upi_not_paid_on_launch(self):
        self.client.force_login(self.host)
        url = self.url + "host/meetup/"
        opts = {"address": "Test entrance 12", "upi_id": "payee@bank"}
        self.assertContains(self.client.post(url, {**opts, "upi_id": "bad&pa=x"}), "valid UPI")
        self.client.post(url, opts)
        booking = self.book(self.a, 3)
        with patch("matches.services.timezone.now", return_value=self.m.cutoff_at):
            close_due()
        pay = self.url + "settlement/"
        response = self.client.get(pay)
        self.assertContains(response, "upi://pay?pa=payee%40bank")
        self.assertContains(response, "am=666.66")
        self.assertContains(response, "data:image/png;base64,")
        self.assertFalse(Due.objects.get(booking_id=booking["booking_id"]).paid)
        self.client.force_login(self.host)
        self.client.post(url, {**opts, "upi_id": "other@bank"})
        self.assertEqual(Match.objects.get(pk=self.m.pk).meetup.upi_id, "payee@bank")
        self.send(self.host, "receipts", booking_id=booking["booking_id"])
        self.client.force_login(self.a)
        self.assertNotContains(self.client.get(pay), "upi://pay?")

    def test_reviews_follow_final_roster(self):
        from matches.models import Review

        self.book(self.a, 2)
        url = self.url + "reviews/"
        self.assertEqual(self.client.get(url).status_code, 404)
        with patch("matches.services.timezone.now", return_value=self.m.ends_at):
            close_due()
            self.send(self.host, "complete")
        self.client.force_login(self.a)
        self.assertEqual(
            self.client.post(url, {"score": 4, "player": self.a.pk}).status_code, 404
        )
        self.assertEqual(
            self.client.post(url, {"score": 5, "player": self.b.pk}).status_code, 404
        )
        for n in (5, 3):
            self.assertRedirects(
                self.client.post(
                    url, {"score": n, "player": self.host.pk, "comment": "<great>"}
                ),
                url,
            )
        self.assertEqual(Review.objects.count(), 1)
        self.assertEqual(Review.objects.get().score, 3)
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.host)
        self.assertContains(self.client.get(url), "&lt;great&gt;")

    def test_password_sign_in_and_alert_settings(self):
        password = "UniqueTestingPass!22"
        self.a.set_password(password)
        self.a.save()
        for url in ("/accounts/login/", "/admin/login/"):
            form = self.client.get(url).context["form"]
            self.assertEqual(list(form.fields), ["username", "password"])
            self.client.post(url, {"username": self.a.username, "password": "wrong"})
            self.assertNotIn("_auth_user_id", self.client.session)
            data = {"username": self.a.username, "password": password}
            self.assertRedirects(self.client.post(url, data), "/me/")
            page = self.client.get("/accounts/settings/")
            self.assertContains(page, "WhatsApp alerts")
            self.assertContains(page, "Alerts inbox")
            self.client.logout()

    def test_alert_isolation_and_retry(self):
        key = str(uuid4())
        self.book(self.a, 2, request_id=key)
        self.book(self.a, 2, request_id=key)
        self.assertEqual(self.a.game_alerts.count(), 1)
        url = "/me/alerts/"
        self.assertContains(self.client.get(url), "Booking confirmed")
        self.client.post(url)
        self.assertFalse(self.a.game_alerts.filter(seen=False).exists())
        self.assertTrue(self.host.game_alerts.filter(seen=False).exists())
        self.client.force_login(self.b)
        self.assertNotContains(self.client.get(url), "Booking confirmed")

    @override_settings(
        PM_WHATSAPP_ENABLED=True,
        TWILIO_ACCOUNT_SID="test",
        TWILIO_AUTH_TOKEN="test",
        PM_VERIFY_SID="test",
        PM_WHATSAPP_FROM="+910000000000",
        PM_CONTENT_SID="test",
    )
    @patch("matches.alerts.client")
    def test_verified_whatsapp_only(self, provider):
        from matches.alerts import deliver

        self.a.set_password("OnlyForMockedTests!")
        self.a.save()
        self.client.force_login(self.a)
        url = "/accounts/settings/"
        self.client.post(
            url,
            {
                "action": "send_phone",
                "consent": "yes",
                "phone": "9123456789",
                "password": "OnlyForMockedTests!",
            },
        )
        service = provider.return_value.verify.v2.services.return_value
        service.verifications.create.assert_called_once()
        service.verification_checks.create.return_value.status = "approved"
        self.client.post(url, {"action": "verify_phone", "code": "123456"})
        self.book(self.a, 1)
        provider.return_value.messages.create.return_value.sid = "mock123"
        self.assertEqual(deliver(), 1)
        self.assertEqual(deliver(), 0)
        sent = provider.return_value.messages.create
        self.assertEqual(sent.call_args.kwargs["to"], "whatsapp:+919123456789")
        self.assertEqual(self.host.game_alerts.get().delivery, "in_app")
        self.client.post(url, {"action": "disable_alerts"})
        self.assertFalse(self.a.game_preferences.whatsapp_number)

    def test_results_page_size(self):
        for i in range(7):
            publish(self.host, dict(self.args, request_id=uuid4(), venue=f"Turf {i}"))
        self.assertEqual(len(self.client.get("/matches/?limit=6").context["matches"]), 6)
        self.assertEqual(len(self.client.get("/matches/?limit=6&page=2").context["matches"]), 2)
        self.assertEqual(len(self.client.get("/matches/?limit=24").context["matches"]), 8)
        self.assertEqual(self.client.get("/matches/?limit=99999").context["per_page"], 12)

    def test_lineup_totals_and_edits(self):
        self.assertContains(self.client.get(self.url), "Lineup not shared")
        entry = self.book(self.a, 3, women=2, men=1)
        guest = Client()
        self.assertContains(guest.get(self.url), "2 women · 1 man · 6 not shared")
        self.assertContains(guest.get("/matches/?players=MIXED"), "Test Turf")
        self.assertNotContains(guest.get("/matches/?players=WOMEN"), "Test Turf")
        self.assertContains(guest.get("/matches/?players=WITH_WOMEN"), "Test Turf")
        self.send(self.b, "lineup", 404, booking_id=entry["booking_id"], women=1, men=0)
        self.send(self.a, "lineup", 422, booking_id=entry["booking_id"], women=3, men=1)
        self.send(self.a, "lineup", booking_id=entry["booking_id"], women=1, men=0)
        self.assertContains(guest.get(self.url), "1 woman · 0 men · 8 not shared")
        self.send(self.a, "leave", booking_id=entry["booking_id"])
        self.assertNotContains(guest.get("/matches/?players=WITH_WOMEN"), "Test Turf")
        self.assertContains(guest.get(self.url), "Lineup not shared")
        self.assertEqual(self.m.confirmed, 6)

    def test_restricted_matches(self):
        for audience in ("WOMEN", "MEN"):
            self.m.audience = audience
            self.m.save()
            self.book(self.a, 1, 422)
            self.send(self.a, "interests", 422, size=1)
            self.book(
                self.a,
                1,
                422,
                eligibility=1,
                **({"men": 1} if audience == "WOMEN" else {"women": 1}),
            )
            self.assertContains(self.client.get("/matches/?players=" + audience), "Test Turf")
        self.book(self.a, 1, eligibility=1, men=1)
        self.assertEqual(self.m.confirmed, 7)

    def test_host_lineup_and_invalid_totals(self):
        for bad in ({"women": -1}, {"women": 2, "men": 1}, {"women": True}, {"men": 1.5}):
            self.book(self.a, 2, 422, **bad)
        booking = self.m.bookings.get(is_host=True)
        self.send(self.host, "lineup", booking_id=booking.pk, women=4, men=2)
        self.assertContains(self.client.get("/matches/"), "4 women · 2 men")
        self.send(self.host, "lineup", booking_id=booking.pk, women=0, men=0)
        self.assertContains(self.client.get(self.url), "Lineup not shared")
