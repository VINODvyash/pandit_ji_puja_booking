from pathlib import Path

from django.core.management.base import BaseCommand

from core import backup


class Command(BaseCommand):
    help = "Take a snapshot of all data into MongoDB and delete snapshots older than the retention period (30 days)."

    def add_arguments(self, parser):
        parser.add_argument("--to-file", help="also write the snapshot to this .json.gz file (for an off-site copy)")

    def handle(self, *args, **opts):
        meta = backup.create_backup("manual", "cli")
        removed = backup.prune_backups()
        self.stdout.write(f"backup {meta['backup_id']}: {meta['size_bytes']} bytes, kept until {meta['expires_at']:%Y-%m-%d}")
        self.stdout.write("contents: " + ", ".join(f"{k}={v}" for k, v in meta["counts"].items()))
        if removed:
            self.stdout.write(f"removed {removed} expired backup(s)")
        if opts["to_file"]:
            Path(opts["to_file"]).write_bytes(backup.read_blob(meta["backup_id"]))
            self.stdout.write(f"copy written to {opts['to_file']}")
