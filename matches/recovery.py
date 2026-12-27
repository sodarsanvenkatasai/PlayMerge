"""Verified email ownership and session-bound password resets."""

import secrets
from datetime import timedelta
from uuid import uuid4

from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import SetPasswordForm, UserCreationForm
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from . import mailbox
from .accounts import shared_account
from .models import EmailChallenge, Preferences, RecoveryEmail

User = get_user_model()
LIFE = timedelta(minutes=5)
WAIT = timedelta(seconds=30)
KEY = "email_challenge"


def normalize(value, *, allow_pending=False):
    address = value.strip().lower()
    mode = mailbox.mode()
    if mode == "off" and not allow_pending:
        raise forms.ValidationError("Email delivery is unavailable. Contact the site owner.")
    if mode == "test" and address.endswith("@example.test"):
        return address
    if mode == "test" and not allow_pending:
        raise forms.ValidationError(
            "Gmail is not connected. Set up an email sender before requesting a reset code."
        )
    if address.endswith(".test"):
        raise forms.ValidationError("Enter a working email address.")
    return address


class SignupForm(UserCreationForm):
    recovery_email = forms.EmailField(
        required=True,
        label="Recovery email (required)",
        error_messages={"required": "Enter your recovery email."},
        max_length=254,
        widget=forms.EmailInput(
            attrs={"autocomplete": "email", "placeholder": "yourname@gmail.com"}
        ),
    )
    field_order = ("username", "recovery_email", "password1", "password2")

    def clean_recovery_email(self):
        return normalize(self.cleaned_data["recovery_email"], allow_pending=True)


class EmailForm(forms.Form):
    email = forms.EmailField(
        max_length=254,
        label="Email address",
        widget=forms.EmailInput(
            attrs={
                "autocomplete": "email",
                "autofocus": True,
                "placeholder": "yourname@gmail.com",
            }
        ),
    )

    def clean_email(self):
        return normalize(self.cleaned_data["email"])


class LinkForm(EmailForm):
    def clean_email(self):
        return normalize(self.cleaned_data["email"], allow_pending=True)

    password = forms.CharField(
        strip=False,
        label="Current password",
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )


class CodeForm(forms.Form):
    code = forms.RegexField(
        regex=r"\A[0-9]{6}\Z",
        label="Six-digit code",
        max_length=6,
        widget=forms.TextInput(
            attrs={
                "autocomplete": "one-time-code",
                "inputmode": "numeric",
                "autofocus": True,
                "pattern": "[0-9]{6}",
                "placeholder": "000000",
            }
        ),
        error_messages={"invalid": "Enter all six digits."},
    )


class NewPasswordForm(SetPasswordForm):
    def clean_new_password1(self):
        password = self.cleaned_data["new_password1"]
        if self.user.check_password(password):
            raise forms.ValidationError("Choose a different password.")
        return password


def digest(data):
    return salted_hmac("playmerge.email.v1", data, algorithm="sha256").hexdigest()


def signature(item, user, code):
    return digest(
        f"{item.pk}:{item.purpose}:{item.address_key}:{user.pk}:{user.password}:{code}"
    )


def is_linked(user, address):
    return RecoveryEmail.objects.filter(user=user, address=address).exists()


