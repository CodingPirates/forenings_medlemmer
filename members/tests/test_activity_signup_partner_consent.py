from datetime import date, timedelta

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from members.forms import ActivitySignupForm
from members.models import Activity, ActivityParticipant, ActivityType
from members.tests.factories import ActivityFactory, PersonFactory


class TestActivitySignupPartnerConsentForm(SimpleTestCase):
    def setUp(self):
        self.activity = Activity(pk=1, partners="Lego, Visma")
        self.snapshot = (
            ActivitySignupForm(activity=self.activity)
            .fields["partners_snapshot"]
            .initial
        )

    def form(self, photo, partner=None):
        return ActivitySignupForm(
            data={
                "photo_permission": photo,
                "share_photos_with_partners": partner or "",
                "partners_snapshot": self.snapshot,
                "read_conditions": "YES",
            },
            activity=self.activity,
        )

    def test_no_photos_forces_no_sharing_even_if_yes_is_submitted(self):
        for partner in ("YES", "NO", None):
            with self.subTest(partner=partner):
                form = self.form(ActivityParticipant.PHOTO_NOTOK, partner)
                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(form.cleaned_data["share_photos_with_partners"], "NO")

    def test_photo_permission_requires_explicit_partner_choice(self):
        form = self.form(ActivityParticipant.PHOTO_OK)
        self.assertFalse(form.is_valid())
        self.assertIn("share_photos_with_partners", form.errors)
        for choice in ("YES", "NO"):
            form = self.form(ActivityParticipant.PHOTO_OK, choice)
            self.assertTrue(form.is_valid(), form.errors)
            self.assertEqual(form.cleaned_data["share_photos_with_partners"], choice)

    def test_partner_list_change_invalidates_the_form(self):
        self.activity.partners = "Lego, Ny partner"
        form = self.form(ActivityParticipant.PHOTO_OK, "YES")
        self.assertFalse(form.is_valid())
        self.assertIn("samarbejdspartnere er ændret", str(form.non_field_errors()))


class TestActivitySignupPartnerConsentView(TestCase):
    def setUp(self):
        today = timezone.localdate()
        activity_type, _ = ActivityType.objects.get_or_create(
            id="ARRANGEMENT",
            defaults={"display_name": "Arrangement", "description": "Arrangement"},
        )
        self.activity = ActivityFactory(
            activitytype=activity_type,
            partners="Lego, Visma",
            start_date=today + timedelta(days=1),
            end_date=today + timedelta(days=2),
            signup_closing=today + timedelta(days=1),
            open_invite=True,
            min_age=7,
            max_age=17,
            max_participants=30,
            price_in_dkk=0,
        )
        self.parent = PersonFactory(membertype="PA")
        self.child = PersonFactory(
            family=self.parent.family,
            membertype="CH",
            birthday=date(today.year - 10, 1, 1),
            user=None,
        )
        self.client.force_login(self.parent.user)
        self.url = reverse("activity_signup", args=[self.activity.pk, self.child.pk])

    def test_no_photo_permission_cannot_save_partner_consent(self):
        response = self.client.get(self.url)
        self.assertContains(response, "Aktivitetens samarbejdspartnere:")
        self.assertContains(response, "<li>Lego</li>", html=True)
        self.assertContains(response, "<li>Visma</li>", html=True)
        snapshot = response.context["signupform"].fields["partners_snapshot"].initial

        response = self.client.post(
            self.url,
            {
                "photo_permission": ActivityParticipant.PHOTO_NOTOK,
                "share_photos_with_partners": "YES",
                "partners_snapshot": snapshot,
                "read_conditions": "YES",
            },
        )

        self.assertEqual(response.status_code, 302)
        participant = ActivityParticipant.objects.get(
            activity=self.activity, person=self.child
        )
        self.assertFalse(participant.share_photos_with_partners)
        self.assertEqual(participant.consented_partners, "")
