from django.test import RequestFactory, TestCase

from members.admin.department_admin import DepartmentAdmin
from members.models import Department
from members.tests.factories import DepartmentFactory, PersonFactory


class TestDepartmentAdminExport(TestCase):
    def test_export_department_list_csv_excludes_department_leaders(self):
        department = DepartmentFactory(name="Test Department")
        leader = PersonFactory(
            name="Test Leader",
            email="leader@example.com",
            phone="12345678",
        )
        department.department_leaders.add(leader)

        response = DepartmentAdmin(Department, None).export_department_list_csv(
            RequestFactory().get("/admin/"),
            Department.objects.filter(pk=department.pk),
        )

        csv_content = response.content.decode("utf-8-sig")
        header, row = csv_content.strip().splitlines()

        self.assertEqual(
            response["Content-Disposition"], 'attachment; filename="afdelinger.csv"'
        )
        self.assertNotIn("Kaptajn", header)
        self.assertIn("Test Department", row)
        self.assertNotIn("Test Leader", csv_content)
        self.assertNotIn("leader@example.com", csv_content)
