from django.contrib.admin import AdminSite
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth.models import Group, Permission, User
from django.test import RequestFactory, TestCase
from django.urls import reverse

from members.admin.user_admin import UserAdmin
from members.models import AdminUserInformation

from .factories import DepartmentFactory, PersonFactory, UnionFactory


class UserAdminSuperuserStatusPermissionTest(TestCase):
    def setUp(self):
        self.admin = UserAdmin(User, AdminSite())
        self.request = RequestFactory().get("/admin/auth/user/")
        self.user = User.objects.create_user(username="staff", is_staff=True)
        self.request.user = self.user
        self.permission = Permission.objects.get(
            content_type__app_label="members",
            content_type__model="userwithsuperuserview",
            codename="view_superuser_status",
        )

    def assert_superuser_status_visible(self, visible):
        self.assertEqual(
            "is_superuser" in self.admin.get_list_display(self.request), visible
        )
        self.assertEqual(
            "is_superuser" in self.admin.get_list_filter(self.request), visible
        )

    def test_staff_without_permission_cannot_see_status(self):
        self.assert_superuser_status_visible(False)

    def test_staff_with_direct_permission_can_see_status(self):
        self.user.user_permissions.add(self.permission)
        self.assert_superuser_status_visible(True)

    def test_staff_with_group_permission_can_see_status(self):
        group = Group.objects.create(name="status viewers")
        group.permissions.add(self.permission)
        self.user.groups.add(group)
        self.assert_superuser_status_visible(True)

    def test_superuser_can_see_status_without_explicit_permission(self):
        self.user.is_superuser = True
        self.assert_superuser_status_visible(True)


class UserAdminAssignmentLogTest(TestCase):
    def setUp(self):
        self.actor = User.objects.create_superuser(username="admin", password="test")
        PersonFactory(user=self.actor)
        self.client.force_login(self.actor)
        self.target = User.objects.create_user(username="target", is_staff=True)
        self.info = AdminUserInformation.objects.create(user=self.target)
        self.url = reverse("admin:auth_user_change", args=[self.target.pk])

    def save_user(self, departments=(), unions=(), **fields):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        data = {
            "username": self.target.username,
            "first_name": self.target.first_name,
            "last_name": self.target.last_name,
            "email": self.target.email,
            "is_active": "on",
            "is_staff": "on",
            "_save": "Gem",
            **fields,
        }
        for inline in response.context["inline_admin_formsets"]:
            formset = inline.formset
            prefix = formset.prefix
            initial = formset.initial_form_count()
            total = (
                max(initial, 1) if formset.model is AdminUserInformation else initial
            )
            data[f"{prefix}-TOTAL_FORMS"] = total
            data[f"{prefix}-INITIAL_FORMS"] = initial
            if formset.model is AdminUserInformation:
                data[f"{prefix}-0-user"] = self.target.pk
                if initial:
                    data[f"{prefix}-0-id"] = formset.initial_forms[0].instance.pk
                data[f"{prefix}-0-departments"] = [obj.pk for obj in departments]
                data[f"{prefix}-0-unions"] = [obj.pk for obj in unions]
        return self.client.post(self.url, data)

    def assignment_logs(self):
        return LogEntry.objects.filter(
            user=self.actor,
            content_type__app_label="auth",
            content_type__model="user",
            object_id=str(self.target.pk),
            action_flag=CHANGE,
        )

    def test_each_added_assignment_has_a_separate_log_and_other_changes_remain(self):
        unions = [UnionFactory(name="Forening A"), UnionFactory(name="Forening B")]
        departments = [
            DepartmentFactory(name="Afdeling A", union=unions[0]),
            DepartmentFactory(name="Afdeling B", union=unions[1]),
        ]
        response = self.save_user(
            departments=departments, unions=unions, first_name="Nyt navn"
        )
        self.assertEqual(response.status_code, 302)
        logs = list(self.assignment_logs())
        self.assertEqual(len(logs), 5)
        for obj in departments + unions:
            matches = [
                log
                for log in logs
                if obj.name in log.change_message
                and f"id {obj.pk}" in log.change_message
                and "tilføjet" in log.change_message
            ]
            self.assertEqual(len(matches), 1)
        self.assertTrue(any("first name" in log.change_message.lower() for log in logs))
        self.target.refresh_from_db()
        self.assertEqual(self.target.first_name, "Nyt navn")
        self.assertFalse(
            any("admin user information" in log.change_message for log in logs)
        )

    def test_removals_and_unchanged_assignments(self):
        union = UnionFactory(name="Forening")
        removed = DepartmentFactory(name="Fjernet", union=union)
        kept = DepartmentFactory(name="Beholdt", union=union)
        self.info.departments.add(removed, kept)
        self.info.unions.add(union)
        response = self.save_user(departments=[kept])
        self.assertEqual(response.status_code, 302)
        logs = list(self.assignment_logs())
        self.assertEqual(len(logs), 2)
        self.assertTrue(
            any(
                "Fjernet" in log.change_message and "fjernet" in log.change_message
                for log in logs
            )
        )
        self.assertTrue(
            any(
                "Forening" in log.change_message and "fjernet" in log.change_message
                for log in logs
            )
        )
        self.assertFalse(any("Beholdt" in log.change_message for log in logs))
        self.assertQuerySetEqual(self.info.departments.all(), [kept])
        self.assertFalse(self.info.unions.exists())

    def test_new_inline_and_invalid_form(self):
        self.info.delete()
        union = UnionFactory(name="Ny forening")
        response = self.save_user(unions=[union], username="")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.assignment_logs().exists())
        self.assertFalse(AdminUserInformation.objects.filter(user=self.target).exists())
        response = self.save_user(unions=[union])
        self.assertEqual(response.status_code, 302)
        log = self.assignment_logs().get()
        self.assertIn("Ny forening", log.change_message)
        self.assertIn("tilføjet", log.change_message)
        self.assertTrue(
            AdminUserInformation.objects.get(user=self.target)
            .unions.filter(pk=union.pk)
            .exists()
        )