def send_code(request, address, purpose, user=None):
    now = timezone.now()
    key = digest(address)
    ident = uuid4()
    pin = f"{secrets.randbelow(1000000):06d}"
    with transaction.atomic():
        EmailChallenge.objects.filter(sent_at__lt=now - timedelta(minutes=16)).delete()
        if purpose == "reset":
            owner = (
                RecoveryEmail.objects.filter(address=address)
                .values_list("user_id", flat=True)
                .first()
            )
        else:
            owner = user.pk
        account = User.objects.select_for_update().filter(pk=owner, is_active=True).first()
        recent = EmailChallenge.objects.filter(
            address_key=key, purpose=purpose, sent_at__gt=now - timedelta(minutes=15)
        )
        limited = recent.filter(sent_at__gt=now - WAIT).exists() or recent.count() >= 5
        if limited:
            return False
        if account and (
            not account.has_usable_password()
            or shared_account(account)
            or (purpose == "reset" and not is_linked(account, address))
        ):
            account = None
        item = EmailChallenge(
            id=ident, user=account, purpose=purpose, address_key=key, sent_at=now
        )
        item.digest = signature(item, account, pin) if account else digest(str(ident))
        if account:
            EmailChallenge.objects.filter(user=account, purpose=purpose, attempts__lt=5).update(
                attempts=5
            )
        item.save()
        request.session[KEY] = {
            "id": str(ident),
            "address": address,
            "purpose": purpose,
            "stamp": signature(item, account, "link") if purpose == "link" and account else "",
            "channel": mailbox.mode(),
            "owner": user.pk if user else None,
            "signed_in": request.user.is_authenticated,
        }
        if account:
            task = (
                "reset your PlayMerge password"
                if purpose == "reset"
                else "verify your PlayMerge email"
            )
            body = (
                f"Use this code to {task}.\n\n{pin}\n\nIt expires in 5 minutes. "
                "Do not share this code. If you did not request it, ignore this email."
            )
            transaction.on_commit(
                lambda: mailbox.send(address, "PlayMerge verification code", body)
            )
    return True


def show(request, step, form, **extra):
    return render(
        request,
        "registration/email_flow.html",
        {"step": step, "form": form, "channel": mailbox.mode(), **extra},
    )


def begin(request, address, purpose, user=None):
    if purpose == "link" and mailbox.mode() != "smtp" and not address.endswith("@example.test"):
        # No local code or verification record for a real inbox without SMTP.
        request.session.pop(KEY, None)
        pending = "" if is_linked(user, address) else address
        Preferences.objects.update_or_create(user=user, defaults={"pending_email": pending})
        if pending:
            messages.info(
                request,
                "Email saved. You can verify it in Settings when email delivery is connected.",
            )
        else:
            messages.info(request, "This is already your verified recovery email.")
        return redirect("preferences")
    sent = send_code(request, address, purpose, user)
    if not sent:
        messages.error(
            request,
            "Please wait before requesting another code. Up to five emails are allowed in 15 minutes.",
        )
        if (
            request.session.get(KEY, {}).get("address") == address
            and request.session[KEY]["purpose"] == purpose
        ):
            return redirect("email_check")
        return redirect("preferences" if purpose == "link" else "forgot")
    return redirect("email_check")


@never_cache
@require_http_methods(["GET", "POST"])
def forgot(request):
    from .views import limited

    if request.user.is_authenticated:
        return redirect("preferences")
    form = EmailForm(request.POST if request.method == "POST" else None)
    if request.method == "POST":
        if limited(request, "forgot", 10):
            form.add_error(None, "Please wait a minute before trying again.")
        elif form.is_valid():
            return begin(request, form.cleaned_data["email"], "reset")
    return show(request, "forgot", form)


@login_required
@never_cache
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def link(request):
    from .views import limited

    if shared_account(request.user):
        return redirect("preferences")
    pending_address = (
        Preferences.objects.filter(user=request.user)
        .values_list("pending_email", flat=True)
        .first()
    )
    form = LinkForm(
        request.POST if request.method == "POST" else None,
        initial={"email": pending_address or ""},
    )
    if request.method == "POST":
        if limited(request, "link-email", 8):
            form.add_error(None, "Please wait a minute before trying again.")
        elif form.is_valid():
            if not request.user.check_password(form.cleaned_data["password"]):
                form.add_error("password", "Check your current password.")
            else:
                return begin(request, form.cleaned_data["email"], "link", request.user)
    return show(request, "link", form)


def restart(request):
    info = request.session.pop(KEY, {})
    messages.error(request, "Start again to request a fresh code.")
    if request.user.is_authenticated:
        return redirect("link_email")
    return redirect("login" if info.get("purpose") == "link" else "forgot")


def pending(request):
    info = request.session.get(KEY)
    if (
        not info
        or info.get("channel") != mailbox.mode()
        or info["signed_in"] != request.user.is_authenticated
    ):
        return None, None
    if request.user.is_authenticated and info["owner"] != request.user.pk:
        return None, None
    # Keep the user and challenge lock order consistent with new code requests.
    uid = EmailChallenge.objects.filter(pk=info["id"]).values_list("user_id", flat=True).first()
    if uid:
        User.objects.select_for_update().filter(pk=uid).first()
    item = (
        EmailChallenge.objects.select_for_update()
        .filter(pk=info["id"], purpose=info["purpose"], address_key=digest(info["address"]))
        .first()
    )
    return info, item


