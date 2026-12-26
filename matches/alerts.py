"""Store alerts with the booking transaction. External delivery runs separately."""

import json
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from twilio.http.http_client import TwilioHttpClient
from twilio.rest import Client

from .models import Alert, Preferences


def ready():
    return bool(
        settings.PM_WHATSAPP_ENABLED
        and settings.TWILIO_ACCOUNT_SID
        and settings.TWILIO_AUTH_TOKEN
        and settings.PM_VERIFY_SID
        and settings.PM_WHATSAPP_FROM
        and settings.PM_CONTENT_SID
    )


def client():
    return Client(
        settings.TWILIO_ACCOUNT_SID,
        settings.TWILIO_AUTH_TOKEN,
        http_client=TwilioHttpClient(timeout=8),
    )


def verify_service():
    return client().verify.v2.services(settings.PM_VERIFY_SID)


def notify(m, recipients, title):
    users = set(recipients)
    enabled = set()
    if ready():
        enabled = set(
            Preferences.objects.filter(user_id__in=users)
            .exclude(whatsapp_number="")
            .values_list("user_id", flat=True)
        )
    Alert.objects.bulk_create(
        [
            Alert(
                user_id=i, match=m, title=title, delivery="queued" if i in enabled else "in_app"
            )
            for i in users
        ]
    )


def active(m):
    return m.bookings.filter(status="CONFIRMED").values_list("leader_id", flat=True)


def deliver(limit=10):
    if not ready():
        return 0
    sent = 0
    for item in Alert.objects.filter(delivery="queued").order_by("pk")[:limit]:
        # Claim before contacting the provider so overlapping workers cannot duplicate a send.
        if not Alert.objects.filter(pk=item.pk, delivery="queued").update(delivery="sending"):
            continue
        number = (
            Preferences.objects.filter(user_id=item.user_id)
            .values_list("whatsapp_number", flat=True)
            .first()
        )
        if not number or item.created_at < timezone.now() - timedelta(hours=24):
            item.delivery = "skipped"
        else:
            try:
                result = client().messages.create(
                    from_="whatsapp:" + settings.PM_WHATSAPP_FROM,
                    to="whatsapp:" + number,
                    content_sid=settings.PM_CONTENT_SID,
                    content_variables=json.dumps({"1": str(item.match_id), "2": item.title}),
                )
                item.provider_id = result.sid
                item.delivery = "submitted"
                sent += 1
            except Exception:  # noqa: BLE001 - avoid logging phone numbers and provider credentials
                item.delivery = "failed"
        item.save(update_fields=["delivery", "provider_id"])
    return sent
