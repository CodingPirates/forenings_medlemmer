from datetime import date
from unittest.mock import patch

from django.contrib.admin.models import LogEntry
from django.contrib.contenttypes.models import ContentType
from django.test import TestCase
from django.urls import reverse

from members.models.person import Person
from members.tests.factories import PersonFactory


class TestPersonUpdateHistory(TestCase):
    def setUp(self):
        self.parent = PersonFactory(
            name="Anna Hansen",
            birthday=date(1980, 1, 1),
            gender=Person.FEMALE,
            streetname="Gamlevej",
            housenumber="1",
            zipcode="3450",
            city="Allerød",
            floor="",
            door="",
            placename="",
            dawa_id="",
        )
        self.client.force_login(self.parent.user)

    def form_data(self, person):
        return {
            "name": person.name,
            "birthday": person.birthday.isoformat(),
            "gender": person.gender,
            "email": person.email,
            "phone": person.phone,
            "streetname": person.streetname,
            "housenumber": person.housenumber,
            "zipcode": person.zipcode,
            "city": person.city,
            "floor": person.floor,
            "door": person.door,
            "placename": person.placename,
            "dawa_id": person.dawa_id,
            "address_global": "False",
        }

    def history(self, person):
        return LogEntry.objects.filter(
            content_type=ContentType.objects.get_for_model(person),
            object_id=str(person.pk),
        )

    def test_changed_person_fields_show_old_and_new_values(self):
        data = self.form_data(self.parent)
        data.update(name="Anna Jensen", streetname="Nyvej", housenumber="2")

        response = self.client.post(
            reverse("person_update", args=[self.parent.pk]), data
        )

        self.assertEqual(response.status_code, 302)
        self.parent.refresh_from_db()
        self.assertEqual(self.parent.streetname, "Nyvej")
        log = self.history(self.parent).get()
        self.assertEqual(log.user_id, self.parent.user_id)
        self.assertIn('Navn: "Anna Hansen" → "Anna Jensen"', log.change_message)
        self.assertIn('Vejnavn: "Gamlevej" → "Nyvej"', log.change_message)
        self.assertIn('Husnummer: "1" → "2"', log.change_message)
        self.assertNotIn("Postnummer:", log.change_message)

    def test_unchanged_form_does_not_create_history(self):
        response = self.client.post(
            reverse("person_update", args=[self.parent.pk]), self.form_data(self.parent)
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(self.history(self.parent).exists())

    def test_choice_and_date_changes_show_readable_values(self):
        data = self.form_data(self.parent)
        data.update(gender=Person.MALE, birthday="1981-02-03")

        response = self.client.post(
            reverse("person_update", args=[self.parent.pk]), data
        )

        self.assertEqual(response.status_code, 302)
        message = self.history(self.parent).get().change_message
        self.assertIn('Køn: "Kvinde" → "Mand"', message)
        self.assertIn('Fødselsdato: "1980-01-01" → "1981-02-03"', message)

    def test_family_address_change_logs_each_persons_own_previous_address(self):
        child = PersonFactory(
            family=self.parent.family,
            user=None,
            membertype=Person.CHILD,
            streetname="Andenvej",
            housenumber="3",
        )
        data = self.form_data(self.parent)
        data.update(streetname="Nyvej", address_global="True")

        response = self.client.post(
            reverse("person_update", args=[self.parent.pk]), data
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn(
            'Vejnavn: "Gamlevej" → "Nyvej"',
            self.history(self.parent).get().change_message,
        )
        child_log = self.history(child).get()
        self.assertEqual(child_log.user_id, self.parent.user_id)
        self.assertIn('Vejnavn: "Andenvej" → "Nyvej"', child_log.change_message)

    def test_creating_child_logs_address_updates_to_existing_relatives(self):
        data = self.form_data(self.parent)
        data.update(
            name="Barn Hansen",
            birthday="2015-01-01",
            streetname="Nyvej",
            address_global="True",
        )

        response = self.client.post(reverse("person_add", args=[Person.CHILD]), data)

        self.assertEqual(response.status_code, 302)
        child = Person.objects.get(name="Barn Hansen", family=self.parent.family)
        self.assertFalse(self.history(child).exists())
        self.assertIn(
            'Vejnavn: "Gamlevej" → "Nyvej"',
            self.history(self.parent).get().change_message,
        )

    def test_other_family_member_cannot_be_edited_or_logged(self):
        other = PersonFactory()
        data = self.form_data(self.parent)
        data["streetname"] = "Nyvej"

        response = self.client.post(reverse("person_update", args=[other.pk]), data)

        self.assertContains(
            response, "Du kan kun redigere en person i din egen familie"
        )
        self.assertFalse(self.history(other).exists())

    def test_logging_failure_rolls_back_person_update(self):
        data = self.form_data(self.parent)
        data["streetname"] = "Nyvej"

        with patch(
            "members.views.UpdatePersonFromForm.log_person_changes",
            side_effect=RuntimeError("log failure"),
        ):
            with self.assertRaisesMessage(RuntimeError, "log failure"):
                self.client.post(reverse("person_update", args=[self.parent.pk]), data)

        self.parent.refresh_from_db()
        self.assertEqual(self.parent.streetname, "Gamlevej")
