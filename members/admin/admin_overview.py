import codecs
import csv

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, SuspiciousOperation
from django.db import transaction
from django.db.models import Prefetch
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from members.models import AdminUserInformation, Department, Union


class AdminOverviewMixin:
    def has_view_user_permission(self, request):
        return (
            request.user.is_superuser
            or request.user.has_perm("auth.view_user")
            or request.user.has_perm("auth.change_user")
        )

    def _overview_objects(self, request, queryset):
        union_admin = self.admin_site._registry[Union]
        department_admin = self.admin_site._registry[Department]
        visible_unions = union_admin.get_queryset(request)
        visible_departments = department_admin.get_queryset(request)
        if self.model is Union:
            unions = visible_unions.filter(pk__in=queryset.values("pk"))
            departments = visible_departments.filter(union__in=unions)
        else:
            departments = visible_departments.filter(pk__in=queryset.values("pk"))
            unions = visible_unions.filter(pk__in=departments.values("union_id"))

        admins = (
            AdminUserInformation.objects.select_related("user")
            .order_by("user__last_name", "user__first_name", "user__username")
        )
        unions = list(
            unions.prefetch_related(
                Prefetch(
                    "adminuserinformation_set",
                    queryset=admins,
                    to_attr="overview_admins",
                )
            ).order_by("name", "pk")
        )
        departments = list(
            departments.select_related("union")
            .prefetch_related(
                Prefetch(
                    "adminuserinformation_set",
                    queryset=admins,
                    to_attr="overview_admins",
                )
            )
            .order_by("union__name", "name", "pk")
        )
        return unions, departments

    def _can_remove(self, request):
        return request.user.is_superuser or request.user.has_perm("auth.change_user")

    @staticmethod
    def _csv_value(value):
        value = str(value or "")
        if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
            return "'" + value
        return value

    @staticmethod
    def _matches_admin_filter(obj, admin_filter):
        if admin_filter == "without":
            return not obj.overview_admins
        if admin_filter == "with":
            return bool(obj.overview_admins)
        return True

    def _overview_csv(self, unions, departments, admin_filter):
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = (
            'attachment; filename="administratoroversigt.csv"'
        )
        response.write(codecs.BOM_UTF8.decode("utf-8"))
        writer = csv.writer(response, delimiter=";", lineterminator="\n")
        writer.writerow(
            [
                "Forening",
                "Afdeling",
                "Type",
                "Navn",
                "E-mail",
                "Sidste login",
                "Aktiv",
                "Staff",
            ]
        )
        departments_by_union = {}
        for department in departments:
            departments_by_union.setdefault(department.union_id, []).append(department)
        for union in unions:
            objects = [(union, None)] + [
                (union, department)
                for department in departments_by_union.get(union.pk, [])
            ]
            for union, department in objects:
                obj = department or union
                if not self._matches_admin_filter(obj, admin_filter):
                    continue
                for info in obj.overview_admins or [None]:
                    user = info.user if info else None
                    row = [
                        union.name,
                        department.name if department else "",
                        "Afdeling" if department else "Forening",
                        (user.get_full_name() or user.username) if user else "",
                        user.email if user else "",
                        (
                            timezone.localtime(user.last_login).strftime(
                                "%Y-%m-%d %H:%M:%S"
                            )
                            if user and user.last_login
                            else ""
                        ),
                        ("Ja" if user.is_active else "Nej") if user else "",
                        ("Ja" if user.is_staff else "Nej") if user else "",
                    ]
                    writer.writerow([self._csv_value(value) for value in row])
        return response

    @admin.action(
        permissions=["view_user"],
        description="Vis administratoroversigt",
    )
    def admin_overview(self, request, queryset):
        if not self.has_view_user_permission(request):
            raise PermissionDenied

        admin_filter = request.POST.get("admin_filter", "all")
        if admin_filter not in ("all", "without", "with"):
            raise SuspiciousOperation("Ugyldigt administratorfilter.")

        unions, departments = self._overview_objects(request, queryset)
        objects = {
            **{("union", obj.pk): obj for obj in unions},
            **{("department", obj.pk): obj for obj in departments},
        }
        confirmation = None
        if "remove" in request.POST or "confirm_remove" in request.POST:
            raw = request.POST.get("remove") or request.POST.get("confirm_remove")
            parts = (raw or "").split(":")
            if len(parts) != 3 or not all(part.isdecimal() for part in parts[1:]):
                raise PermissionDenied
            kind, object_id, user_id = parts[0], int(parts[1]), int(parts[2])
            obj = objects.get((kind, object_id))
            if obj is None:
                raise PermissionDenied
            with transaction.atomic():
                obj = type(obj).objects.select_for_update().get(pk=obj.pk)
                info = (
                    obj.adminuserinformation_set.select_related("user")
                    .filter(user_id=user_id)
                    .first()
                )
                if not info or not self._can_remove(request):
                    raise PermissionDenied
                if "confirm_remove" in request.POST:
                    getattr(
                        info, "unions" if kind == "union" else "departments"
                    ).remove(obj)
                    self.admin_site._registry[type(obj)].log_change(
                        request,
                        obj,
                        f"Administratortilknytning fjernet for {info.user} (bruger-id {info.user_id}).",
                    )
                    self.admin_site._registry[type(info.user)].log_change(
                        request,
                        info.user,
                        f"Administratortilknytning til {obj._meta.verbose_name} "
                        f"{obj} (id {obj.pk}) er fjernet.",
                    )
                    self.message_user(
                        request,
                        "Administratortilknytningen er fjernet.",
                        messages.SUCCESS,
                    )
                else:
                    confirmation = {"value": raw, "object": obj, "user": info.user}
            if confirmation is None:
                unions, departments = self._overview_objects(request, queryset)

        if "export" in request.POST:
            return self._overview_csv(unions, departments, admin_filter)

        departments_by_union = {}
        for department in departments:
            departments_by_union.setdefault(department.union_id, []).append(department)
        groups = []
        for union in unions:
            entries = []
            for obj in [union] + departments_by_union.get(union.pk, []):
                if not self._matches_admin_filter(obj, admin_filter):
                    continue
                kind = "union" if isinstance(obj, Union) else "department"
                entries.append(
                    {
                        "object": obj,
                        "kind": kind,
                        "admins": [
                            {
                                "user": info.user,
                                "can_remove": self._can_remove(request),
                                "value": f"{kind}:{obj.pk}:{info.user_id}",
                            }
                            for info in obj.overview_admins
                        ],
                    }
                )
            if entries:
                groups.append({"union": union, "entries": entries})
        context = {
            **self.admin_site.each_context(request),
            "title": "Administratoroversigt",
            "opts": self.model._meta,
            "queryset": queryset,
            "groups": groups,
            "confirmation": confirmation,
            "admin_filter": admin_filter,
        }
        return render(request, "admin/admin_overview.html", context)
