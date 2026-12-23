from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User
from catalog import store
from catalog.seed_data import FESTIVALS, PUJAS
from core import mongo
from core.phone import normalize_phone
from pandits.models import Pandit


class Command(BaseCommand):
    help = "Load the starting puja catalog and festivals into MongoDB, and create the admin user from env."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="overwrite existing catalog entries with seed data")

    def handle(self, *args, **opts):
        db = mongo.db()
        added = updated = 0
        for p in PUJAS:
            exists = db.pujas.count_documents({"slug": p["slug"]}, limit=1)
            if exists and not opts["reset"]:
                continue
            store.save_puja(dict(p))
            updated += bool(exists)
            added += not exists
        for name in FESTIVALS:
            db.festivals.update_one({"name": name}, {"$setOnInsert": {"name": name}}, upsert=True)
        self.stdout.write(f"catalog: {added} added, {updated} overwritten, {len(FESTIVALS)} festivals ensured")

        if not Pandit.objects.exists():
            phone = normalize_phone(settings.PANDIT["PHONE"])
            if not phone:
                raise CommandError("PANDIT_PHONE is not a valid phone number")
            Pandit.objects.create(name=settings.PANDIT["NAME"], phone=phone, expertise=sorted(p["slug"] for p in PUJAS))
            self.stdout.write("first Pandit created from PANDIT_NAME / PANDIT_PHONE; add more in the dashboard")

        phone, password = settings_admin()
        if phone and password:
            norm = normalize_phone(phone)
            if not norm:
                raise CommandError("ADMIN_PHONE is not a valid phone number")
            user, created = User.objects.get_or_create(phone=norm, defaults={"name": "Admin", "is_staff": True, "is_superuser": True})
            if created or opts["reset"]:
                user.set_password(password)
                user.is_staff = user.is_superuser = True
                user.save()
            self.stdout.write(f"admin user {norm}: {'created' if created else 'exists'}")
        else:
            self.stdout.write("admin user: skipped (set ADMIN_PHONE and ADMIN_PASSWORD to create one)")


def settings_admin():
    import os
    return os.environ.get("ADMIN_PHONE"), os.environ.get("ADMIN_PASSWORD")


