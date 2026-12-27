"""Opt-in, single-merchant Razorpay Payment Links. No client-reported payment status."""

import logging
import re
from datetime import timedelta
from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .alerts import notify
from .models import Due, Match
from .services import record


def enabled(game):
    key = settings.PM_RZP_KEY
    mode = (
        "test"
        if key.startswith("rzp_test_") and not settings.PRODUCTION
        else "live"
        if key.startswith("rzp_live_") and settings.PRODUCTION and settings.PM_RZP_LIVE
        else ""
    )
    return (
        mode
        if (
            mode
            and str(game.host_id) == settings.PM_RZP_HOST
            and settings.PM_RZP_SECRET
            and not game.publish_payload.get("demo")
        )
        else ""
    )


def api(path, data=None):
    response = requests.request(
        "GET" if data is None else "POST",
        "https://api.razorpay.com/v1/" + path,
        auth=(settings.PM_RZP_KEY, settings.PM_RZP_SECRET),
        json=data,
        allow_redirects=False,
        timeout=(3, 6),
    )
    if response.status_code not in (200, 201):
        raise ValueError("Provider unavailable")
    return response.json()


def sync(d):
    """Network I/O outside database transactions. Recheck the revision before writing."""
    game = d.booking.match
    if not enabled(game):
        return
    amount = d.amount_paise
    updates = {}
    title = ""
    if d.paid:
        if d.refund not in ("DUE", "PROCESSING") or not d.gateway_payment:
            return
        if d.refund_ref:
            item = api("refunds/" + d.refund_ref)
        else:
            path = "payments/" + d.gateway_payment
            # Recover a successful request after a lost response, using the same receipt.
            items = api(path + "/refunds")["items"]
            item = next((x for x in items if x.get("receipt") == d.gateway_ref), None)
            if item is None:
                if items:
                    raise ValueError("Other refund exists")
                item = api(
                    path + "/refund",
                    {"amount": amount, "receipt": d.gateway_ref, "speed": "normal"},
                )
        if (
            item["payment_id"] != d.gateway_payment
            or item["amount"] != amount
            or item["currency"] != "INR"
            or not re.fullmatch("rfnd_[a-zA-Z0-9]+", item["id"])
        ):
            raise ValueError("Unexpected refund")
        status = {"processed": "REFUNDED", "pending": "PROCESSING", "failed": "FAILED"}[
            item["status"]
        ]
        if status == d.refund:
            return
        updates.update(refund=status, refund_ref=item["id"])
        if status == "REFUNDED":
            updates["review"] = "CLOSED"
        title = "Refund status updated"
    else:
        if d.gateway_link:
            link = api("payment_links/" + d.gateway_link)
        else:
            found = (
                api("payment_links?reference_id=" + d.gateway_ref).get("payment_links") or []
            )
            link = next((i for i in found if i["reference_id"] == d.gateway_ref), None)
            if not link:
                if game.state == "CANCELLED":
                    # A cancelled checkout cannot create a new payment link.
                    return
                link = api(
                    "payment_links",
                    {
                        "amount": amount,
                        "currency": "INR",
                        "reference_id": d.gateway_ref,
                        "accept_partial": False,
                        "description": f"PlayMerge match {game.pk} group {d.booking_id}",
                        "notify": {"sms": False, "email": False},
                        "reminder_enable": False,
                    },
                )
        if (
            link["reference_id"] != d.gateway_ref
            or link["currency"] != "INR"
            or link["amount"] != amount
            or not re.fullmatch("plink_[A-Za-z0-9]+", link["id"])
            or (d.gateway_link and link["id"] != d.gateway_link)
        ):
            raise ValueError("Unexpected payment link")
        updates.update(gateway_link=link["id"])
        if link["status"] == "paid":
            captured = [x for x in link["payments"] if x["status"] == "captured"]
            if (
                len(captured) != 1
                or link["amount_paid"] != amount
                or captured[0]["amount"] != amount
                or not re.fullmatch("pay_[A-Za-z0-9]+", captured[0]["payment_id"])
            ):
                raise ValueError("Capture mismatch")
            updates.update(
                gateway_payment=captured[0]["payment_id"],
                gateway_url="",
                paid=True,
                paid_at=timezone.now(),
                review="DISPUTED" if d.review == "DISPUTED" else "ACCEPTED",
            )
            if game.state == "CANCELLED":
                updates["refund"] = "DUE"
            title = "Provider confirmed payment"
        elif link["status"] in ("cancelled", "expired"):
            updates.update(gateway_url="", gateway_ref="", gateway_link="")
            title = "Checkout closed"
        elif game.state == "CANCELLED":
            api("payment_links/" + link["id"] + "/cancel", {})
            return
        elif link["status"] == "created":
            url = urlsplit(link["short_url"])
            if url.scheme != "https" or url.hostname not in {
                "rzp.io",
                "razorpay.com",
            }:
                raise ValueError("Unknown checkout domain")
            if link["short_url"] == d.gateway_url:
                return
            updates["gateway_url"] = link["short_url"]
            title = "Checkout ready"
        else:
            return
    with transaction.atomic():
        m = Match.objects.select_for_update().get(pk=game.pk)
        if not Due.objects.filter(
            pk=d.pk, revision=d.revision, gateway_ref=d.gateway_ref
        ).update(**updates, revision=d.revision + 1):
            return
        record(m, None, "gateway", {"booking_id": d.booking_id})
        notify(m, [m.host_id, d.booking.leader_id], title)


def reconcile():
    if not settings.PM_RZP_KEY or not settings.PM_RZP_HOST.isdigit():
        return
    now = timezone.now()
    rows = (
        Due.objects.filter(booking__match__host_id=int(settings.PM_RZP_HOST))
        .exclude(gateway_ref="")
        .filter(Q(paid=False) | Q(refund__in=["DUE", "PROCESSING"]))
        .filter(Q(checked_at=None) | Q(checked_at__lt=now - timedelta(seconds=25)))
    )
    for d in (
        rows.select_related("booking__match")
        .defer("evidence")
        .order_by("checked_at", "pk")[:10]
    ):
        if Due.objects.filter(pk=d.pk, checked_at=d.checked_at, revision=d.revision).update(
            checked_at=now
        ):
            try:
                sync(d)
            except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
                logging.getLogger(__name__).warning(
                    "Provider check pending for contribution %s", d.pk
                )
