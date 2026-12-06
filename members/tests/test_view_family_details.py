from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from members.models import Family
from members.tests.factories import PersonFactory


class FamilyDetailsEmailPreferenceTest(TestCase):
    def setUp(self):
        self.person = PersonFactory()
        self.family = self.person.family
        self.other_person = PersonFactory()
        self.client.force_login(self.person.user)
        self.url = reverse("family_detail")

    def test_preference_reflects_saved_value(self):
        self.family.dont_send_mails = True
        self.family.save()

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            response.context["email_preference_form"]["dont_send_mails"].value()
        )
        self.assertContains(response, 'name="dont_send_mails"')

    def test_changes_are_scoped_to_own_family_and_logged(self):
        content_type = ContentType.objects.get_for_model(Family)
        for data, expected in [({"dont_send_mails": "on"}, True), ({}, False)]:
            response = self.client.post(
                self.url, {**data, "family": self.other_person.family_id}
            )
            self.assertRedirects(response, self.url)
            self.family.refresh_from_db()
            self.other_person.family.refresh_from_db()
            self.assertEqual(self.family.dont_send_mails, expected)
            self.assertFalse(self.other_person.family.dont_send_mails)
            entry = LogEntry.objects.filter(
                content_type=content_type, object_id=str(self.family.pk)
            ).latest("action_time", "pk")
            self.assertEqual(entry.user, self.person.user)
            self.assertEqual(entry.action_flag, CHANGE)
            self.assertIn("Vil ikke kontaktes", entry.get_change_message())

        self.assertEqual(
            LogEntry.objects.filter(
                content_type=content_type, object_id=str(self.family.pk)
            ).count(),
            2,
        )

    def test_unchanged_preference_is_not_logged(self):
        self.client.post(self.url, {})
        self.assertFalse(
            LogEntry.objects.filter(
                content_type=ContentType.objects.get_for_model(Family),
                object_id=str(self.family.pk),
            ).exists()
        )

    def test_anonymous_user_cannot_change_preference(self):
        self.client.logout()
        response = self.client.post(self.url, {"dont_send_mails": "on"})
        self.assertEqual(response.status_code, 302)
        self.family.refresh_from_db()
        self.assertFalse(self.family.dont_send_mails)
