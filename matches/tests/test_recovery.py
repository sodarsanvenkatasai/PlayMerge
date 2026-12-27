import re
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, TransactionTestCase, override_settings
from django.utils import timezone

from matches.mailbox import deliver as real_delivery
from matches.models import EmailChallenge, Preferences, RecoveryEmail

FORGOT = "/accounts/forgot-password/"
CHECK = "/accounts/verify-email/"
NEW = "/accounts/new-password/"
LINK = "/accounts/email/"
PASSWORD = "Example!hockey691"
ADDRESS = "player@example.test"


@override_settings(
    PM_MAIL_TEST=True,
    PM_MAIL_SYNC=True,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class RecoveryTests(TransactionTestCase):
    def setUp(self):
        cache.clear()
        self.player = User.objects.create_user("batter", password=PASSWORD)
        self.member = RecoveryEmail.objects.create(user=self.player, address=ADDRESS)
        mock = patch("matches.mailbox.deliver")
        self.delivery = mock.start()
        self.addCleanup(mock.stop)

    def pin(self):
        return re.search(r"\b\d{6}\b", self.delivery.call_args.args[-1]).group()

    def start(self):
        self.assertRedirects(self.client.post(FORGOT, {"email": ADDRESS.upper()}), CHECK)
        return self.pin()

    def test_reset_single_use_and_sessions(self):
        other = Client()
        other.force_login(self.player)
        pin = self.start()
        self.assertEqual(len(EmailChallenge.objects.get().digest), 64)
        self.assertRedirects(Client().post(CHECK, {"code": pin}), FORGOT)
        self.assertRedirects(self.client.post(CHECK, {"code": pin}), NEW)
        self.assertRedirects(Client().get(NEW), FORGOT)
        self.assertContains(
            self.client.post(NEW, {"new_password1": "123", "new_password2": "123"}), "too short"
        )
        self.assertContains(
            self.client.post(NEW, {"new_password1": PASSWORD, "new_password2": PASSWORD}),
            "different password",
        )
        data = {"new_password1": "Long!goal8467", "new_password2": "Long!goal8467"}
        self.assertRedirects(self.client.post(NEW, data), "/accounts/login/")
        self.assertRedirects(self.client.post(NEW, data), FORGOT)
        self.assertEqual(other.get("/me/").status_code, 302)
        self.assertFalse(self.client.login(username="batter", password=PASSWORD))
        self.assertTrue(self.client.login(username="batter", password=data["new_password1"]))
        self.assertEqual(self.delivery.call_count, 2)

    def test_resend_and_timeout(self):
        pin = self.start()
        self.client.post(CHECK, {"action": "resend"})
        self.assertEqual(self.delivery.call_count, 1)
        EmailChallenge.objects.update(sent_at=timezone.now() - timedelta(seconds=31))
        with patch("matches.recovery.secrets.randbelow", return_value=(int(pin) + 1) % 1000000):
            self.assertRedirects(self.client.post(CHECK, {"action": "resend"}), CHECK)
        self.assertEqual(self.delivery.call_count, 2)
        self.assertContains(self.client.post(CHECK, {"code": pin}), "Incorrect code")
        EmailChallenge.objects.update(sent_at=timezone.now() - timedelta(minutes=6))
        self.assertContains(self.client.post(CHECK, {"code": self.pin()}), "no longer valid")

    def test_five_attempts(self):
        pin = self.start()
        for _ in range(5):
            self.client.post(CHECK, {"code": "111111" if pin != "111111" else "222222"})
        self.assertContains(self.client.post(CHECK, {"code": pin}), "no longer valid")
        self.assertRedirects(self.client.get(NEW), FORGOT)

    def test_unknown_address_uses_same_page(self):
        self.assertRedirects(self.client.post(FORGOT, {"email": "missing@example.test"}), CHECK)
        self.delivery.assert_not_called()
        self.assertContains(self.client.post(CHECK, {"code": "000000"}), "Incorrect code")
        self.assertRedirects(self.client.get(NEW), FORGOT)

    def test_password_changed_during_flow(self):
        pin = self.start()
        self.player.set_password("another#159999")
        self.player.save()
        self.assertContains(self.client.post(CHECK, {"code": pin}), "Incorrect code")

    def test_expired_grant(self):
        pin = self.start()
        self.assertRedirects(self.client.post(CHECK, {"code": pin}), NEW)
        EmailChallenge.objects.update(approved_at=timezone.now() - timedelta(minutes=6))
        self.assertRedirects(self.client.get(NEW), FORGOT)

    def test_replace_address_requires_password_and_verification(self):
        self.client.force_login(self.player)
        info = {"email": "new@example.test", "password": "wrong"}
        self.assertContains(self.client.post(LINK, info), "Check your current password")
        self.delivery.assert_not_called()
        info["password"] = PASSWORD
        self.assertRedirects(self.client.post(LINK, info), CHECK)
        self.member.refresh_from_db()
        self.assertEqual(self.member.address, ADDRESS)
        self.assertRedirects(
            self.client.post(CHECK, {"code": self.pin()}), "/accounts/settings/"
        )
        self.member.refresh_from_db()
        self.assertEqual(self.member.address, info["email"])

    def test_signup_requires_a_valid_recovery_email(self):
        url = "/accounts/signup/"
        data = {"username": "signup_test", "password1": PASSWORD, "password2": PASSWORD}
        for address in (None, "", "   ", "invalid"):
            with self.subTest(address=address):
                fields = data if address is None else dict(data, recovery_email=address)
                response = self.client.post(url, fields)
                self.assertEqual(response.status_code, 200)
                self.assertIn("recovery_email", response.context["form"].errors)
                self.assertFalse(User.objects.filter(username=data["username"]).exists())
        self.delivery.assert_not_called()

    def test_signup_then_dashboard_and_optional_verification(self):
        data = {
            "username": "newplayer",
            "recovery_email": "new@example.test",
            "password1": PASSWORD,
            "password2": PASSWORD,
        }
        self.assertRedirects(self.client.post("/accounts/signup/", data), "/accounts/login/")
        self.assertFalse(EmailChallenge.objects.exists())
        self.delivery.assert_not_called()
        self.assertNotIn("_auth_user_id", self.client.session)
        credentials = {
            "username": data["username"],
            "password": PASSWORD,
            "next": "/matches/new/",
        }
        self.assertRedirects(
            self.client.post("/accounts/login/?next=/matches/", credentials), "/me/"
        )
        self.assertContains(self.client.get("/me/"), "PLAYER DASHBOARD")
        self.assertContains(self.client.get("/accounts/settings/"), "Verify email")
        self.assertFalse(RecoveryEmail.objects.filter(address=data["recovery_email"]).exists())
        self.assertRedirects(
            self.client.post(LINK, {"email": data["recovery_email"], "password": PASSWORD}),
            CHECK,
        )
        self.assertRedirects(
            self.client.post(CHECK, {"code": self.pin()}), "/accounts/settings/"
        )
        self.assertTrue(RecoveryEmail.objects.filter(address=data["recovery_email"]).exists())

    def test_gmail_signup_without_sender_and_later_verification(self):
        url = "/accounts/signup/"
        gmail = "new.player@gmail.com"
        signup = self.client.get(url)
        self.assertContains(signup, "yourname@gmail.com")
        self.assertNotContains(signup, "@example.test")
        data = {
            "username": "newplayer",
            "recovery_email": gmail.upper(),
            "password1": PASSWORD,
            "password2": PASSWORD,
        }
        self.assertRedirects(self.client.post(url, data), "/accounts/login/")
        user = User.objects.get(username="newplayer")
        self.assertEqual(user.game_preferences.pending_email, gmail)
        self.assertFalse(RecoveryEmail.objects.filter(user=user).exists())
        self.assertFalse(EmailChallenge.objects.exists())
        self.delivery.assert_not_called()
        self.client.force_login(user)
        self.assertContains(self.client.get("/accounts/settings/"), "Pending verification")
        with override_settings(
            PM_MAIL_TEST=False, PM_SMTP_USER="demo@example.org", PM_SMTP_PASSWORD="fake"
        ):
            self.client.logout()
            self.assertRedirects(self.client.post(FORGOT, {"email": gmail}), CHECK)
            self.delivery.assert_not_called()
            self.client.force_login(user)
            self.assertContains(self.client.get(LINK), f'value="{gmail}"')
            self.assertRedirects(
                self.client.post(LINK, {"email": gmail, "password": PASSWORD}), CHECK
            )
            self.assertEqual(self.delivery.call_args.args[:2], ("smtp", gmail))
            self.assertRedirects(
                self.client.post(CHECK, {"code": self.pin()}), "/accounts/settings/"
            )
            self.assertEqual(RecoveryEmail.objects.get(user=user).address, gmail)
            self.assertEqual(Preferences.objects.get(user=user).pending_email, "")
            self.client.logout()
            self.delivery.reset_mock()
            # The pre-verification request is subject to the same 30-second cooldown.
            EmailChallenge.objects.filter(purpose="reset").update(
                sent_at=timezone.now() - timedelta(seconds=31)
            )
            self.assertRedirects(self.client.post(FORGOT, {"email": gmail}), CHECK)
            self.assertEqual(self.delivery.call_args.args[:2], ("smtp", gmail))

    def test_pending_change_preserves_verified_address(self):
        self.client.force_login(self.player)
        gmail = "pending.address@gmail.com"
        self.assertRedirects(
            self.client.post(LINK, {"email": gmail, "password": PASSWORD}),
            "/accounts/settings/",
        )
        self.assertEqual(Preferences.objects.get(user=self.player).pending_email, gmail)
        self.assertEqual(RecoveryEmail.objects.get(user=self.player).address, ADDRESS)
        self.assertFalse(EmailChallenge.objects.exists())
        self.delivery.assert_not_called()

    @override_settings(
        PM_MAIL_TEST=False, PM_SMTP_USER="demo@example.org", PM_SMTP_PASSWORD="fake"
    )
    def test_gmail_signup_with_sender(self):
        address = "example.player@gmail.com"
        data = {
            "username": "mailuser",
            "recovery_email": address,
            "password1": PASSWORD,
            "password2": PASSWORD,
        }
        self.assertRedirects(self.client.post("/accounts/signup/", data), "/accounts/login/")
        self.delivery.assert_not_called()
        self.assertFalse(EmailChallenge.objects.exists())
        self.assertRedirects(
            self.client.post(
                "/accounts/login/?next=/matches/1/",
                {"username": "mailuser", "password": PASSWORD},
            ),
            "/me/",
        )
        self.assertRedirects(
            self.client.post(LINK, {"email": address, "password": PASSWORD}), CHECK
        )
        self.assertEqual(self.delivery.call_args.args[:2], ("smtp", address))
        self.assertFalse(RecoveryEmail.objects.filter(address=address).exists())
        self.assertRedirects(
            self.client.post(CHECK, {"code": self.pin()}), "/accounts/settings/"
        )
        self.assertTrue(RecoveryEmail.objects.filter(address=address).exists())

    def test_test_mail_does_not_accept_real_address(self):
        self.assertContains(
            self.client.post(FORGOT, {"email": "sample@gmail.com"}), "Gmail is not connected"
        )
        self.delivery.assert_not_called()

    @override_settings(
        PM_MAIL_TEST=False, PM_SMTP_USER="sender@example.org", PM_SMTP_PASSWORD="fake"
    )
    def test_smtp_transport(self):
        self.member.address = "user@example.org"
        self.member.save()
        self.assertRedirects(self.client.post(FORGOT, {"email": self.member.address}), CHECK)
        self.assertEqual(self.delivery.call_args.args[0], "smtp")

    def test_duplicate_address_cannot_take_over(self):
        other = User.objects.create_user("other", password=PASSWORD)
        self.client.force_login(other)
        self.client.post(LINK, {"email": ADDRESS, "password": PASSWORD})
        self.assertContains(self.client.post(CHECK, {"code": self.pin()}), "already linked")
        self.assertEqual(RecoveryEmail.objects.get(address=ADDRESS).user_id, self.player.pk)

    @override_settings(
        PM_MAIL_TEST=False, PM_SMTP_USER="sender@example.org", PM_SMTP_PASSWORD="example"
    )
    def test_configured_smtp_uses_tls(self):
        with patch("matches.mailbox.get_connection") as connection:
            connection.return_value.send_messages.return_value = 1
            real_delivery("smtp", "guest@example.org", "Test", "Test only")
            self.assertTrue(connection.call_args.kwargs["use_tls"])
            connection.return_value.send_messages.assert_called_once()
