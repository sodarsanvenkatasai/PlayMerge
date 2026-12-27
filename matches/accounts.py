"""Notification preferences and the personal inbox."""

import io

import segno
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from . import alerts, mailbox
from .forms import ContactForm
from .models import Alert, Match, Preferences, RecoveryEmail


def qr(value):
    buf = io.BytesIO()
    segno.make(value, micro=False, error="m").save(buf, kind="png", scale=6, border=4)
    from base64 import b64encode

    return "data:image/png;base64," + b64encode(buf.getvalue()).decode("ascii")


def unread(request):
    if not request.user.is_authenticated:
        return {}
    return {"unread_alerts": Alert.objects.filter(user=request.user, seen=False).count()}


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def inbox(request):
    items = Alert.objects.filter(user=request.user)
    if request.method == "POST":
        items.update(seen=True)
        return redirect("inbox")
    from django.core.paginator import Paginator

    page = Paginator(items.select_related("match").order_by("-id"), 15).get_page(
        request.GET.get("page")
    )
    return render(request, "matches/inbox.html", {"items": page})


def shared_account(user):
    return (
        not settings.PRODUCTION
        and user.username in ("captain", "ravi", "arjun", "meera", "neha", "fielder")
        and Match.objects.filter(publish_payload__demo=True).exists()
    )


@login_required
@never_cache
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def settings_page(request):
    user = request.user
    shared = shared_account(user)
    pref, _ = Preferences.objects.get_or_create(user=user)
    action = request.POST.get("action")
    available = alerts.ready()
    mail_channel = mailbox.mode()
    if request.method == "POST":
        from .views import limited

        code = request.POST.get("code", "").strip()
        if shared:
            messages.error(request, "Use a personal account for WhatsApp alerts.")
        elif limited(request, "account", 10):
            messages.error(request, "Please wait a minute before trying again.")
        elif action == "disable_alerts":
            pref.whatsapp_number = ""
            pref.save(update_fields=["whatsapp_number"])
            user.game_alerts.filter(delivery="queued").update(delivery="skipped")
            request.session.pop("wa_pending", None)
            messages.success(request, "WhatsApp alerts are off.")
        elif action == "verify_phone" and available and request.session.get("wa_pending"):
            number = request.session["wa_pending"]
            try:
                ok = (
                    alerts.verify_service()
                    .verification_checks.create(to=number, code=code)
                    .status
                    == "approved"
                )
            except Exception:  # noqa: BLE001 - keep provider details out of responses
                ok = False
            if ok:
                pref.whatsapp_number = number
                pref.save(update_fields=["whatsapp_number"])
                request.session.pop("wa_pending", None)
                messages.success(request, "Number verified. WhatsApp alerts are on.")
            else:
                messages.error(
                    request, "Verification failed. Check the code or request another."
                )
        elif not user.check_password(request.POST.get("password", "")):
            messages.error(request, "Check your current password.")
        elif action == "send_phone" and available and request.POST.get("consent") == "yes":
            form = ContactForm(request.POST)
            if not form.is_valid():
                messages.error(request, "Check your Indian mobile number.")
            elif not cache.add("wa:send:" + str(user.pk), 1, 60):
                messages.error(request, "Wait a minute before requesting a new code.")
            else:
                number = form.cleaned_data["phone"]
                try:
                    alerts.verify_service().verifications.create(to=number, channel="whatsapp")
                    request.session["wa_pending"] = number
                    messages.success(request, "Enter the verification code sent to WhatsApp.")
                except Exception:  # noqa: BLE001
                    messages.error(
                        request,
                        "Unable to send a code. Check your number and provider configuration.",
                    )
        else:
            messages.error(request, "Check your WhatsApp settings and try again.")
        return redirect("preferences")
    return render(
        request,
        "registration/preferences.html",
        {
            "shared": shared,
            "pending_email": pref.pending_email,
            "mail_channel": mail_channel,
            "can_verify_pending": bool(pref.pending_email)
            and (
                mail_channel == "smtp"
                or (mail_channel == "test" and pref.pending_email.endswith("@example.test"))
            ),
            "recovery_address": RecoveryEmail.objects.filter(user=user)
            .values_list("address", flat=True)
            .first(),
            "available": available,
            "number": pref.whatsapp_number,
            "verify_number": request.session.get("wa_pending") if available else None,
        },
    )
