from datetime import timedelta
from decimal import Decimal
from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from members.models import Activity, ActivityType
from members.tests.factories.activity_factory import ActivityFactory


class TestActivityMinimumPrice(SimpleTestCase):
    def get_activity(self, season_fee):
        return Activity(
            end_date=timezone.now().date() + timedelta(days=1),
            season_fee=season_fee,
        )

    def test_season_activity_minimum_matches_lower_season_fee(self):
        activity = self.get_activity(Decimal("100.00"))

        self.assertEqual(activity.get_min_amount("SÆSON"), Decimal("100.00"))

    def test_season_activity_minimum_defaults_to_150_without_lower_fee(self):
        for season_fee in (None, Decimal("150.00"), Decimal("200.00")):
            with self.subTest(season_fee=season_fee):
                activity = self.get_activity(season_fee)

                self.assertEqual(activity.get_min_amount("SÆSON"), Decimal("150"))

    def test_zero_season_fee_allows_zero_minimum_activity_price(self):
        activity = self.get_activity(Decimal("0.00"))

        self.assertEqual(activity.get_min_amount("SÆSON"), Decimal("0.00"))


class TestSeasonActivityTypeMigration(TestCase):
    def setUp(self):
        self.migration = import_module(
            "members.migrations.0128_rename_activity_type_season"
        )
        self.schema_editor = SimpleNamespace(connection=connection)
        self.migration.backwards(apps, self.schema_editor)
        self.old_type = ActivityType.objects.get(pk="FORLØB")
        self.activity = ActivityFactory(activitytype=self.old_type)

    def test_renames_type_and_preserves_activities_in_both_directions(self):
        description = self.old_type.description
        self.migration.forwards(apps, self.schema_editor)

        self.activity.refresh_from_db()
        season = ActivityType.objects.get(pk="SÆSON")
        self.assertEqual(season.display_name, "Sæson")
        self.assertEqual(season.description, description)
        self.assertEqual(self.activity.activitytype_id, "SÆSON")
        self.assertFalse(ActivityType.objects.filter(pk="FORLØB").exists())

        self.migration.backwards(apps, self.schema_editor)

        self.activity.refresh_from_db()
        self.assertEqual(self.activity.activitytype_id, "FORLØB")
        self.assertEqual(ActivityType.objects.get(pk="FORLØB").display_name, "Forløb")
        self.assertFalse(ActivityType.objects.filter(pk="SÆSON").exists())

    def test_rejects_existing_destination_without_changing_activities(self):
        ActivityType.objects.create(
            id="SÆSON", display_name="Sæson", description="Eksisterende type"
        )

        with self.assertRaisesRegex(RuntimeError, "already exists"):
            self.migration.forwards(apps, self.schema_editor)

        self.activity.refresh_from_db()
        self.assertEqual(self.activity.activitytype_id, "FORLØB")
        self.assertTrue(ActivityType.objects.filter(pk="FORLØB").exists())
