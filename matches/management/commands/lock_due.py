from django.core.management.base import BaseCommand

from matches.gateway import reconcile
from matches.services import close_due


class Command(BaseCommand):
    help = "Lock all due rosters once. Schedule every minute in production."

    def handle(self, *args, **options):
        self.stdout.write(f"Locked {close_due()} matches.")
        reconcile()
