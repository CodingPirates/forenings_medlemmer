from unittest.mock import patch

import requests
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from members.admin.address_admin import AddressAdminForm
from members.models import Activity, Address, Department, Municipality, Union
from members.tests.factories import PersonFactory
from members.utils.address_lookup import wash_address


class AddressAdminTest(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username="address-admin", password="password"
        )
        PersonFactory(user=self.user, address_invalid=True)
        self.client.force_login(self.user)
        self.address = Address.objects.create(
            streetname="Piratvej",
            housenumber="10",
            zipcode="5000",
            city="Odense",
            region="Region Syddanmark",
            descriptiontext="Klubhuset",
        )
        self.data = {
            "streetname": "Piratvej",
            "housenumber": "10",
            "zipcode": "5000",
            "city": "Odense",
            "region": "Region Syddanmark",
            "created_by": "0",
        }
        self.parsed = {
            "streetname": "Nyvej",
            "housenumber": "42",
            "floor": "1",
            "door": "th",
            "placename": "",
            "zipcode": "8000",
            "city": "Aarhus C",
            "region": "Region Midtjylland",
            "municipality_name": "Aarhus",
            "id_lokalid": "new-id",
            "latitude": None,
            "longitude": None,
        }

    @patch("members.admin.address_admin.wash_address", return_value=("new-id", 1000))
    @patch("members.admin.address_admin.parse_address_data")
    @patch("members.admin.address_admin.get_address_by_id")
    def test_selected_address_is_normalized_and_saved(self, lookup, parse, wash):
        lookup.return_value = {"adresse": {}}
        parse.return_value = {
            **self.parsed,
            "latitude": 56.12345678,
            "longitude": 10.12345678,
        }
        form = AddressAdminForm(
            data={**self.data, "region": "", "selected_address_id": "new-id"},
            instance=self.address,
        )

        self.assertTrue(form.is_valid(), form.errors)
        address = form.save()
        address.refresh_from_db()
        self.assertEqual(address.streetname, "Nyvej")
        self.assertEqual(address.ext_address_id, "new-id")
        self.assertEqual(address.ext_address_accuracy, "1000")
        self.assertEqual(address.municipality, "Aarhus")
        self.assertEqual(address.region, "Region Midtjylland")
        self.assertEqual(str(address.latitude), "56.123457")
        self.assertEqual(str(address.longitude), "10.123457")
        lookup.assert_called_once_with("new-id")
        wash.assert_called_once_with("Nyvej 42 1 th, 8000 Aarhus C")

    def test_register_fields_ignore_submitted_values(self):
        self.address.ext_address_id = "old-id"
        self.address.ext_address_accuracy = "999"
        form = AddressAdminForm(
            data={
                **self.data,
                "ext_address_id": "forged-id",
                "ext_address_accuracy": "1000",
            },
            instance=self.address,
        )
        self.assertTrue(form.is_valid(), form.errors)
        address = form.save()
        self.assertEqual(address.ext_address_id, "old-id")
        self.assertEqual(address.ext_address_accuracy, "999")

    @patch("members.admin.address_admin.wash_address", return_value=("other-id", 1000))
    @patch("members.admin.address_admin.parse_address_data")
    @patch("members.admin.address_admin.get_address_by_id")
    def test_unmatched_wash_is_rejected(self, lookup, parse, wash):
        lookup.return_value = {"adresse": {}}
        parse.return_value = self.parsed
        form = AddressAdminForm(data={**self.data, "selected_address_id": "new-id"})
        self.assertFalse(form.is_valid())
        self.assertIn("search_address", form.errors)

    def test_manual_address_still_requires_region(self):
        form = AddressAdminForm(data={**self.data, "region": "", "manual_entry": "on"})
        self.assertFalse(form.is_valid())
        self.assertIn("region", form.errors)

    @patch("members.admin.address_admin.get_address_by_id")
    def test_manual_edit_clears_previous_register_id(self, lookup):
        self.address.ext_address_id = "old-id"
        self.address.ext_address_accuracy = "999"
        form = AddressAdminForm(
            data={
                **self.data,
                "streetname": "Anden vej",
                "manual_entry": "on",
                "selected_address_id": "old-id",
                "ext_address_id": "old-id",
                "ext_address_accuracy": "999",
            },
            instance=self.address,
        )
        self.assertTrue(form.is_valid(), form.errors)
        address = form.save()
        self.assertEqual(address.streetname, "Anden vej")
        self.assertEqual(address.ext_address_id, "")
        self.assertEqual(address.ext_address_accuracy, "")
        lookup.assert_not_called()

    @patch("members.admin.address_admin.get_address_by_id")
    def test_lookup_failure_is_a_form_error(self, lookup):
        lookup.side_effect = requests.RequestException("unavailable")
        form = AddressAdminForm(data={**self.data, "selected_address_id": "new-id"})
        self.assertFalse(form.is_valid())
        self.assertIn("search_address", form.errors)

    def test_autocomplete_and_selected_choices_show_description(self):
        for model in (Activity, Department, Union):
            with self.subTest(model=model):
                response = self.client.get(
                    reverse("admin:members_address_autocomplete"),
                    {
                        "app_label": "members",
                        "model_name": model._meta.model_name,
                        "field_name": "address",
                        "term": "Klubhuset",
                    },
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.json()["results"][0]["text"],
                    "Klubhuset - Piratvej 10, 5000 Odense",
                )
                request = RequestFactory().get("/")
                request.user = self.user
                field = admin.site._registry[model].formfield_for_foreignkey(
                    model._meta.get_field("address"), request
                )
                self.assertEqual(
                    field.label_from_instance(self.address),
                    "Klubhuset - Piratvej 10, 5000 Odense",
                )
                self.assertContains(
                    self.client.get(reverse("admin:members_address_add")),
                    "data-address-data-url=",
                )
        self.assertEqual(str(self.address), "Piratvej 10, 5000 Odense")

    @patch("members.utils.address_lookup.etrs89_to_wgs84", return_value=(56.1, 10.2))
    @patch("members.admin.address_admin.wash_address", return_value=("new-id", 1000))
    @patch("members.admin.address_admin.get_address_by_id")
    def test_address_data(self, lookup, wash, transform):
        Municipality.objects.create(
            name="Aarhus", dawa_id="0751", region="Region Midtjylland"
        )
        lookup.return_value = {
            "adresse": {
                "id_lokalid": "new-id",
                "husnummer": {
                    "navngivenvejkommunedel": {"kommune": "0751"},
                    "postnummer": {"postnr": "8000", "navn": "Aarhus C"},
                    "adgangspunkt": {"koordinater": {"x": 1, "y": 2}},
                },
            }
        }
        url = reverse("admin:members_address_data")
        response = self.client.get(url, {"id": "new-id"})
        self.assertEqual(
            response.json(),
            {
                "name": "Aarhus",
                "region": "Region Midtjylland",
                "latitude": 56.1,
                "longitude": 10.2,
                "accuracy": 1000,
            },
        )
        transform.assert_called_once_with(1, 2)
        lookup.return_value = None
        self.assertEqual(self.client.get(url, {"id": "unknown"}).status_code, 404)

    @patch("members.admin.address_admin.parse_address_data")
    @patch("members.admin.address_admin.get_address_by_id")
    @patch("members.admin.address_admin.wash_address", return_value=("new-id", 990))
    def test_manual_lookup_returns_result_without_saving(self, wash, lookup, parse):
        lookup.return_value = {"adresse": {}}
        parse.return_value = self.parsed
        response = self.client.post(
            reverse("admin:members_address_manual_lookup"), self.data
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["label"], "Nyvej 42 1 th, 8000 Aarhus C")
        self.assertEqual(response.json()["accuracy"], 990)
        self.assertEqual(response.json()["address"]["id_lokalid"], "new-id")
        self.assertEqual(Address.objects.count(), 1)
        self.address.refresh_from_db()
        self.assertEqual(self.address.streetname, "Piratvej")
        wash.assert_called_once_with("Piratvej 10, 5000 Odense")

    @patch("members.admin.address_admin.wash_address", return_value=None)
    def test_manual_lookup_can_search_without_city(self, wash):
        response = self.client.post(
            reverse("admin:members_address_manual_lookup"), {**self.data, "city": ""}
        )
        self.assertEqual(response.status_code, 422)
        wash.assert_called_once_with("Piratvej 10, 5000")

    @patch("members.admin.address_admin.wash_address")
    def test_manual_lookup_reports_invalid_or_unmatched_address(self, wash):
        url = reverse("admin:members_address_manual_lookup")
        response = self.client.post(url, {**self.data, "streetname": ""})
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.json())
        wash.assert_not_called()
        wash.return_value = None
        response = self.client.post(url, self.data)
        self.assertEqual(response.status_code, 422)
        self.assertIn("error", response.json())
        self.assertEqual(self.client.get(url).status_code, 405)

    @patch("members.admin.address_admin.wash_address")
    def test_manual_lookup_reports_service_failure(self, wash):
        wash.side_effect = requests.RequestException("unavailable")
        response = self.client.post(
            reverse("admin:members_address_manual_lookup"), self.data
        )
        self.assertEqual(response.status_code, 502)
        self.assertIn("error", response.json())

    @override_settings(USE_ADRESSEVASK_ON_SAVE=True)
    @patch("members.models.address.Address.get_ext_address_data")
    @patch("members.admin.address_admin.wash_address", return_value=("new-id", 1000))
    @patch("members.admin.address_admin.parse_address_data")
    @patch("members.admin.address_admin.get_address_by_id")
    def test_selected_address_preserves_custom_coordinates(
        self, lookup, parse, address_wash, model_wash
    ):
        lookup.return_value = {"adresse": {}}
        parse.return_value = {**self.parsed, "latitude": 56.1, "longitude": 10.2}
        form = AddressAdminForm(
            data={
                **self.data,
                "selected_address_id": "new-id",
                "ext_address_overwrite": "on",
                "latitude": "55.123456",
                "longitude": "12.123456",
            },
            instance=self.address,
        )
        self.assertTrue(form.is_valid(), form.errors)
        address = form.save()
        address.refresh_from_db()
        self.assertEqual(str(address.latitude), "55.123456")
        self.assertEqual(str(address.longitude), "12.123456")
        self.assertEqual(address.ext_address_id, "new-id")
        address_wash.assert_called_once()
        model_wash.assert_not_called()

    @patch("members.models.address.parse_address_data")
    @patch("members.models.address.get_address_by_id")
    def test_address_wash_preserves_manual_region_if_lookup_is_incomplete(
        self, lookup, parse
    ):
        self.address.ext_address_id = "new-id"
        self.address.municipality = "Manuel kommune"
        lookup.return_value = {"adresse": {}}
        parse.return_value = {**self.parsed, "region": "", "municipality_name": ""}

        self.assertTrue(self.address.get_ext_address_data())
        self.assertEqual(self.address.region, "Region Syddanmark")
        self.assertEqual(self.address.municipality, "Manuel kommune")

    @patch("members.utils.address_lookup.requests.request")
    def test_wash_only_accepts_current_accurate_results(self, request):
        response = request.return_value
        response.status_code = 200
        response.json.return_value = {
            "vaskestatus": {"kode": 1000},
            "vaskeresultat": {"status": 3, "adresse_id_lokalid": "new-id"},
        }
        self.assertEqual(wash_address("Nyvej 42, 8000 Aarhus C"), ("new-id", 1000))
        response.json.return_value["vaskestatus"]["kode"] = 899
        self.assertIsNone(wash_address("Nyvej 42, 8000 Aarhus C"))
        response.json.return_value["vaskestatus"]["kode"] = 1000
        response.json.return_value["vaskeresultat"]["status"] = 2
        self.assertIsNone(wash_address("Nyvej 42, 8000 Aarhus C"))
        response.status_code = 503
        with self.assertRaises(requests.HTTPError):
            wash_address("Nyvej 42, 8000 Aarhus C")
