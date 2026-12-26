from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models.functions import TruncDate
from django.utils import timezone

from members.models.volunteer import Volunteer


class Command(BaseCommand):
    help = "Fill missing volunteer dates from the legacy timestamps"

    def handle(self, *args, **options):
        tz = timezone.get_default_timezone()
        with transaction.atomic():
            starts = Volunteer.objects.filter(start_date__isnull=True).update(
                start_date=TruncDate("added_at", tzinfo=tz)
            )
            ends = Volunteer.objects.filter(
                end_date__isnull=True, removed__isnull=False
            ).update(end_date=TruncDate("removed", tzinfo=tz))

        self.stdout.write(
            self.style.SUCCESS(f"Updated {starts} start dates and {ends} end dates")
        )
