import uuid
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from matches.models import Match
from matches.services import execute, publish


class Command(BaseCommand):
    help = "Create local sample accounts and upcoming matches. Does not reset data."

    def add_arguments(self, parser):
        parser.add_argument("--fresh", action="store_true", help="Add another set of games.")

    @transaction.atomic
    def handle(self, *args, **options):
        if settings.PRODUCTION:
            raise CommandError("Local sample data is disabled in production.")
        players = []
        for name in ("captain", "ravi", "meera", "arjun", "neha", "fielder"):
            u, new = User.objects.get_or_create(username=name)
            if new:
                u.set_password("PitchDemo!42")
                u.save()
            elif not u.check_password("PitchDemo!42") or u.is_staff:
                raise CommandError(
                    "A demo username belongs to a different account. No changes made."
                )
            players.append(u)
        captain, *guests = players
        if (
            not options["fresh"]
            and Match.objects.filter(
                host=captain,
                publish_payload__demo=True,
                cutoff_at__gt=timezone.now(),
                state="OPEN",
            ).exists()
        ):
            self.stdout.write("Demo games already exist. Add --fresh for another set.")
            return
        fixtures = [
            ("Madhapur Turf", "Madhapur", "hyderabad", 1, 18, 10, 6, 2000),
            ("The Boundary Club", "Kondapur", "hyderabad", 1, 20, 12, 9, 2400),
            ("Skyline Cricket Arena", "Gachibowli", "hyderabad", 2, 7, 10, 8, 1500),
            ("Sixes Sports Park", "Indiranagar", "bengaluru", 2, 16, 14, 8, 2800),
            ("East Side Nets", "Benz Circle", "vijayawada", 3, 19, 10, 5, 1200),
            ("The Pavilion", "Whitefield", "bengaluru", 4, 9, 12, 8, 1800),
        ]
        for venue, area, city, day, hour, capacity, size, price in fixtures:
            start = (timezone.localtime() + timedelta(days=day)).replace(
                hour=hour, minute=0, second=0, microsecond=0
            )
            while captain.booking_set.filter(
                status="CONFIRMED",
                match__starts_at__lt=start + timedelta(hours=2),
                match__ends_at__gt=start,
            ).exists():
                start += timedelta(days=7)
            # Fictional groups on freshly seeded games only.
            audience, women, men = {
                "Madhapur Turf": ("ALL", 2, 3),
                "The Boundary Club": ("WOMEN", 9, 0),
                "Skyline Cricket Arena": ("MEN", 0, 8),
                "Sixes Sports Park": ("ALL", 4, 4),
            }.get(venue, ("ALL", 0, 0))
            m = publish(
                captain,
                {
                    "request_id": uuid.uuid4(),
                    "city": city,
                    "venue": venue,
                    "area": area,
                    "starts_at": start,
                    "ends_at": start + timedelta(hours=2),
                    "host_size": size,
                    "audience": audience,
                    "women": women,
                    "men": men,
                    "capacity": capacity,
                    "total_inr": Decimal(price),
                },
            )
            m.publish_payload["demo"] = True
            m.save(update_fields=["publish_payload"])
            if venue == "Madhapur Turf":
                for actor, n in zip(guests, [3, 2, 2]):
                    execute(actor, m.pk, "interests", {"size": n}, uuid.uuid4())
            self.stdout.write(f"{venue} /matches/{m.pk}/")