@never_cache
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def email_check(request):
    from .views import limited

    now = timezone.now()
    form = CodeForm()
    with transaction.atomic():
        info, item = pending(request)
        if not item or item.sent_at + timedelta(minutes=15) <= now:
            return restart(request)
        if item.approved_at:
            return redirect("password_new")
        address = info["address"]
        link_mode = item.purpose == "link"
        user = User.objects.select_for_update().filter(pk=item.user_id, is_active=True).first()
        if link_mode and (
            not user or not constant_time_compare(info["stamp"], signature(item, user, "link"))
        ):
            return restart(request)
        wait = max(0, 30 - int((now - item.sent_at).total_seconds()))
        expired = item.sent_at + LIFE <= now or item.attempts >= 5
        if request.method == "POST":
            if limited(request, "email-check", 20):
                messages.error(request, "Please wait a minute and try again.")
            elif request.POST.get("action") == "resend":
                if wait or (link_mode and not user):
                    messages.error(request, "Please wait or start again.")
                else:
                    # No database locks are held while actually sending email.
                    try:
                        normalize(address)
                    except forms.ValidationError:
                        return restart(request)
                    if send_code(request, address, item.purpose, user if link_mode else None):
                        messages.success(request, "If eligible, a fresh code is on its way.")
                        return redirect("email_check")
                    messages.error(
                        request,
                        "Please wait before requesting more codes. Five are allowed in 15 minutes.",
                    )
            elif not expired:
                form = CodeForm(request.POST)
                if form.is_valid():
                    code = form.cleaned_data["code"]
                    if not user or not constant_time_compare(
                        item.digest, signature(item, user, code)
                    ):
                        item.attempts += 1
                        item.save(update_fields=["attempts"])
                        expired = item.attempts >= 5
                        form.add_error("code", "Incorrect code. Please try again.")
                    elif link_mode:
                        try:
                            with transaction.atomic():
                                RecoveryEmail.objects.update_or_create(
                                    user=user, defaults={"address": address}
                                )
                        except IntegrityError:
                            form.add_error(
                                None,
                                "That address is already linked. Choose a different email.",
                            )
                        else:
                            Preferences.objects.filter(user=user).update(pending_email="")
                            EmailChallenge.objects.filter(user=user).update(attempts=5)
                            request.session.pop(KEY, None)
                            messages.success(
                                request,
                                "Email verified. You can now use it to reset your password.",
                            )
                            return redirect(
                                "preferences" if request.user.is_authenticated else "login"
                            )
                    elif is_linked(user, address):
                        request.session.cycle_key()
                        item.approved_at = now
                        item.digest = signature(item, user, "approved")
                        item.save(update_fields=["approved_at", "digest"])
                        return redirect("password_new")
                    else:
                        return restart(request)
    return show(
        request, "check", form, address=address, wait=wait, expired=expired, link_mode=link_mode
    )


@never_cache
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def password_new(request):
    with transaction.atomic():
        info, item = pending(request)
        if (
            not item
            or item.purpose != "reset"
            or not item.approved_at
            or item.attempts >= 5
            or item.approved_at + LIFE <= timezone.now()
        ):
            return restart(request)
        user = User.objects.select_for_update().filter(pk=item.user_id, is_active=True).first()
        if (
            not user
            or not is_linked(user, info["address"])
            or not constant_time_compare(item.digest, signature(item, user, "approved"))
        ):
            return restart(request)
        form = NewPasswordForm(user, request.POST if request.method == "POST" else None)
        if request.method == "POST" and form.is_valid():
            form.save()
            EmailChallenge.objects.filter(user=user).update(attempts=5)
            request.session.pop(KEY, None)
            transaction.on_commit(
                lambda: mailbox.send(
                    info["address"],
                    "PlayMerge password changed",
                    "Your PlayMerge password was changed. If this was unexpected, contact the site owner.",
                )
            )
            messages.success(request, "Password updated. Sign in with your new password.")
            return redirect("login")
    return show(request, "new", form)
