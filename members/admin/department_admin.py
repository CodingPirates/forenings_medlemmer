import codecs
from datetime import datetime

from django.conf import settings
from django.contrib import admin, messages
from django.db import models
from django.db.models import Count
from django.db.models.functions import Upper
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.html import escape
from django.utils.safestring import mark_safe

from members.models import (
    Activity,
    Address,
    AdminUserInformation,
    Person,
    Union,
    Volunteer,
    VolunteerRequestItem,
)


class AdminUserDepartmentInline(admin.TabularInline):
    model = AdminUserInformation.departments.through

    class Media:
        css = {"all": ("members/css/custom_admin.css",)}  # Include extra css

    classes = ["hideheader"]

    extra = 0
    verbose_name = "Admin Bruger"
    verbose_name_plural = "Admin Brugere"
    list_per_page = settings.LIST_PER_PAGE
    fields = (
        "user_username",
        "user_first_name",
        "user_last_name",
        "user_email",
        "user_last_login",
    )
    readonly_fields = (
        "user_username",
        "user_first_name",
        "user_last_name",
        "user_email",
        "user_last_login",
    )

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        # Filter out inactive users and non-staff users
        return qs.filter(
            adminuserinformation__user__is_active=True,
            adminuserinformation__user__is_staff=True,
        ).select_related("adminuserinformation__user")

    def user_username(self, instance):
        return instance.adminuserinformation.user.username

    user_username.short_description = "Brugernavn"

    def user_first_name(self, instance):
        return instance.adminuserinformation.user.first_name

    user_first_name.short_description = "Fornavn"

    def user_last_name(self, instance):
        return instance.adminuserinformation.user.last_name

    user_last_name.short_description = "Efternavn"

    def user_email(self, instance):
        return instance.adminuserinformation.user.email

    user_email.short_description = "Email"

    def user_last_login(self, instance):
        return instance.adminuserinformation.user.last_login.strftime(
            "%Y-%m-%d %H:%M:%S"
        )

    user_last_login.short_description = "Sidste login"

    def has_add_permission(self, request, obj):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class UnionDepartmentFilter(admin.SimpleListFilter):
    title = "Forening"
    parameter_name = "Union"

    def lookups(self, request, model_admin):
        unions = []

        for union in Union.objects.all():
            unions.append((str(union.pk), str(union.name)))

        if len(unions) <= 1:
            return ()

        return unions

    def queryset(self, request, queryset):
        return queryset if self.value() is None else queryset.filter(union=self.value())


