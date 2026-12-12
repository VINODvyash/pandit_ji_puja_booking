from django.core.management.base import BaseCommand, CommandError

from core import backup


class Command(BaseCommand):
    help = "Replace ALL current data with a stored backup. A safety backup of the current state is taken first."

    def add_arguments(self, parser):
        parser.add_argument("backup_id")
        parser.add_argument("--yes", action="store_true", help="confirm that current data may be replaced")

    def handle(self, *args, **opts):
        if not opts["yes"]:
            raise CommandError("This replaces all current data. Re-run with --yes to confirm.")
        try:
            res = backup.restore_backup(opts["backup_id"])
        except backup.BackupError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"restored {res['restored']}; previous state saved as {res['safety_backup']}")
