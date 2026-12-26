from django.core.management.base import BaseCommand

from matches.alerts import deliver


class Command(BaseCommand):
    help = "Send queued WhatsApp alerts for verified opt-ins."

    def handle(self, *args, **kwargs):
        self.stdout.write(f"Submitted {deliver()} notifications.")
