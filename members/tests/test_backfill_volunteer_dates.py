from datetime import date, datetime, timezone
from io import StringIO

from django.core.management import call_command
from django.test import TestCase, override_settings

from members.tests.factories import VolunteerFactory


@override_settings(TIME_ZONE="Europe/Copenhagen")
class TestBackfillVolunteerDates(TestCase):
    def test_fills_missing_dates_without_overwriting_existing_dates(self):
        added = datetime(2026, 1, 1, 23, 30, tzinfo=timezone.utc)
        removed = datetime(2026, 2, 1, 23, 30, tzinfo=timezone.utc)
        missing = VolunteerFactory(added_at=added, removed=removed)
        existing_start = VolunteerFactory(
            added_at=added, removed=removed, start_date=date(2025, 1, 1)
        )
        existing_end = VolunteerFactory(
            added_at=added, removed=removed, end_date=date(2025, 2, 1)
        )
        active = VolunteerFactory(added_at=added, removed=None)

        output = StringIO()
        call_command("backfill_volunteer_dates", stdout=output)

        for volunteer in (missing, existing_start, existing_end, active):
            volunteer.refresh_from_db()
        self.assertEqual(missing.start_date, date(2026, 1, 2))
        self.assertEqual(missing.end_date, date(2026, 2, 2))
        self.assertEqual(existing_start.start_date, date(2025, 1, 1))
        self.assertEqual(existing_start.end_date, date(2026, 2, 2))
        self.assertEqual(existing_end.start_date, date(2026, 1, 2))
        self.assertEqual(existing_end.end_date, date(2025, 2, 1))
        self.assertEqual(active.start_date, date(2026, 1, 2))
        self.assertIsNone(active.end_date)
        self.assertIn("Updated 3 start dates and 2 end dates", output.getvalue())

        output = StringIO()
        call_command("backfill_volunteer_dates", stdout=output)
        self.assertIn("Updated 0 start dates and 0 end dates", output.getvalue())