class DepartmentAdmin(admin.ModelAdmin):
    inlines = [AdminUserDepartmentInline]

    autocomplete_fields = ("union", "address")

    def get_fieldsets(self, request, obj=None):
        # Copy the default fieldsets
        fieldsets = (
            list(super().get_fieldsets(request, obj))
            if hasattr(super(), "get_fieldsets")
            else list(self.fieldsets)
        )
        # Find the Afdelingssiden section
        for i, (title, opts) in enumerate(fieldsets):
            if title == "Afdelingssiden":
                fields = list(opts["fields"])
                # Only add if user is superuser or has special permission
                if request.user.is_superuser or request.user.has_perm(
                    "members.change_activity_mode"
                ):
                    if "activity_mode" not in fields:
                        idx = (
                            fields.index("isVisible") + 1
                            if "isVisible" in fields
                            else len(fields)
                        )
                        fields.insert(idx, "activity_mode")
                        opts = dict(opts)
                        opts["fields"] = tuple(fields)
                        fieldsets[i] = (title, opts)
                break
        return fieldsets

    def get_list_display(self, request):
        base = [
            "id",
            "department_link",
            "address",
            "municipality",
            "department_email",
            "isVisible",
            "isOpening",
            "has_waiting_list",
            "created",
            "closed_at",
            "waitinglist_count_link",
        ]
        if request.user.is_superuser:
            base.append("department_activitymode_code")
        base.append("department_union_link")
        return base

    def get_list_filter(self, request):
        base = [
            "address__region",
            UnionDepartmentFilter,
            "isVisible",
            "isOpening",
            "created",
            "closed_at",
            "has_waiting_list",
            "address__municipality",
        ]
        if request.user.is_superuser or request.user.has_perm(
            "members.view_activity_mode"
        ):
            base.append("activity_mode")
        return base

    def get_search_results(self, request, queryset, search_term):
        # Only show open departments in autocomplete (closed_at is None or in the future)
        if request.path.endswith("/autocomplete/"):
            queryset = queryset.filter(
                models.Q(closed_at__isnull=True)
                | models.Q(closed_at__gt=timezone.now().date())
            )
        return super().get_search_results(request, queryset, search_term)

    search_fields = (
        "name",
        "union__name",
        "department_email",
        "address__streetname",
        "address__housenumber",
        "address__placename",
        "address__zipcode",
        "address__city",
    )
    search_help_text = (
        "Du kan søge på afdeling (navn, adresse, email) eller forening (navn)"
    )

    ordering = ["name"]
    filter_horizontal = ["department_leaders"]

    actions = [
        "export_department_info_csv",
        "export_department_list_csv",
        "update_activity_mode_action",
    ]

    @staticmethod
    def _get_posted_closed_at(request):
        raw_closed_at = request.POST.get("closed_at")
        if not raw_closed_at:
            return None

        parsed = parse_date(raw_closed_at)
        if parsed is not None:
            return parsed

        for fmt in ("%d-%m-%Y", "%d/%m-%Y"):
            try:
                return datetime.strptime(raw_closed_at, fmt).date()
            except ValueError:
                continue

        return None

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        if (
            request.method == "POST"
            and object_id
            and "_confirm_close_department" not in request.POST
        ):
            department = self.get_object(request, object_id)
            if department is not None:
                new_closed_at = self._get_posted_closed_at(request)

                is_new_closing_date = (
                    new_closed_at is not None and department.closed_at != new_closed_at
                )
                if is_new_closing_date:
                    has_participant_conflict = Activity.objects.filter(
                        department=department,
                        end_date__gt=new_closed_at,
                        activityparticipant__isnull=False,
                    ).exists()
                    if has_participant_conflict:
                        return super().changeform_view(
                            request,
                            object_id,
                            form_url,
                            extra_context=extra_context,
                        )

                    open_volunteers = Volunteer.objects.filter(
                        department=department,
                        end_date__isnull=True,
                    ).select_related("person", "activity")
                    unfinished_request_items = VolunteerRequestItem.objects.filter(
                        department=department,
                        finished__isnull=True,
                    ).select_related("volunteer_request__person", "activity")

                    if open_volunteers.exists() or unfinished_request_items.exists():
                        hidden_post_items = [
                            (key, value)
                            for key, values in request.POST.lists()
                            for value in values
                            if key
                            not in {
                                "csrfmiddlewaretoken",
                                "_confirm_close_department",
                            }
                        ]
                        context = {
                            **self.admin_site.each_context(request),
                            "opts": self.model._meta,
                            "original": department,
                            "department": department,
                            "new_closed_at": new_closed_at,
                            "open_volunteers": open_volunteers.order_by("person__name"),
                            "unfinished_request_items": unfinished_request_items.order_by(
                                "created"
                            ),
                            "hidden_post_items": hidden_post_items,
                        }
                        return render(
                            request,
                            "admin/confirm_department_close.html",
                            context,
                        )

        return super().changeform_view(
            request, object_id, form_url, extra_context=extra_context
        )

    def save_model(self, request, obj, form, change):
        old_closed_at = None
        if change and obj.pk:
            old_closed_at = (
                self.model.objects.filter(pk=obj.pk)
                .values_list("closed_at", flat=True)
                .first()
            )

        posted_closed_at = self._get_posted_closed_at(request)
        if change and posted_closed_at is not None and obj.closed_at is None:
            obj.closed_at = posted_closed_at

        if change and obj.closed_at is not None:
            has_participant_conflict = Activity.objects.filter(
                department=obj,
                end_date__gt=obj.closed_at,
                activityparticipant__isnull=False,
            ).exists()
            if has_participant_conflict:
                self.message_user(
                    request,
                    "Afdelingen kan ikke lukkes, fordi der er deltagere på en aktivitet med slutdato efter afdelingens lukkedato.",
                    level=messages.ERROR,
                )
                return

        super().save_model(request, obj, form, change)

        is_new_closing_date = (
            change and obj.closed_at is not None and old_closed_at != obj.closed_at
        )
        if is_new_closing_date:
            updated_count = Volunteer.objects.filter(
                department=obj,
                end_date__isnull=True,
            ).update(end_date=obj.closed_at)

            closed_request_count = VolunteerRequestItem.objects.filter(
                department=obj,
                finished__isnull=True,
            ).update(status="CLOSED", finished=timezone.now())

            info_messages = []
            if updated_count:
                info_messages.append(
                    f"Satte slutdato på {updated_count} frivillige til {obj.closed_at:%Y-%m-%d}."
                )
            if closed_request_count:
                info_messages.append(
                    f"Lukkede {closed_request_count} frivillig-anmodning(er) med status 'Afdeling er lukket'."
                )

            if info_messages:
                self.message_user(
                    request,
                    " ".join(info_messages),
                    level=messages.INFO,
                )

    def get_urls(self):
        from django.urls import path

        urls = super().get_urls()
        custom_urls = [
            path(
                "activity_mode_update/",
                self.admin_site.admin_view(self.activity_mode_update_view),
                name="activity_mode_update",
            ),
        ]
        return custom_urls + urls

    def update_activity_mode_action(self, request, queryset):
        if not (
            request.user.is_superuser
            or request.user.has_perm("members.change_activity_mode")
        ):
            self.message_user(
                request,
                "Du har ikke rettigheder til at opdatere aktivitetsform.",
                level=admin.messages.ERROR,
            )
            return
        if not request.POST.get("activity_mode"):
            selected = queryset.values_list("pk", flat=True)
            ids = ",".join(str(pk) for pk in selected)
            return redirect(f"activity_mode_update/?ids={ids}")
        # If value is provided, process as before
        from members.models.activitymode import ActivityMode

        try:
            new_mode = ActivityMode.objects.get(pk=request.POST.get("activity_mode"))
        except ActivityMode.DoesNotExist:
            self.message_user(
                request, "Ugyldig aktivitetsform.", level=admin.messages.ERROR
            )
            return
        reason = request.POST.get("reason", "")
        updated = 0
        for dept in queryset:
            dept.activity_mode = new_mode
            # Optionally, you could add a log or reason field if you want to store the reason
            dept.save(update_fields=["activity_mode"])
            self.log_change(
                request,
                dept,
                f"[Bulk] Aktivitetsform ændret til {new_mode} (Begrundelse: {reason}) via admin handling.",
            )
            updated += 1
        self.message_user(
            request,
            f"Opdaterede aktivitetsform for {updated} afdelinger.",
            level=admin.messages.SUCCESS,
        )

    update_activity_mode_action.short_description = "Opdater aktivitetsform"

    def activity_mode_update_view(self, request):
        from members.forms.activity_mode_update_form import ActivityModeUpdateForm

        ids = request.GET.get("ids", "")
        id_list = [int(pk) for pk in ids.split(",") if pk.isdigit()]
        queryset = self.model.objects.filter(pk__in=id_list)
        if not (
            request.user.is_superuser
            or request.user.has_perm("members.change_activity_mode")
        ):
            self.message_user(
                request,
                "Du har ikke rettigheder til at opdatere aktivitetsform.",
                level=messages.ERROR,
            )
            return redirect("..")
        error_message = None
        if request.method == "POST":
            form = ActivityModeUpdateForm(request.POST)
            if form.is_valid():
                new_mode = form.cleaned_data["activity_mode"]
                updated = 0
                for dept in queryset:
                    dept.activity_mode = new_mode
                    dept.save(update_fields=["activity_mode"])
                    self.log_change(
                        request,
                        dept,
                        f"[Bulk] Aktivitetsform ændret til {new_mode} via admin handling.",
                    )
                    updated += 1
                self.message_user(
                    request,
                    f"Opdaterede aktivitetsform for {updated} afdelinger.",
                    level=messages.SUCCESS,
                )
                return redirect("..")
        else:
            form = ActivityModeUpdateForm()
        return render(
            request,
            "admin/activity_mode_update_form.html",
            {"form": form, "departments": queryset, "error_message": error_message},
        )

    def department_activitymode_code(self, obj):
        return obj.activity_mode.code if obj.activity_mode else ""

    department_activitymode_code.short_description = "Aktivitetsform"

    # Solution found on https://stackoverflow.com/questions/57056994/django-model-form-with-only-view-permission-puts-all-fields-on-exclude
    # formfield_for_foreignkey described in documentation here: https://docs.djangoproject.com/en/4.2/ref/contrib/admin/#django.contrib.admin.ModelAdmin.formfield_for_foreignkey
    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "address":
            kwargs["queryset"] = Address.get_user_addresses(request.user)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name == "department_leaders":
            kwargs["queryset"] = Person.objects.filter(user__is_staff=True).order_by(
                Upper("name")
            )
        return super().formfield_for_manytomany(db_field, request, **kwargs)

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        qs = queryset.annotate(waitinglist_count=Count("waitinglist"))

        if request.user.is_superuser or request.user.has_perm(
            "members.view_all_departments"
        ):
            return qs
        return qs.filter(adminuserinformation__user=request.user)

    fieldsets = [
        (
            "Beskrivelse",
            {
                "fields": ("name", "union", "description", "open_hours"),
                "description": "<p>Lav en beskrivelse af jeres aktiviteter, teknologier og tekniske niveau.</p><p>Åbningstid er ugedag samt tidspunkt<p>",
            },
        ),
        (
            "Ansvarlig",
            {"fields": ("responsible_name", "department_email", "department_leaders")},
        ),
        (
            "Adresse",
            {"fields": ("address",)},
        ),
        (
            "Afdelingssiden",
            {
                "fields": ("website", "isOpening", "isVisible"),
                "description": "<p>Har kan du vælge om afdeling skal vises på codingpirates.dk/afdelinger og om der skal være et link til en underside</p>",
            },
        ),
        (
            "Yderlige data",
            {
                "fields": ("has_waiting_list", "created", "closed_at"),
                "description": "<p>Venteliste betyder at børn har mulighed for at skrive sig på ventelisten (tilkendegive interesse for denne afdeling). Den skal typisk altid være krydset af.</p>",
                "classes": ("collapse",),
            },
        ),
    ]

    def department_union_link(self, item):
        url = reverse("admin:members_union_change", args=[item.union_id])
        link = '<a href="%s">%s</a>' % (url, escape(item.union.name))
        return mark_safe(link)

    department_union_link.short_description = "Forening"
    department_union_link.admin_order_field = "union__name"

    def department_link(self, item):
        url = reverse("admin:members_department_change", args=[item.id])
        link = '<a href="%s">%s</a>' % (url, escape(item.name))
        return mark_safe(link)

    department_link.short_description = "Afdeling"
    department_link.admin_order_field = "name"

    def municipality(self, obj):
        return (
            obj.address.municipality if obj.address and obj.address.municipality else ""
        )

    municipality.short_description = "Kommune"
    municipality.admin_order_field = "address__municipality"

    def waitinglist_count_link(self, item):
        admin_url = reverse("admin:members_waitinglist_changelist")
        link = f"""<a
            href="{admin_url}?waiting_list={item.id}"
            title="Vis venteliste for afdelingen Coding Pirates {item.name}">
            {item.waitinglist_count}
            </a>"""
        return mark_safe(link)

    waitinglist_count_link.short_description = "Venteliste"
    waitinglist_count_link.admin_order_field = "waitinglist_count"

    def export_department_info_csv(self, request, queryset):
        return self._export_department_csv(request, queryset, include_leaders=True)

    export_department_info_csv.short_description = (
        "Eksporter liste af afdelinger med afdelingsledere (CSV)"
    )

    def export_department_list_csv(self, request, queryset):
        return self._export_department_csv(request, queryset, include_leaders=False)

    export_department_list_csv.short_description = "Eksporter liste af afdelinger (CSV)"

    def _export_department_csv(self, request, queryset, include_leaders):
        result_string = '"Forening"; "Afdeling"; "Email"; '
        result_string += '"Afdeling-Startdato"; "Afdeling-lukkedato"; '
        if include_leaders:
            result_string += '"Kaptajn"; "Kaptajn-email"; "Kaptajn-telefon"; '
        result_string += '"Adresse"; "Post#"; "By"; "Region"; "Kommune"; '
        result_string += '"Dato-sidste-forløb"; "Dato-sidste-arrangement"; '
        result_string += (
            '"Dato-sidste-foreningsmedlemskab"; "Dato-sidste-støttemedlemskab"\n'
        )

        # There can be multiple departmentleaders (or even none)

        for d in queryset.order_by("name"):
            info1 = d.union.name + ";"
            info1 += d.name + ";"
            info1 += d.department_email + ";"
            if d.created is not None:
                info1 += d.created.strftime("%Y-%m-%d")
            info1 += ";"
            if d.closed_at is not None:
                info1 += d.closed_at.strftime("%Y-%m-%d")
            info1 += ";"
            info2 = d.address.streetname
            if d.address.housenumber != "":
                info2 += " " + d.address.housenumber
            if d.address.floor != "" or d.address.door != "":
                info2 += ", "
            if d.address.floor != "":
                info2 += d.address.floor + "."
            if d.address.door != "":
                info2 += d.address.door
            info2 += ";"
            info2 += d.address.zipcode + ";"
            info2 += d.address.city + ";"
            info2 += d.address.region + ";"
            info2 += d.address.municipality + ";"

            info2 += GetLastDate(d, "FORLØB") + ";"
            info2 += GetLastDate(d, "ARRANGEMENT") + ";"
            info2 += GetLastDate(d, "FORENINGSMEDLEMSKAB") + ";"
            info2 += GetLastDate(d, "STØTTEMEDLEMSKAB") + ";"

            leaders = d.department_leaders.all().order_by("name")

            if not include_leaders:
                result_string += info1 + info2 + "\n"
            elif leaders.count() == 0:
                result_string += info1 + ";;;" + info2 + "\n"
            else:
                for leader in leaders:
                    result_string += info1
                    result_string += leader.name + ";"
                    result_string += leader.email + ";"
                    result_string += leader.phone + ";"
                    result_string += info2 + "\n"

        response = HttpResponse(
            f"{codecs.BOM_UTF8.decode('utf-8')}{result_string}",
            content_type="text/csv; charset=utf-8",
        )
        filename = "afdelingsinfo.csv" if include_leaders else "afdelinger.csv"
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response


def GetLastDate(department_id, activity_type):
    last_activity = (
        Activity.objects.all()
        .filter(department=department_id, activitytype=activity_type)
        .order_by("-start_date")
        .first()
    )
    return (
        "" if last_activity is None else last_activity.start_date.strftime("%Y-%m-%d")
    )
