"""Participant-only manual payment review and refund tracking."""

import re
import uuid

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .alerts import notify
from .forms import MeetupForm, ProofForm
from .gateway import enabled
from .models import Due, Match, Meetup
from .services import Problem, record, require
from .views import limited


def scoped(game, user):
    rows = Due.objects.filter(booking__match=game, booking__is_host=False).select_related(
        "booking"
    )
    return rows if game.host_id == user.pk else rows.filter(booking__leader=user)


@login_required
@never_cache
@require_GET
def evidence(request, pk, booking_id):
    game = get_object_or_404(Match, pk=pk)
    d = get_object_or_404(
        scoped(game, request.user), booking_id=booking_id, evidence__isnull=False
    )
    return HttpResponse(
        bytes(d.evidence),
        content_type="image/jpeg",
        headers={
            "Content-Disposition": 'inline; filename="contribution.jpg"',
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "X-Content-Type-Options": "nosniff",
        },
    )


@login_required
@require_POST
def add_upi(request, pk):
    with transaction.atomic():
        game = get_object_or_404(
            Match.objects.select_for_update(),
            pk=pk,
            host=request.user,
            state__in=["LOCKED", "COMPLETED"],
        )
        try:
            value = MeetupForm.base_fields["upi_id"].clean(request.POST.get("upi_id"))
        except forms.ValidationError:
            value = ""
        saved, _ = (
            Meetup.objects.get_or_create(match=game, defaults={"address": "", "phone": ""})
            if value and not enabled(game)
            else (None, False)
        )
        if not saved or saved.upi_id or enabled(game):
            messages.error(
                request, "Enter a valid UPI ID. A saved ID cannot be replaced after cutoff."
            )
        else:
            saved.upi_id = value
            saved.save(update_fields=["upi_id"])
            record(game, request.user, "upi_added", {})
            messages.success(request, "UPI ID added for unpaid groups.")
    return redirect("settlement", pk=pk)


@login_required
@require_POST
def update(request, pk, booking_id):
    if limited(request, "contribution", 25):
        return HttpResponse("Wait a minute before retrying.", status=429)
    try:
        with transaction.atomic():
            m = get_object_or_404(Match.objects.select_for_update(), pk=pk)
            d = get_object_or_404(scoped(m, request.user), booking_id=booking_id)
            require(
                str(d.revision) == request.POST.get("revision"),
                "STALE",
                "This payment changed. Review the latest status.",
            )
            action = request.POST.get("action")
            host = request.user.pk == m.host_id
            note = request.POST.get("note", "").strip()
            ref = request.POST.get("reference", "").strip().upper()
            good_ref = bool(re.fullmatch("[A-Z0-9-]{6,40}", ref))
            require(
                0 < len(note) <= 240 or (not note and action not in {"reject", "dispute"}),
                "NOTE",
                "Enter a reason up to 240 characters.",
            )
            if (
                action == "checkout"
                and not host
                and d.collectible
                and enabled(m)
                and not d.gateway_ref
                and not d.review
            ):
                d.gateway_ref = "PM" + uuid.uuid4().hex
                title = "Secure checkout requested"
            elif (
                action == "submit"
                and not host
                and not d.gateway_ref
                and not d.paid
                and not d.refund
                and d.review in {"", "REJECTED"}
            ):
                require(good_ref, "REF", "Enter a 6–40 character transaction reference.")
                image = ProofForm.image(request.FILES.get("evidence"))
                require(image, "IMAGE", "Attach your payment screenshot.")
                d.reference, d.evidence, d.review, d.note = ref, image, "SUBMITTED", ""
                title = "Payment submitted for review"
            elif action == "reject" and host and not d.paid and d.review == "SUBMITTED":
                d.review, d.note = "REJECTED", note
                title = "Host requested a payment correction"
            elif (
                action == "dispute"
                and not host
                and d.review != "DISPUTED"
                and d.refund != "REFUNDED"
                and (d.paid or d.review or d.gateway_ref)
            ):
                d.review, d.note = "DISPUTED", note
                title = "Payment disputed. Check settlement"
            elif action == "resolve" and not host and d.review == "DISPUTED":
                d.review = "ACCEPTED" if d.paid else ("SUBMITTED" if d.reference else "")
                d.note = ""
                title = "Player closed the dispute"
            elif (
                action == "undo"
                and host
                and d.paid
                and not d.gateway_ref
                and d.refund in {"", "DUE"}
            ):
                d.paid, d.paid_by, d.paid_at = False, None, None
                d.review, d.refund = ("SUBMITTED" if d.reference else ""), ""
                title = "Host reversed the receipt record. Check settlement"
            elif (
                action == "refund"
                and host
                and d.paid
                and not d.refund
                and d.review == "DISPUTED"
            ):
                d.refund = "DUE"
                title = "Full refund approved"
            elif action == "sent" and host and d.refund == "DUE" and not d.gateway_ref:
                require(good_ref, "REF", "Enter the refund transaction reference.")
                d.refund, d.refund_ref = "SENT", ref
                title = "Host reported a refund. Check your bank"
            elif action == "received" and not host and d.refund == "SENT":
                d.refund, d.review = "REFUNDED", "CLOSED"
                title = "Player confirmed the refund"
            else:
                raise Problem("INVALID", "That action is unavailable for this payment.", 403)
            d.revision += 1
            d.save()
            record(m, request.user, "payment_" + action, {"booking_id": booking_id})
            notify(m, [d.booking.leader_id if host else m.host_id], title)
            messages.success(request, title)
    except (Problem, forms.ValidationError) as e:
        messages.error(
            request, e.messages[0] if isinstance(e, forms.ValidationError) else str(e)
        )
    return redirect("settlement", pk=pk)
