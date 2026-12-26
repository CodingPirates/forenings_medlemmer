from django.conf import settings
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import Group
from django.db.models.functions import Upper

from members.models import AdminUserInformation, Department, Person, Union


class AdminUserInformationInline(admin.StackedInline):
    model = AdminUserInformation
    filter_horizontal = ("departments", "unions")
    can_delete = False

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name == "departments":
            kwargs["queryset"] = Department.objects.all().order_by(Upper("name").asc())
        if db_field.name == "unions":
            kwargs["queryset"] = Union.objects.all().order_by(Upper("name").asc())
        return super().formfield_for_manytomany(db_field, request, **kwargs)


class PersonInline(admin.StackedInline):
    model = Person
    fields = ("name",)
    readonly_fields = ("name",)
    fk_name = "user"


class AdminUserGroupListFilter(admin.SimpleListFilter):
    title = "Grupper"
    parameter_name = "group"

    def lookups(self, request, model_admin):
        groupList = [("none", "(ingen gruppe)")]
        for aGroup in Group.objects.all().order_by("name"):
            groupList += (
                (
                    str(aGroup.id),
                    str(aGroup.name),
                ),
            )

        if len(groupList) <= 1:
            return ()

        return groupList

    def queryset(self, request, queryset):
        group_id = request.GET.get(self.parameter_name, None)
        if group_id == "none":
            return queryset.filter(groups__isnull=True)
        if group_id:
            return queryset.filter(groups=group_id)
        return queryset


class AdminUserUnionListFilter(admin.SimpleListFilter):
    title = "Forening"
    parameter_name = "union"

    def lookups(self, request, model_admin):
        unionList = [("none", "(ingen forening)"), ("any", "(mindst en forening)")]
        for aUnion in Union.objects.all().order_by("name"):
            unionList += (
                (
                    str(aUnion.id),
                    str(aUnion.name),
                ),
            )

        if len(unionList) <= 1:
            return ()

        return unionList

    def queryset(self, request, queryset):
        union_id = request.GET.get(self.parameter_name, None)
        if union_id == "none":
            return queryset.filter(adminuserinformation__unions__isnull=True)
        elif union_id == "any":
            return queryset.exclude(adminuserinformation__unions__isnull=True)
        elif union_id:
            return queryset.filter(adminuserinformation__unions=union_id)
        return queryset


class AdminUserDepartmentListFilter(admin.SimpleListFilter):
    title = "Afdeling"
    parameter_name = "department"

    def lookups(self, request, model_admin):
        departmentList = [("none", "(ingen afdeling)"), ("any", "(mindst en afdeling)")]
        for aDepartment in Department.objects.all().order_by("name"):
            departmentList += (
                (
                    str(aDepartment.id),
                    str(aDepartment.name),
                ),
            )

        if len(departmentList) <= 1:
            return ()

        return departmentList

    def queryset(self, request, queryset):
        department_id = request.GET.get(self.parameter_name, None)
        if department_id == "none":
            return queryset.filter(adminuserinformation__departments__isnull=True)
        elif department_id == "any":
            return queryset.exclude(adminuserinformation__departments__isnull=True)
        if department_id:
            return queryset.filter(adminuserinformation__departments=department_id)
        return queryset


class UserAdmin(UserAdmin):
    inlines = (AdminUserInformationInline, PersonInline)
    list_per_page = settings.LIST_PER_PAGE

    readonly_fields = ["date_joined", "last_login"]

    def save_formset(self, request, form, formset, change):
        changes = []
        if formset.model is AdminUserInformation:
            for inline_form in formset.forms:
                if not inline_form.has_changed() or not inline_form.cleaned_data:
                    continue
                for field, label in (
                    ("departments", "afdeling"),
                    ("unions", "forening"),
                ):
                    if field not in inline_form.cleaned_data:
                        continue
                    current = (
                        {
                            obj.pk: obj
                            for obj in getattr(inline_form.instance, field).all()
                        }
                        if inline_form.instance.pk
                        else {}
                    )
                    selected = {obj.pk: obj for obj in inline_form.cleaned_data[field]}
                    for pk in current.keys() - selected.keys():
                        changes.append((label, current[pk], "fjernet"))
                    for pk in selected.keys() - current.keys():
                        changes.append((label, selected[pk], "tilføjet"))

        super().save_formset(request, form, formset, change)
        for label, obj, action in changes:
            super().log_change(
                request,
                form.instance,
                f"Administratortilknytning til {label} {obj} "
                f"(id {obj.pk}) er {action}.",
            )
        if changes:
            request._admin_assignment_changes_logged = True

    def construct_change_message(self, request, form, formsets, add=False):
        if getattr(request, "_admin_assignment_changes_logged", False):
            formsets = [
                formset
                for formset in formsets
                if formset.model is not AdminUserInformation
            ]
        return super().construct_change_message(request, form, formsets, add)

    def log_change(self, request, obj, message):
        if message or not getattr(request, "_admin_assignment_changes_logged", False):
            return super().log_change(request, obj, message)

    def get_queryset(self, request):
        qs = super(UserAdmin, self).get_queryset(request)

        # Following will hide superusers for normal admins !
        # if not request.user.is_superuser:
        #    return qs.filter(is_superuser=False)
        return qs

    def get_list_display(self, request):
        list_display = (
            "username",
            "email",
            "first_name",
            "last_name",
            "is_staff",
            "is_active",
            "last_login",
        )
        if request.user.is_superuser or request.user.has_perm(
            "members.view_superuser_status"
        ):
            list_display += ("is_superuser",)
        return list_display

    def get_list_filter(self, request):
        if request.user.is_superuser or request.user.has_perm(
            "members.view_superuser_status"
        ):
            return [
                "is_staff",
                "is_superuser",
                "is_active",
                AdminUserGroupListFilter,
                AdminUserUnionListFilter,
                AdminUserDepartmentListFilter,
            ]
        else:
            return [
                "is_staff",
                "is_active",
                AdminUserGroupListFilter,
                AdminUserUnionListFilter,
                AdminUserDepartmentListFilter,
            ]

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = list(super().get_readonly_fields(request, obj))

        if not request.user.is_superuser:
            readonly_fields.append("is_superuser")
            if obj and obj.is_superuser:
                readonly_fields += ["username", "email"]

        return readonly_fields

    def get_fieldsets(self, request, obj=None):
        if not obj:
            return self.add_fieldsets

        perm_fields = ("is_active", "is_staff", "groups")

        if request.user.has_perm("members.view_superuser_status"):
            perm_fields = (
                "is_active",
                "is_staff",
                "is_superuser",
                "groups",
            )

        if request.user.is_superuser:
            perm_fields = (
                "is_active",
                "is_staff",
                "is_superuser",
                "groups",
                "user_permissions",
            )

        if obj and not request.user.is_superuser and obj.is_superuser:
            first_section_fields = ("username",)
        else:
            first_section_fields = ("username", "password")

        return [
            (None, {"fields": first_section_fields}),
            (("Personal info"), {"fields": ("first_name", "last_name", "email")}),
            (("Permissions"), {"fields": perm_fields}),
            (("Important dates"), {"fields": ("last_login", "date_joined")}),
        ]
