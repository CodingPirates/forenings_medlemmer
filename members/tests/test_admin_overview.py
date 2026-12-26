import csv
from datetime import timedelta
from io import StringIO

from django.contrib import admin
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth.models import Group, Permission, User
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from members.models import Address, AdminUserInformation, AuthLog, Department, Union

from .factories import PersonFactory


class AdminOverviewTest(TestCase):
    def setUp(self):
        self.address = Address.objects.create(
            streetname="Testvej",
            city="København",
            zipcode="2400",
            region="Region Hovedstaden",
        )
        self.union = Union.objects.create(name="Forening A", address=self.address)
        self.other_union = Union.objects.create(name="Forening B", address=self.address)
        self.department = Department.objects.create(
            name="Afdeling A", union=self.union, address=self.address
        )
        self.other_department = Department.objects.create(
            name="Afdeling B", union=self.other_union, address=self.address
        )
        self.actor = User.objects.create_user(username="actor", is_staff=True)
        PersonFactory(user=self.actor)
        self.actor_info = AdminUserInformation.objects.create(user=self.actor)
        self.actor_info.unions.add(self.union)
        self.actor_info.departments.add(self.department)
        self.give_permissions(
            self.actor,
            "view_union",
            "change_union",
            "view_department",
            "change_department",
        )
        self.actor.user_permissions.add(
            *Permission.objects.filter(
                content_type__app_label="auth",
                content_type__model="user",
                codename__in=("view_user", "change_user"),
            )
        )
        self.client.force_login(self.actor)

    def give_permissions(self, user, *codenames):
        user.user_permissions.add(
            *Permission.objects.filter(
                content_type__app_label="members", codename__in=codenames
            )
        )

    def add_admin(self, username, obj, **kwargs):
        user = User.objects.create_user(username=username, **kwargs)
        info = AdminUserInformation.objects.create(user=user)
        getattr(info, "unions" if isinstance(obj, Union) else "departments").add(obj)
        return user

    def post_action(self, model="union", selected=None, **data):
        return self.client.post(
            reverse(f"admin:members_{model}_changelist"),
            {
                "action": "admin_overview",
                "_selected_action": selected
                or [self.union.pk if model == "union" else self.department.pk],
                **data,
            },
        )

    def test_selected_union_shows_only_accessible_departments_and_all_direct_users(
        self,
    ):
        inactive = self.add_admin("inactive", self.department, is_active=False)
        self.add_admin("secret-user-xyz", self.other_department, is_staff=True)
        response = self.post_action()
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.union.name)
        self.assertContains(response, self.department.name)
        self.assertContains(response, inactive.username)
        self.assertNotContains(response, self.other_department.name)
        self.assertNotContains(response, "secret-user-xyz")

    def test_department_selection_includes_union_but_not_sibling(self):
        sibling = Department.objects.create(
            name="Søsterafdeling", union=self.union, address=self.address
        )
        self.actor_info.departments.add(sibling)
        response = self.post_action(model="department")
        self.assertContains(response, self.union.name)
        self.assertContains(response, self.department.name)
        self.assertNotContains(response, sibling.name)

    def test_overview_links_to_objects_in_new_tabs(self):
        target = self.add_admin("uden-person", self.department)
        empty = Department.objects.create(
            name="Tom", union=self.union, address=self.address
        )
        self.give_permissions(self.actor, "view_all_departments")
        response = self.post_action()
        for url, label in (
            (
                reverse("admin:members_union_change", args=[self.union.pk]),
                self.union.name,
            ),
            (
                reverse("admin:members_department_change", args=[self.department.pk]),
                self.department.name,
            ),
            (reverse("admin:members_department_change", args=[empty.pk]), empty.name),
            (
                reverse("admin:auth_user_change", args=[self.actor.pk]),
                self.actor.username,
            ),
            (reverse("admin:auth_user_change", args=[target.pk]), target.username),
        ):
            self.assertContains(
                response,
                f'<a href="{url}" target="_blank" rel="noopener noreferrer">{label}</a>',
                html=True,
            )

    def test_closing_dates_are_not_shown_or_exported(self):
        Union.objects.filter(pk=self.union.pk).update(closed_at="1998-02-13")
        Department.objects.filter(pk=self.department.pk).update(closed_at="1997-04-03")
        response = self.post_action()
        for value in (
            "Forening lukkedato",
            "Afdeling lukkedato",
            "1998-02-13",
            "1997-04-03",
        ):
            self.assertNotContains(response, value)

        response = self.post_action(export="1")
        content = response.content.decode("utf-8-sig")
        reader = csv.DictReader(StringIO(content), delimiter=";")
        self.assertEqual(
            reader.fieldnames,
            [
                "Forening",
                "Afdeling",
                "Type",
                "Navn",
                "E-mail",
                "Sidste login",
                "Aktiv",
                "Staff",
            ],
        )
        rows = list(reader)
        row = next(row for row in rows if row["Afdeling"] == self.department.name)
        self.assertEqual(row["Forening"], self.union.name)
        self.assertEqual(row["Navn"], self.actor.username)
        self.assertNotIn("1998-02-13", content)
        self.assertNotIn("1997-04-03", content)

    def test_empty_department_has_separate_empty_admin_cells(self):
        empty = Department.objects.create(
            name="Tom", union=self.union, address=self.address
        )
        self.give_permissions(self.actor, "view_all_departments")
        response = self.post_action()
        union_url = reverse("admin:members_union_change", args=[self.union.pk])
        department_url = reverse("admin:members_department_change", args=[empty.pk])
        self.assertContains(
            response,
            f'<tr><td><a href="{union_url}" target="_blank" rel="noopener noreferrer">'
            f'{self.union.name}</a></td><td><a href="{department_url}" '
            'target="_blank" rel="noopener noreferrer">Tom</a></td>'
            "<td>Afdeling</td><td></td><td></td><td></td><td></td><td></td><td></td></tr>",
            html=True,
        )

    def test_admin_filter_applies_to_each_unit_and_csv(self):
        self.actor_info.departments.add(self.other_department)
        self.give_permissions(self.actor, "view_all_departments")
        empty = Department.objects.create(
            name="Tom", union=self.union, address=self.address
        )
        inactive_only = Department.objects.create(
            name="Inaktiv", union=self.union, address=self.address
        )
        self.add_admin("inactive-only", inactive_only, is_active=False, is_staff=False)
        expected_without = {
            (self.other_union.name, "", "Forening"),
            (self.union.name, empty.name, "Afdeling"),
        }
        expected_with = {
            (self.union.name, "", "Forening"),
            (self.union.name, self.department.name, "Afdeling"),
            (self.union.name, inactive_only.name, "Afdeling"),
            (self.other_union.name, self.other_department.name, "Afdeling"),
        }
        for admin_filter, expected in (
            ("all", expected_without | expected_with),
            ("without", expected_without),
            ("with", expected_with),
        ):
            with self.subTest(admin_filter=admin_filter):
                selected = [self.union.pk, self.other_union.pk]
                response = self.post_action(
                    selected=selected, admin_filter=admin_filter
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context["admin_filter"], admin_filter)
                displayed = {
                    (
                        group["union"].name,
                        entry["object"].name if entry["kind"] == "department" else "",
                        "Afdeling" if entry["kind"] == "department" else "Forening",
                    )
                    for group in response.context["groups"]
                    for entry in group["entries"]
                }
                self.assertEqual(displayed, expected)
                response = self.post_action(
                    selected=selected, admin_filter=admin_filter, export="1"
                )
                rows = csv.DictReader(
                    StringIO(response.content.decode("utf-8-sig")), delimiter=";"
                )
                exported = {
                    (row["Forening"], row["Afdeling"], row["Type"]) for row in rows
                }
                self.assertEqual(exported, expected)

    def test_filter_is_preserved_when_removing_admin(self):
        target = self.add_admin("target", self.department, is_staff=True)
        value = f"department:{self.department.pk}:{target.pk}"
        response = self.post_action(remove=value, admin_filter="with")
        self.assertContains(
            response,
            '<input type="hidden" name="admin_filter" value="with">',
            html=True,
        )
        response = self.post_action(confirm_remove=value, admin_filter="with")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["admin_filter"], "with")
        self.assertFalse(
            self.department.adminuserinformation_set.filter(user=target).exists()
        )

    def test_filter_with_no_matches_and_invalid_filter(self):
        response = self.post_action(admin_filter="without")
        self.assertContains(
            response, "Ingen foreninger eller afdelinger matcher filteret."
        )
        response = self.post_action(admin_filter="without", export="1")
        rows = csv.DictReader(
            StringIO(response.content.decode("utf-8-sig")), delimiter=";"
        )
        self.assertEqual(list(rows), [])
        response = self.post_action(admin_filter="invalid")
        self.assertEqual(response.status_code, 400)

    def test_csv_includes_empty_units_and_status(self):
        self.add_admin("inactive", self.department, is_active=False, is_staff=False)
        Department.objects.create(name="Tom", union=self.union, address=self.address)
        self.give_permissions(self.actor, "view_all_departments")
        response = self.post_action(export="1")
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        rows = list(
            csv.DictReader(
                StringIO(response.content.decode("utf-8-sig")), delimiter=";"
            )
        )
        row = next(row for row in rows if row["Navn"] == "inactive")
        self.assertEqual((row["Aktiv"], row["Staff"]), ("Nej", "Nej"))
        self.assertTrue(
            any(row["Afdeling"] == "Tom" and not row["Navn"] for row in rows)
        )

    def test_remove_requires_confirmation_and_logs_change(self):
        target = self.add_admin("target", self.department, is_staff=True)
        value = f"department:{self.department.pk}:{target.pk}"
        response = self.post_action(remove=value)
        self.assertContains(response, "Vil du fjerne")
        self.assertTrue(
            self.department.adminuserinformation_set.filter(user=target).exists()
        )
        self.assertFalse(LogEntry.objects.filter(user=self.actor).exists())
        response = self.post_action(confirm_remove=value)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            self.department.adminuserinformation_set.filter(user=target).exists()
        )
        department_log = LogEntry.objects.get(
            user=self.actor,
            content_type=ContentType.objects.get_for_model(self.department),
            object_id=str(self.department.pk),
            action_flag=CHANGE,
        )
        self.assertIn("target", department_log.change_message)
        user_log = LogEntry.objects.get(
            user=self.actor,
            content_type=ContentType.objects.get_for_model(target),
            object_id=str(target.pk),
            action_flag=CHANGE,
        )
        self.assertIn(self.department.name, user_log.change_message)
        self.assertIn(str(self.department.pk), user_log.change_message)
        history = self.client.get(reverse("admin:auth_user_history", args=[target.pk]))
        self.assertContains(history, self.department.name)
        self.assertContains(history, self.actor.username)

    def test_removing_union_admin_keeps_department_assignment(self):
        target = self.add_admin("target", self.union, is_staff=True)
        info = AdminUserInformation.objects.get(user=target)
        info.departments.add(self.department)
        response = self.post_action(confirm_remove=f"union:{self.union.pk}:{target.pk}")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(info.unions.filter(pk=self.union.pk).exists())
        self.assertTrue(info.departments.filter(pk=self.department.pk).exists())
        user_log = LogEntry.objects.get(
            user=self.actor,
            content_type=ContentType.objects.get_for_model(target),
            object_id=str(target.pk),
            action_flag=CHANGE,
        )
        self.assertIn(self.union.name, user_log.change_message)
        self.assertIn(str(self.union.pk), user_log.change_message)

    def test_csv_escapes_spreadsheet_formulas(self):
        self.add_admin("target", self.department, first_name="=1+1")
        response = self.post_action(export="1")
        rows = list(
            csv.DictReader(
                StringIO(response.content.decode("utf-8-sig")), delimiter=";"
            )
        )
        self.assertTrue(any(row["Navn"] == "'=1+1" for row in rows))

    def test_last_login_uses_user_field_in_overview_and_csv(self):
        target = self.add_admin("target", self.department, is_staff=True)
        without_login = self.add_admin("without-login", self.department)
        login = AuthLog.objects.create(
            user=target, event=AuthLog.Event.LOGIN_OK, success=True
        )
        AuthLog.objects.filter(pk=login.pk).update(
            created_at=timezone.now() - timedelta(days=2)
        )
        AuthLog.objects.create(
            user=without_login, event=AuthLog.Event.LOGIN_OK, success=True
        )
        target.last_login = timezone.now() - timedelta(days=1)
        target.save(update_fields=["last_login"])
        expected = timezone.localtime(target.last_login).strftime("%Y-%m-%d %H:%M:%S")
        response = self.post_action()
        self.assertContains(response, expected)
        self.assertContains(response, "Ikke registreret")
        response = self.post_action(export="1")
        rows = list(
            csv.DictReader(
                StringIO(response.content.decode("utf-8-sig")), delimiter=";"
            )
        )
        self.assertEqual(
            next(row for row in rows if row["Navn"] == "target")["Sidste login"],
            expected,
        )
        self.assertEqual(
            next(row for row in rows if row["Navn"] == "without-login")["Sidste login"],
            "",
        )

    def test_removes_last_active_admin_from_open_union_and_department(self):
        self.give_permissions(self.actor, "view_all_departments", "view_all_unions")
        self.actor_info.unions.remove(self.union)
        self.actor_info.departments.remove(self.department)
        for kind, obj in (("union", self.union), ("department", self.department)):
            with self.subTest(kind=kind):
                target = self.add_admin(f"last-{kind}", obj, is_staff=True)
                value = f"{kind}:{obj.pk}:{target.pk}"
                response = self.post_action()
                self.assertContains(response, f'name="remove" value="{value}"')
                response = self.post_action(remove=value)
                self.assertContains(response, "Vil du fjerne")
                self.assertTrue(
                    obj.adminuserinformation_set.filter(user=target).exists()
                )
                response = self.post_action(confirm_remove=value)
                self.assertEqual(response.status_code, 200)
                self.assertFalse(
                    obj.adminuserinformation_set.filter(user=target).exists()
                )
                self.assertTrue(
                    LogEntry.objects.filter(
                        user=self.actor,
                        content_type=ContentType.objects.get_for_model(obj),
                        object_id=str(obj.pk),
                        change_message__contains=target.username,
                    ).exists()
                )

    def test_self_removal_revokes_access_and_is_logged(self):
        value = f"department:{self.department.pk}:{self.actor.pk}"
        response = self.post_action(model="department")
        self.assertContains(response, f'name="remove" value="{value}"')
        response = self.post_action(model="department", remove=value)
        self.assertContains(response, "Vil du fjerne")
        response = self.post_action(model="department", confirm_remove=value)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            self.actor_info.departments.filter(pk=self.department.pk).exists()
        )
        self.assertFalse(response.context["groups"])
        self.assertTrue(
            LogEntry.objects.filter(
                user=self.actor,
                content_type=ContentType.objects.get_for_model(self.department),
                object_id=str(self.department.pk),
                change_message__contains=self.actor.username,
            ).exists()
        )

    def test_staff_with_change_user_can_remove_superuser_assignment(self):
        target = self.add_admin(
            "super", self.department, is_staff=True, is_superuser=True
        )
        info = AdminUserInformation.objects.get(user=target)
        info.unions.add(self.union)
        response = self.post_action(
            confirm_remove=f"department:{self.department.pk}:{target.pk}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(info.departments.filter(pk=self.department.pk).exists())
        self.assertTrue(info.unions.filter(pk=self.union.pk).exists())
        target.refresh_from_db()
        self.assertTrue(target.is_superuser)

    def test_view_user_allows_overview_but_not_removal(self):
        target = self.add_admin("target", self.department, is_staff=True)
        permission = Permission.objects.get(
            content_type__app_label="auth",
            content_type__model="user",
            codename="change_user",
        )
        self.actor.user_permissions.remove(permission)
        for model in ("union", "department"):
            response = self.client.get(reverse(f"admin:members_{model}_changelist"))
            self.assertContains(response, "Vis administratoroversigt")
        response = self.post_action()
        self.assertContains(response, target.username)
        self.assertNotContains(response, 'name="remove"')
        response = self.post_action(export="1")
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        response = self.post_action(
            confirm_remove=f"department:{self.department.pk}:{target.pk}"
        )
        self.assertEqual(response.status_code, 403)
        self.assertTrue(
            self.department.adminuserinformation_set.filter(user=target).exists()
        )

    def test_cannot_remove_from_unselected_or_inaccessible_unit(self):
        target = self.add_admin("target", self.other_department, is_staff=True)
        response = self.post_action(
            confirm_remove=f"department:{self.other_department.pk}:{target.pk}"
        )
        self.assertEqual(response.status_code, 403)
        self.assertTrue(
            self.other_department.adminuserinformation_set.filter(user=target).exists()
        )

    def test_removal_does_not_require_change_permission_for_department(self):
        target = self.add_admin("target", self.department, is_staff=True)
        permission = Permission.objects.get(
            content_type__app_label="members", codename="change_department"
        )
        self.actor.user_permissions.remove(permission)
        response = self.post_action(
            confirm_remove=f"department:{self.department.pk}:{target.pk}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            self.department.adminuserinformation_set.filter(user=target).exists()
        )

    def test_removal_from_union_visible_through_department(self):
        self.actor_info.unions.remove(self.union)
        self.actor.user_permissions.remove(
            Permission.objects.get(
                content_type__app_label="members", codename="change_union"
            )
        )
        target = self.add_admin("target", self.union, is_staff=True)
        self.add_admin("other", self.union, is_staff=True)
        response = self.post_action(
            model="department",
            confirm_remove=f"union:{self.union.pk}:{target.pk}",
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            self.union.adminuserinformation_set.filter(user=target).exists()
        )

    def test_overview_requires_user_view_or_change_permission(self):
        permissions = Permission.objects.filter(
            content_type__app_label="auth",
            content_type__model="user",
            codename__in=("view_user", "change_user"),
        )
        self.actor.user_permissions.remove(*permissions)
        for model in ("union", "department"):
            response = self.client.get(reverse(f"admin:members_{model}_changelist"))
            self.assertNotContains(response, "Vis administratoroversigt")
            response = self.post_action(model=model, export="1")
            self.assertNotEqual(response.get("Content-Type"), "text/csv; charset=utf-8")

        request = RequestFactory().post("/")
        request.user = User.objects.get(pk=self.actor.pk)
        with self.assertRaises(PermissionDenied):
            admin.site._registry[Union].admin_overview(request, Union.objects.all())

    def test_change_user_permission_also_allows_overview_and_removal(self):
        view_permission = Permission.objects.get(
            content_type__app_label="auth",
            content_type__model="user",
            codename="view_user",
        )
        self.actor.user_permissions.remove(view_permission)
        target = self.add_admin("target", self.department, is_staff=True)
        response = self.post_action()
        self.assertContains(response, target.username)
        response = self.post_action(
            confirm_remove=f"department:{self.department.pk}:{target.pk}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            self.department.adminuserinformation_set.filter(user=target).exists()
        )

    def test_user_permissions_in_group_allow_overview_and_removal(self):
        permissions = Permission.objects.filter(
            content_type__app_label="auth",
            content_type__model="user",
            codename__in=("view_user", "change_user"),
        )
        self.actor.user_permissions.remove(*permissions)
        group = Group.objects.create(name="Brugeradministratorer")
        group.permissions.add(*permissions)
        self.actor.groups.add(group)
        target = self.add_admin("target", self.department, is_staff=True)
        response = self.post_action()
        self.assertContains(response, target.username)
        response = self.post_action(
            confirm_remove=f"department:{self.department.pk}:{target.pk}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            self.department.adminuserinformation_set.filter(user=target).exists()
        )

    def test_superuser_can_view_and_remove_without_assigned_permissions(self):
        self.actor.is_superuser = True
        self.actor.save(update_fields=["is_superuser"])
        self.actor.user_permissions.clear()
        target = self.add_admin("target", self.department, is_staff=True)
        response = self.post_action()
        self.assertContains(response, target.username)
        response = self.post_action(
            confirm_remove=f"department:{self.department.pk}:{target.pk}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            self.department.adminuserinformation_set.filter(user=target).exists()
        )
