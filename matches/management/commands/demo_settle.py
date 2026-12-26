from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from matches.models import Match
from matches.services import lock_roster


class Command(BaseCommand):
    help = "Advance a seeded local match to its end for testing. Never runs in production."

    def add_arguments(self, parser):
        parser.add_argument("match_id", type=int)

    @transaction.atomic
    def handle(self, *args, **opts):
        if settings.PRODUCTION:
            raise CommandError("Disabled in production")
        m = (
            Match.objects.select_for_update()
            .filter(pk=opts["match_id"], host__username="captain", state="OPEN")
            .first()
        )
        if (
            not m
            or not m.publish_payload.get("demo")
            or not m.host.check_password("PitchDemo!42")
            or m.venue
            not in (
                "Madhapur Turf",
                "The Boundary Club",
                "Skyline Cricket Arena",
                "Sixes Sports Park",
                "East Side Nets",
                "The Pavilion",
            )
        ):
            raise CommandError("Select an open local sample match ID.")
        now = timezone.now()
        m.ends_at = now - timedelta(minutes=1)
        m.starts_at = m.ends_at - timedelta(hours=2)
        m.cutoff_at = m.starts_at - timedelta(hours=1)
        m.save(update_fields=["starts_at", "ends_at", "cutoff_at"])
        lock_roster(m, None, now)
        self.stdout.write(f"Locked demo. Open /matches/{m.id}/settlement/")
