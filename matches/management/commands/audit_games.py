from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from matches.models import Due, Match
from matches.services import roster, split


class Command(BaseCommand):
    help = "Check counts, immutable dues and the audit trail without changing data."

    def handle(self, *args, **options):
        bad = []
        for pk in Match.objects.values_list("pk", flat=True):
            with transaction.atomic():
                m = Match.objects.select_for_update().get(pk=pk)
                groups = list(roster(m).values_list("id", "size"))
                dues = dict(
                    Due.objects.filter(booking__match=m).values_list(
                        "booking_id", "amount_paise"
                    )
                )
                if m.state == "CANCELLED" and dues:
                    groups = list(
                        m.bookings.filter(status="CANCELLED").values_list("id", "size")
                    )
                expected = (
                    split(m.total_paise, groups)
                    if groups and m.state in ("LOCKED", "COMPLETED", "CANCELLED")
                    else {}
                )
                if (
                    sum(size for _, size in roster(m).values_list("id", "size")) != m.confirmed
                    or dues != expected
                    or m.events.count() != m.version
                ):
                    bad.append(pk)
        if bad:
            raise CommandError(f"Review matches {bad}")
        self.stdout.write("All match counts, versions and ledgers agree.")
