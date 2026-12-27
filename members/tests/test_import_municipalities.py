from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.test import TestCase

from members.models import Municipality


class ImportMunicipalitiesTest(TestCase):
    def setUp(self):
        self.existing = Municipality.objects.create(
            name="Existing",
            address="Old address",
            zipcode="1111",
            city="Old city",
            dawa_id="0001",
            region="Region Østdanmark",
        )
        self.other = Municipality.objects.create(
            name="Other", address="Other address", zipcode="2222", city="Other city"
        )
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.csv_file = Path(self.directory.name) / "municipalities.csv"
        self.csv_file.write_text(
            "Existing;New address;3333;New city;0003\n"
            "New;New street;4444;New town;0004\n",
            encoding="utf-8",
        )

    def test_keep_existing_updates_by_name_and_preserves_other_records(self):
        output = StringIO()
        call_command(
            "import_municipalities",
            str(self.csv_file),
            "--keep-existing",
            stdout=output,
        )

        self.existing.refresh_from_db()
        self.assertEqual(self.existing.address, "New address")
        self.assertEqual(self.existing.zipcode, "3333")
        self.assertEqual(self.existing.city, "New city")
        self.assertEqual(self.existing.dawa_id, "0003")
        self.assertEqual(self.existing.region, "Region Østdanmark")
        self.assertTrue(Municipality.objects.filter(pk=self.other.pk).exists())
        self.assertEqual(Municipality.objects.count(), 3)
        self.assertTrue(
            Municipality.objects.filter(name="New", dawa_id="0004").exists()
        )
        self.assertIn("Updated municipality: Existing", output.getvalue())

        call_command(
            "import_municipalities",
            str(self.csv_file),
            "--keep-existing",
            stdout=output,
        )
        self.assertEqual(Municipality.objects.count(), 3)

    def test_default_replaces_existing_records(self):
        call_command("import_municipalities", str(self.csv_file), stdout=StringIO())

        self.assertFalse(Municipality.objects.filter(pk=self.existing.pk).exists())
        self.assertFalse(Municipality.objects.filter(pk=self.other.pk).exists())
        self.assertEqual(Municipality.objects.count(), 2)
        self.assertEqual(Municipality.objects.get(name="Existing").region, "")
