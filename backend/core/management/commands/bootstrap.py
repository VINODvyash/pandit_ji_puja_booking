from django.core.management import call_command
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "First-run setup, safe to repeat: migrate PostgreSQL, create the throttle cache table, seed MongoDB, create the admin."

    def handle(self, *args, **opts):
        call_command("migrate", interactive=False, verbosity=0)
        call_command("createcachetable", verbosity=0)
        call_command("seed")
        self.stdout.write(self.style.SUCCESS("bootstrap complete"))
