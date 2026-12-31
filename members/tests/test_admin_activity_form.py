from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from forenings_medlemmer.settings import MINIMUM_SEASON_PRICE_IN_DKK
from members.admin.activity_admin import ActivityAdminForm
from members.models import ActivityType
from members.tests.factories.activity_factory import ActivityFactory


class SeasonFeeActivityForm(ActivityAdminForm):
    class Meta(ActivityAdminForm.Meta):
        fields = ("activitytype", "season_fee", "season_fee_change_reason")


class ReadonlySeasonFeeActivityForm(ActivityAdminForm):
    class Meta(ActivityAdminForm.Meta):
        fields = ("activitytype",)


class ActivityAdminFormTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.forloeb, _ = ActivityType.objects.get_or_create(
            id="FORLØB",
            defaults={"display_name": "Forløb", "description": "Forløb description"},
        )
        cls.arrangement, _ = ActivityType.objects.get_or_create(
            id="ARRANGEMENT",
            defaults={
                "display_name": "Arrangement",
                "description": "Arrangement description",
            },
        )

    def test_changing_arrangement_to_season_sets_default_fee_before_validation(self):
        today = timezone.localdate()
        activity = ActivityFactory(
            activitytype=self.arrangement,
            season_fee=Decimal("0.00"),
            season_fee_change_reason="",
            start_date=today - timedelta(days=60),
            end_date=today - timedelta(days=30),
            signup_closing=today - timedelta(days=60),
        )
        form = SeasonFeeActivityForm(
            data={
                "activitytype": self.forloeb.pk,
                "season_fee": "0.00",
                "season_fee_change_reason": "",
            },
            instance=activity,
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["season_fee"], MINIMUM_SEASON_PRICE_IN_DKK)
        form.save()
        activity.refresh_from_db()
        self.assertEqual(activity.season_fee, MINIMUM_SEASON_PRICE_IN_DKK)

    def test_changing_type_with_readonly_fee_updates_it(self):
        today = timezone.localdate()
        activity = ActivityFactory(
            activitytype=self.arrangement,
            season_fee=Decimal("0.00"),
            season_fee_change_reason="",
            start_date=today - timedelta(days=60),
            end_date=today - timedelta(days=30),
            signup_closing=today - timedelta(days=60),
        )
        form = ReadonlySeasonFeeActivityForm(
            data={"activitytype": self.forloeb.pk}, instance=activity
        )

        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        activity.refresh_from_db()
        self.assertEqual(activity.season_fee, MINIMUM_SEASON_PRICE_IN_DKK)

    def test_changing_season_to_arrangement_sets_zero_fee(self):
        today = timezone.localdate()
        activity = ActivityFactory(
            activitytype=self.forloeb,
            season_fee=MINIMUM_SEASON_PRICE_IN_DKK,
            season_fee_change_reason="",
            start_date=today - timedelta(days=60),
            end_date=today - timedelta(days=50),
            signup_closing=today - timedelta(days=60),
        )
        form = SeasonFeeActivityForm(
            data={
                "activitytype": self.arrangement.pk,
                "season_fee": str(MINIMUM_SEASON_PRICE_IN_DKK),
                "season_fee_change_reason": "",
            },
            instance=activity,
        )

        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        activity.refresh_from_db()
        self.assertEqual(activity.season_fee, Decimal("0.00"))

    def test_reasoned_season_fee_override_is_preserved(self):
        today = timezone.localdate()
        activity = ActivityFactory(
            activitytype=self.arrangement,
            season_fee=Decimal("0.00"),
            season_fee_change_reason="",
            start_date=today - timedelta(days=60),
            end_date=today - timedelta(days=30),
            signup_closing=today - timedelta(days=60),
        )
        form = SeasonFeeActivityForm(
            data={
                "activitytype": self.forloeb.pk,
                "season_fee": "100.00",
                "season_fee_change_reason": "Aftalt reduceret bidrag",
            },
            instance=activity,
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["season_fee"], Decimal("100.00"))

    def test_changed_fee_without_reason_is_rejected(self):
        today = timezone.localdate()
        activity = ActivityFactory(
            activitytype=self.arrangement,
            season_fee=Decimal("0.00"),
            season_fee_change_reason="",
            start_date=today - timedelta(days=60),
            end_date=today - timedelta(days=30),
            signup_closing=today - timedelta(days=60),
        )
        form = SeasonFeeActivityForm(
            data={
                "activitytype": self.forloeb.pk,
                "season_fee": "100.00",
                "season_fee_change_reason": "",
            },
            instance=activity,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("season_fee_change_reason", form.errors)
