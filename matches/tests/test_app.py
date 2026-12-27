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


def sample_image(colour="blue"):
    import io

    from django.core.files.uploadedfile import SimpleUploadedFile
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (60, 40), colour).save(buf, "PNG")
    return SimpleUploadedFile("practice.png", buf.getvalue(), content_type="image/png")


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
        self.assertRedirects(self.client.post("/accounts/signup/", data), "/accounts/login/")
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

    def test_ist_calendar_limits_and_midnight(self):
        self.client.force_login(self.host)
        now = timezone.localtime().replace(hour=22, minute=59, second=45, microsecond=0)
        tomorrow = (now + timedelta(days=1)).date()
        with patch("django.utils.timezone.now", return_value=now):
            page = self.client.get("/matches/new/")
            self.assertContains(page, f'min="{tomorrow}T00:00"')
            self.assertContains(page, f'min="{tomorrow}T00:30"')
            self.assertContains(self.client.get("/matches/"), f'min="{now.date()}"')
            self.assertContains(
                self.client.get("/matches/", {"date": now.date() - timedelta(days=1)}),
                "Choose today or a later date",
            )

    def test_strict_start_and_duration_boundaries(self):
        from matches.forms import ScheduleForm

        now = self.start - timedelta(hours=1)
        with patch("django.utils.timezone.now", return_value=now):
            self.assertIn("starts_at", ScheduleForm(self.args).errors)
            start = self.start + timedelta(minutes=1)
            for minutes in (29, 30, 240, 241):
                data = dict(
                    self.args, starts_at=start, ends_at=start + timedelta(minutes=minutes)
                )
                self.assertEqual(ScheduleForm(data).is_valid(), minutes in (30, 240))

    def test_expired_publication_rolls_back(self):
        from matches.services import Problem

        with patch("django.utils.timezone.now", return_value=self.m.cutoff_at):
            with self.assertRaises(Problem):
                publish(self.host, dict(self.args, request_id=uuid4()))
        self.assertEqual(Match.objects.count(), 1)

    def test_schedule_validation_and_replay(self):
        self.client.force_login(self.host)
        form = dict(
            self.args,
            request_id=str(uuid4()),
            starts_at=self.start.strftime("%Y-%m-%dT20:00"),
            ends_at=self.start.strftime("%Y-%m-%dT22:00"),
            total_inr="2000.01",
            address="Test Block, Gate 1",
            authority_name="Example office",
            authority_phone="9123456789",
            phone="9876543210",
        )
        for overrides in (
            {"host_size": 10},
            {"total_inr": "0.99"},
            {"ends_at": form["starts_at"]},
            {"starts_at": "2000-01-01T10:00"},
            {"capacity": 31},
        ):
            self.assertContains(
                self.client.post(
                    "/matches/new/",
                    dict(
                        form,
                        proof=sample_image(),
                        payment_picture=sample_image("red"),
                        **overrides,
                    ),
                ),
                "errorlist",
            )
        for _ in range(2):
            self.assertEqual(
                self.client.post(
                    "/matches/new/",
                    dict(form, proof=sample_image(), payment_picture=sample_image("red")),
                ).status_code,
                303,
            )
        self.assertEqual(Match.objects.count(), 2)
        self.assertContains(
            self.client.post(
                "/matches/new/",
                dict(
                    form, capacity=11, proof=sample_image(), payment_picture=sample_image("red")
                ),
            ),
            "already used",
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
                "proof": sample_image(),
                "payment_picture": sample_image("red"),
                "whatsapp": "on",
                "address": "Private gate 27, West Road",
                "authority_name": "Example office",
                "authority_phone": "9123456789",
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
        fields = {
            "address": "Private Gate A & B",
            "authority_name": "Example office",
            "authority_phone": "9123456789",
            "phone": "9876543210",
        }
        for extra in [
            {"map_pin": "https://www.google.com.invalid/maps/x"},
            {"map_pin": "https://maps.app.goo.gl@invalid.example/foo"},
            {"map_pin": "91.1,78.1"},
            {"map_pin": "javascript:alert(1)"},
            {"phone": "555"},
            {"whatsapp": "on", "phone": ""},
        ]:
            self.assertContains(
                self.client.post(
                    url,
                    {
                        **fields,
                        **extra,
                        "proof": sample_image(),
                        "payment_picture": sample_image("red"),
                    },
                ),
                "errorlist",
            )
        self.assertRedirects(
            self.client.post(
                url, dict(fields, proof=sample_image(), payment_picture=sample_image("red"))
            ),
            self.url + "host/",
        )
        page = self.client.get(self.url)
        self.assertContains(page, "Private+Gate+A+%26+B")
        self.assertNotContains(page, "wa.me/")
        self.assertRedirects(
            self.client.post(
                url,
                {
                    "address": "Door 1, new entrance",
                    "authority_name": "Example office",
                    "authority_phone": "9123456789",
                    "proof_version": self.client.get(url).context["proof_version"],
                    "phone": "9876543210",
                    "map_pin": "https://maps.app.goo.gl/TestLink123",
                },
            ),
            self.url + "host/",
        )
        page = self.client.get(self.url)
        self.assertContains(page, "https://maps.app.goo.gl/TestLink123")
        self.assertNotContains(page, "tel:+919876543210")
        self.assertContains(page, "tel:+919123456789")
        self.assertNotContains(page, "wa.me/")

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
            self.assertNotContains(self.client.get(self.url), "Private gate 27")
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(
                self.client.get(self.url + f"settlement/{booking}/chat/").status_code, 200
            )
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
            "authority_name": "Example office",
            "authority_phone": "9123456789",
            "phone": "9876543210",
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
                url,
                {
                    **opts,
                    "proof": SimpleUploadedFile("test.png", b.getvalue()),
                    "payment_picture": sample_image("red"),
                },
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
        self.client.post(
            url,
            {
                **opts,
                "delete_proof": 1,
                "proof_version": self.client.get(url).context["proof_version"],
            },
        )
        self.assertTrue(Proof.objects.exists())

    def test_required_box_authority_on_publish_and_edit(self):
        from matches.models import Meetup

        self.client.force_login(self.host)
        data = dict(
            self.args,
            request_id=str(uuid4()),
            starts_at=self.start.strftime("%Y-%m-%dT20:00"),
            ends_at=self.start.strftime("%Y-%m-%dT22:00"),
            address="Example Park, gate 3",
            phone="9876543210",
            authority_name="Example office",
            authority_phone="9123456789",
        )
        for url in ("/matches/new/", self.url + "host/meetup/"):
            for field in ("authority_name", "authority_phone"):
                with self.subTest(url=url, field=field):
                    values = dict(
                        data, proof=sample_image(), payment_picture=sample_image("red")
                    )
                    values[field] = "  "
                    response = self.client.post(url, values)
                    self.assertFormError(
                        response.context["meeting_form"], field, "This field is required."
                    )
        self.assertEqual(Match.objects.count(), 1)
        self.assertFalse(Meetup.objects.filter(match=self.m).exists())

    def test_old_receipt_requires_payment_picture_on_edit(self):
        from matches.models import Proof

        self.client.force_login(self.host)
        saved = Proof.objects.create(match=self.m, jpeg=b"existing")
        url = self.url + "host/meetup/"
        data = {
            "address": "Test turf, gate 12",
            "authority_name": "Example office",
            "authority_phone": "9123456789",
            "phone": "9876543210",
        }
        page = self.client.get(url)
        self.assertTrue(page.context["proof_form"].fields["payment_picture"].required)
        self.assertFalse(page.context["proof_form"].fields["proof"].required)
        self.assertContains(self.client.post(url, data), "Upload a picture of your payment")
        saved.refresh_from_db()
        self.assertIsNone(saved.payment_jpeg)
        self.assertRedirects(
            self.client.post(url, dict(data, payment_picture=sample_image())),
            self.url + "host/",
        )
        saved.refresh_from_db()
        self.assertTrue(saved.payment_jpeg)
        self.assertEqual(bytes(saved.jpeg), b"existing")
        self.assertFalse(saved.share_payment)

    def test_host_required_fields_and_private_picture(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from matches.models import Proof

        self.client.force_login(self.host)
        url = "/matches/new/"
        form = dict(
            self.args,
            request_id=str(uuid4()),
            starts_at=self.start.strftime("%Y-%m-%dT20:00"),
            ends_at=self.start.strftime("%Y-%m-%dT22:00"),
            address="Practice Park, gate 2",
            authority_name="Example office",
            authority_phone="9123456789",
        )
        self.assertContains(
            self.client.post(
                url, dict(form, proof=sample_image(), payment_picture=sample_image("red"))
            ),
            "This field is required",
        )
        form["phone"] = "9876543210"
        self.assertContains(self.client.post(url, form), "Upload the turf booking receipt")
        self.assertContains(
            self.client.post(url, dict(form, proof=sample_image(), authority_phone="12")),
            "Enter a 10-digit",
        )
        self.assertContains(
            self.client.post(
                url,
                dict(
                    form,
                    proof=sample_image(),
                    payment_picture=SimpleUploadedFile("bad.jpg", b"bad"),
                ),
            ),
            "readable JPG",
        )
        for flags in ({}, {"share_payment": "on"}):
            self.assertContains(
                self.client.post(url, dict(form, proof=sample_image(), **flags)),
                "Upload a picture of your payment",
            )
        self.assertEqual(Match.objects.count(), 1)

        def submit(colour):
            return self.client.post(
                url, dict(form, proof=sample_image(), payment_picture=sample_image(colour))
            )

        result = submit("red")
        self.assertEqual(result.status_code, 303)
        self.assertEqual(submit("red").status_code, 303)
        self.assertContains(submit("green"), "already used")
        match = Match.objects.get(request_id=form["request_id"])
        self.assertNotIn("9123456789", str(match.publish_payload))
        self.assertNotIn("Example office", str(match.publish_payload))
        page = result["Location"]
        edit = page + "host/meetup/"
        receipt = page + "proof/"
        picture = page + "payment-picture/"
        original = self.client.get(receipt).content
        host_image = self.client.get(picture)
        self.assertIn("no-store", host_image["Cache-Control"])
        self.assertEqual(host_image["Content-Type"], "image/jpeg")
        self.assertNotEqual(original, host_image.content)
        self.assertContains(self.client.get(page), "Only you can see")
        self.client.force_login(self.a)
        self.assertEqual(self.client.get(picture).status_code, 404)
        self.assertNotContains(self.client.get(page), "Example office")
        data = {"size": 1, "accepted_cap_paise": match.cap_paise}
        booking, _ = execute(self.a, match.pk, "bookings", data, uuid4())
        self.assertContains(self.client.get(page), "tel:+919123456789")
        self.assertEqual(self.client.get(receipt).content, original)
        self.assertEqual(self.client.get(picture).status_code, 404)
        self.assertNotContains(self.client.get(page), "payment-picture-link")

        def change(**options):
            self.client.force_login(self.host)
            current = self.client.get(edit).context["proof_version"]
            res = self.client.post(edit, dict(form, proof_version=current, **options))
            # Check the redirect without loading the same host page on each privacy change.
            self.assertRedirects(res, page + "host/", fetch_redirect_response=False)
            self.client.force_login(self.a)

        change(share_payment="on")
        self.assertEqual(self.client.get(picture).content, host_image.content)
        self.assertContains(self.client.get(page), "payment-picture-link")
        self.client.force_login(self.b)
        self.assertEqual(self.client.get(picture).status_code, 404)
        change()
        self.assertEqual(self.client.get(picture).status_code, 404)
        change(share_payment="on")
        execute(self.a, match.pk, "leave", {"booking_id": booking["booking_id"]}, uuid4())
        self.assertEqual(self.client.get(picture).status_code, 404)
        change(remove_payment="on")
        proof = Proof.objects.get(match=match)
        self.assertEqual(bytes(proof.payment_jpeg), host_image.content)
        change(payment_picture=sample_image("green"))
        proof.refresh_from_db()
        self.assertNotEqual(bytes(proof.payment_jpeg), host_image.content)
        self.assertFalse(proof.share_payment)
        self.assertEqual(bytes(proof.jpeg), original)

    def test_upi_not_paid_on_launch(self):
        self.client.force_login(self.host)
        url = self.url + "host/meetup/"
        opts = {
            "address": "Test entrance 12",
            "authority_name": "Example office",
            "authority_phone": "9123456789",
            "phone": "9876543210",
            "upi_id": "payee@bank",
        }
        self.assertContains(self.client.post(url, {**opts, "upi_id": "bad&pa=x"}), "valid UPI")
        self.client.post(
            url, dict(opts, proof=sample_image(), payment_picture=sample_image("red"))
        )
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
            publish(
                self.host,
                dict(
                    self.args,
                    request_id=uuid4(),
                    venue=f"Turf {i}",
                    starts_at=self.start + timedelta(days=i + 1),
                    ends_at=self.start + timedelta(days=i + 1, hours=2),
                ),
            )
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
        self.assertNotContains(self.client.get("/matches/"), "Test Turf")
        self.assertContains(Client().get("/matches/"), "4 women · 2 men")
        self.assertContains(self.client.get("/me/"), "Test Turf")
        self.send(self.host, "lineup", booking_id=booking.pk, women=0, men=0)
        self.assertContains(self.client.get(self.url), "Lineup not shared")

    def test_duplicate_different_id_and_overlapping_host_or_guest(self):
        from matches.services import Problem

        with self.assertRaises(Problem):
            publish(self.host, dict(self.args, request_id=uuid4()))
        other = publish(self.b, dict(self.args, request_id=uuid4(), venue="Venue B"))
        self.book(self.a, 2)
        for user in [self.a, self.host]:
            with self.assertRaises(Problem) as error:
                execute(
                    user,
                    other.pk,
                    "bookings",
                    {"size": 1, "accepted_cap_paise": other.cap_paise},
                    uuid4(),
                )
            self.assertEqual(error.exception.body["code"], "OVERLAP")
        with self.assertRaises(Problem):
            publish(self.a, dict(self.args, request_id=uuid4()))
        publish(
            self.a,
            dict(
                self.args,
                request_id=uuid4(),
                starts_at=self.m.ends_at,
                ends_at=self.m.ends_at + timedelta(hours=1),
            ),
        )

    def test_four_search_history_and_stale_size(self):
        self.client.force_login(self.a)
        self.assertContains(self.client.get("/matches/?seats=4"), self.url + "?seats=4")
        self.assertContains(
            self.client.get(self.url + "?seats=4"), "option selected>4", count=2
        )
        booking = self.book(self.a, 4)
        self.send(self.a, "leave", booking_id=booking["booking_id"])
        self.book(self.a, 2)
        self.assertEqual(len(self.client.get("/me/").context["history"]), 0)
        self.client.force_login(self.b)
        self.assertContains(self.client.get(self.url + "?seats=4"), "Only 2 left")
        self.assertEqual(self.client.get(self.url + "?seats=NaN").context["selected"], 1)

    def test_automatic_waitlist_only_by_consent(self):
        first = self.book(self.a, 4)
        self.send(self.b, "interests", 201, size=2)
        self.send(self.c, "interests", 409, size=3, auto_cap=1)
        self.send(self.c, "interests", 201, size=3, auto_cap=self.m.cap_paise)
        self.send(self.a, "leave", booking_id=first["booking_id"])
        self.assertEqual(self.m.confirmed, 9)
        self.assertTrue(
            self.m.bookings.filter(leader=self.c, status="CONFIRMED", size=3).exists()
        )
        self.assertFalse(self.m.bookings.filter(leader=self.b).exists())

    def test_duplicate_images_on_create_and_edit(self):
        from matches.forms import ProofForm

        data = {"proof": sample_image(), "payment_picture": sample_image()}
        self.assertIn("payment_picture", ProofForm({}, data).errors)
        self.set_meetup()
        edit = self.url + "host/meetup/"
        version = self.client.get(edit).context["proof_version"]
        res = self.client.post(
            edit,
            {
                "address": "Gate 2",
                "phone": "9876543210",
                "authority_name": "Turf",
                "authority_phone": "9123456789",
                "proof_version": version,
                "payment_picture": sample_image(),
            },
            follow=True,
        )
        self.assertContains(res, "two different images")

    def settled(self):
        booking = self.book(self.a, 2)["booking_id"]
        with patch(
            "django.utils.timezone.now", return_value=self.m.ends_at + timedelta(days=1)
        ):
            close_due()
            close_due()
        self.m.refresh_from_db()
        self.assertEqual(self.m.state, "COMPLETED")
        self.assertEqual(self.m.events.filter(kind="complete").count(), 1)
        return Due.objects.get(booking_id=booking)

    def test_payment_privacy_dispute_and_undo(self):
        d = self.settled()
        pay = self.url + "settlement/"
        url = pay + str(d.booking_id) + "/"
        self.assertContains(self.client.get(pay), "Message host about payment")
        self.client.post(
            url,
            {
                "action": "submit",
                "reference": "TEST123456",
                "evidence": sample_image(),
                "revision": 0,
            },
        )
        self.assertEqual(self.client.get(url + "screenshot/").status_code, 200)
        self.client.force_login(self.b)
        for part in ["chat/", "screenshot/"]:
            self.assertEqual(self.client.get(url + part).status_code, 404)
        self.client.force_login(self.host)
        self.client.post(pay + "upi/", {"upi_id": "example@bank"})
        self.assertEqual(self.m.meetup.upi_id, "example@bank")
        self.assertEqual(self.client.get(url + "screenshot/").status_code, 200)
        self.client.post(url, {"action": "reject", "note": "Check transfer", "revision": 1})
        self.client.force_login(self.a)
        self.assertContains(self.client.get(pay), "Check transfer")
        self.client.post(url, {"action": "dispute", "note": "Debited", "revision": 2})
        self.client.post(url, {"action": "undo", "revision": 3})
        d.refresh_from_db()
        self.assertEqual(d.review, "DISPUTED")
        self.send(self.host, "receipts", booking_id=d.booking_id)
        self.assertEqual(self.client.get(url + "chat/").status_code, 404)
        self.client.post(url, {"action": "undo", "revision": 1})
        d.refresh_from_db()
        self.assertTrue(d.paid)
        self.client.post(url, {"action": "undo", "revision": 4})
        d.refresh_from_db()
        self.assertFalse(d.paid)
        self.assertEqual(self.client.get(url + "chat/").status_code, 200)

    def test_emergency_and_refund(self):
        from django.core.management import call_command

        booking = self.book(self.a, 2)["booking_id"]
        url = self.url + f"settlement/{booking}/"
        self.send(self.host, "emergency", 409, reason="Rain")
        with patch("django.utils.timezone.now", return_value=self.m.starts_at):
            close_due()
            self.send(self.host, "receipts", booking_id=booking)
            self.send(self.a, "emergency", 403, reason="Rain")
            self.send(self.host, "emergency", reason="Rain")
        d = Due.objects.get(booking_id=booking)
        self.assertEqual(d.refund, "DUE")
        self.assertEqual(self.client.get(self.url + "settlement/").context["outstanding"], 0)
        self.client.post(
            url, {"action": "sent", "reference": "RETURN123", "revision": d.revision}
        )
        self.client.force_login(self.a)
        self.assertContains(self.client.get(self.url), "Payments &amp; refunds")
        self.assertContains(self.client.get(self.url + "settlement/"), "RETURN123")
        self.client.post(url, {"action": "received", "revision": d.revision + 1})
        d.refresh_from_db()
        self.assertEqual(d.refund, "REFUNDED")
        call_command("audit_games")

    def test_gateway_capture_and_refund(self):
        from matches.gateway import sync

        d = self.settled()
        with (
            self.settings(
                PM_RZP_KEY="rzp_test_demo", PM_RZP_SECRET="dummy", PM_RZP_HOST=str(self.host.pk)
            ),
            patch("matches.gateway.api") as api,
        ):
            url = self.url + f"settlement/{d.booking_id}/"
            self.client.post(url, {"action": "checkout", "revision": 0})
            d.refresh_from_db()
            link = {
                "reference_id": d.gateway_ref,
                "currency": "INR",
                "id": "plink_1",
                "amount": 50000,
                "status": "created",
                "short_url": "https://rzp.io/i/EXAMPLE",
            }
            api.side_effect = [{"payment_links": []}, link]
            sync(d)
            d.refresh_from_db()
            self.assertFalse(d.paid)
            self.assertEqual(d.gateway_link, "plink_1")
            api.side_effect = None
            api.return_value = dict(
                link,
                status="paid",
                amount_paid=1,
                payments=[{"status": "captured", "payment_id": "pay_1", "amount": 50000}],
            )
            with self.assertRaises(ValueError):
                sync(d)
            api.return_value["amount_paid"] = 50000
            sync(d)
            d.refresh_from_db()
            self.assertTrue(d.paid)
            self.client.post(
                url, {"action": "dispute", "revision": d.revision, "note": "Refund please"}
            )
            self.client.force_login(self.host)
            self.client.post(url, {"action": "refund", "revision": d.revision + 1})
            d.refresh_from_db()
            refund = {
                "id": "rfnd_1",
                "amount": 50000,
                "currency": "INR",
                "payment_id": "pay_1",
                "status": "pending",
            }
            api.side_effect = [{"items": []}, refund, dict(refund, status="processed")]
            sync(d)
            d.refresh_from_db()
            self.assertEqual(d.refund, "PROCESSING")
            sync(d)
            d.refresh_from_db()
            self.assertEqual(d.refund, "REFUNDED")

    def test_waitlist_discovery(self):
        self.book(self.a, 4)
        self.client.force_login(self.b)
        self.assertNotContains(self.client.get("/matches/"), "Test Turf")
        self.assertContains(self.client.get("/matches/?waitlist=1&seats=2"), "Test Turf")
        self.assertNotContains(self.client.get("/matches/?waitlist=1&seats=5"), "Test Turf")
        self.assertContains(
            self.client.get(self.url + "?seats=2"), "Automatically book my whole group"
        )

    def test_report_requires_confirmed_guest(self):
        self.set_meetup()
        self.send(self.a, "report", 403, reason="Wrong date")
        self.book(self.a, 2)
        self.send(self.a, "report", reason="Wrong date")
        self.send(self.a, "report", 409, reason="Wrong date")
        self.assertEqual(self.m.events.filter(kind="report").count(), 1)
        self.assertNotContains(self.client.get(self.url), "Wrong date")
