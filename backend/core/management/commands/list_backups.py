from django.core.management.base import BaseCommand

from core import backup


class Command(BaseCommand):
    help = "List stored backups (newest first)."

    def handle(self, *args, **opts):
        rows = backup.list_backups()
        if not rows:
            self.stdout.write("no backups yet")
        for m in rows:
            self.stdout.write(f"{m['backup_id']}  {m['kind']:<11} {m['size_bytes']:>9} B  expires {m['expires_at']:%Y-%m-%d}")
