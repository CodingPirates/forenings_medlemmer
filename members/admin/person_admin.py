import codecs

from django import forms
from django.conf import settings
from django.contrib import admin
from django.db.models import Q
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils.html import escape, format_html
from django.utils.safestring import mark_safe

from members.admin.admin_actions import AdminActions
from members.models import (
    Department,
    Person,
)

from .filters.common_filters import AnonymizedFilter
from .filters.person_admin_filters import (
    MunicipalityFilter,
    PersonInvitedListFilter,
    PersonParticipantActiveListFilter,
    PersonParticipantCurrentYearListFilter,
    PersonParticipantLastYearListFilter,
    PersonParticipantListFilter,
    PersonWaitinglistListFilter,
    RegionFilter,
    VolunteerListFilter,
)
from .inlines import (
    ActivityInviteInline,
    EmailItemInline,
    PaymentInline,
    VolunteerInline,
    WaitingListInline,
)


class PersonAdmin(admin.ModelAdmin):
    list_per_page = settings.LIST_PER_PAGE

    list_display = (
        "id",
        "person_link",
        "membertype",
        "gender_text",
        "family_link",
        "age_years",
        "zipcode",
        "added_at",
        "family_referer",
        "notes",
    )
    list_filter = (
        "membertype",
        "gender",
        VolunteerListFilter,
        MunicipalityFilter,
        RegionFilter,
        PersonWaitinglistListFilter,
        PersonInvitedListFilter,
        PersonParticipantListFilter,
        PersonParticipantActiveListFilter,
        PersonParticipantCurrentYearListFilter,
        PersonParticipantLastYearListFilter,
        AnonymizedFilter,
    )
    search_fields = ("name", "family__email", "notes")

    autocomplete_fields = ["municipality", "user", "family"]
    actions = [
        AdminActions.invite_many_to_activity_action,
        AdminActions.create_volunteer_action,
        "export_emaillist",
        "export_csv",
    ]

    inlines = [
        PaymentInline,
        VolunteerInline,
        ActivityInviteInline,
        WaitingListInline,
        EmailItemInline,
    ]

    def get_actions(self, request):
        actions = super().get_actions(request)

        if request.user.has_perm("members.anonymize_persons"):
            actions["anonymize_persons"] = (
                lambda modeladmin, request, queryset: self.anonymize_persons(
                    request, queryset
                ),
                "anonymize_persons",
                self.anonymize_persons.short_description,
            )

        return actions

    def person_link(self, item):
        url = reverse("admin:members_person_change", args=[item.id])
        link = '<a href="%s">%s</a>' % (url, escape(item.name))
        return mark_safe(link)

    person_link.short_description = "Person"
    person_link.admin_order_field = "name"

    def family_link(self, item):
        return format_html(
            '<a href="../family/%d">%s</a>' % (item.family.id, item.family.email)
        )

    family_link.allow_tags = True
    family_link.short_description = "Familie"

    def family_referer(self, item):
        return item.family.referer

    family_referer.allow_tags = True
    family_referer.short_description = "Hvor hørte de om os?"

    def gender_text(self, item):
        return item.gender_text()

    gender_text.short_description = "Køn"

    # needs 'view_full_address' to set personal details.
    # email and phonenumber only shown on adults.
    def get_fieldsets(self, request, person=None):
        if request.user.has_perm("members.view_full_address"):
            contact_fields = (
                "anonymization_status",
                "name",
                "streetname",
                "housenumber",
                "floor",
                "door",
                "city",
                "zipcode",
                "placename",
                "municipality",
                "email",
                "phone",
                "family",
            )
        else:
            if person.membertype == Person.CHILD:
                contact_fields = (
                    "anonymization_status",
                    "name",
                    "city",
                    "zipcode",
                    "family",
                )
            else:
                contact_fields = (
                    "anonymization_status",
                    "name",
                    "city",
                    "zipcode",
                    "email",
                    "phone",
                    "family",
                )
        if request.user.has_perm("members.view_consent_information") or request:
            consent_fields = (
                "Samtykke",
                {
                    "classes": ("collapse",),
                    "fields": (
                        "allow_contact_from_cpdk_at",
                        "allow_contact_from_other_at",
                        "consent_preview_link",
                        "consent_by",
                        "consent_at",
                    ),
                },
            )
        else:
            consent_fields = ()

        fieldsets = (
            ("Kontakt Oplysninger", {"fields": contact_fields}),
            ("Noter", {"fields": ("notes",)}),
            (
                "Yderlige informationer",
                {
                    "classes": ("collapse",),
                    "fields": (
                        "membertype",
                        "birthday",
                        "has_certificate",
                        "added_at",
                        "consent_reminder_sent_at",
                        "user",
                        "gender",
                    ),
                },
            ),
        )

        if consent_fields:
            fieldsets += (consent_fields,)

        return fieldsets

    def consent_preview_link(self, obj):
        if obj.consent:
            full_url = reverse("consent_preview", args=[obj.consent.id])
            return format_html(
                f'<a href="{full_url}" target="_blank">Privatlivspolitik, ID: {obj.consent.id}</a>',
            )
        return "No consent available"

    consent_preview_link.short_description = "Privatlivspolitik"

    @admin.display(description="Anonymisering")
    def anonymization_status(self, obj):
        if not obj or not obj.pk:
            return ""
        if obj.anonymized:
            return format_html(
                "<p><strong>Denne person er anonymiseret.</strong> "
                "Navn, kontaktoplysninger og noter er erstattet eller fjernet.</p>"
            )
        return "Denne person er ikke anonymiseret."

    def get_readonly_fields(self, request, obj=None):
        if type(obj) is Person and not request.user.is_superuser:
            readonly_fields = [
                "name",
                "streetname",
                "housenumber",
                "floor",
                "door",
                "city",
                "zipcode",
                "placename",
                "municipality",
                "email",
                "phone",
                "family",
                "membertype",
                "birthday",
                "has_certificate",
                "added_at",
            ]
        else:
            readonly_fields = []
        # Add consent fields to readonly
        readonly_fields += [
            "allow_contact_from_cpdk_at",
            "allow_contact_from_other_at",
            "anonymization_status",
            "consent_reminder_sent_at",
            "consent",
            "consent_by",
            "consent_at",
            "consent_preview_link",
        ]
        return readonly_fields

    def export_emaillist(self, request, queryset):
        result_string = "kopier denne liste direkte ind i dit email program (Husk at bruge Bcc!)\n\n"
        family_email = []
        for person in queryset:
            if not person.family.dont_send_mails:
                family_email.append(person.family.email)
        result_string = result_string + ";\n".join(list(set(family_email)))
        result_string = (
            result_string
            + "\n\n\nHusk nu at bruge Bcc! ... IKKE TO: og heller IKKE CC: felterne\n\n"
        )

        return HttpResponse(result_string, content_type="text/plain")

    export_emaillist.short_description = "Eksporter familie e-mail liste"

    def export_csv(self, request, queryset):
        result_string = "Navn;Alder;Køn;Opskrevet;Tlf (barn);Email (barn);"
        result_string += "Tlf (forælder);Email (familie);Postnummer;Noter\n"
        for person in queryset:
            parent = person.family.get_first_parent()
            if parent:
                parent_phone = parent.phone
            else:
                parent_phone = ""

            if not person.family.dont_send_mails:
                person_email = person.email
                family_email = person.family.email
            else:
                person_email = ""
                family_email = ""

            result_string = (
                result_string
                + person.name
                + ";"
                + str(person.age_years())
                + ";"
                + str(person.gender_text())
                + ";"
                + str(person.added_at.strftime("%Y-%m-%d %H:%M"))
                + ";"
                + person.phone
                + ";"
                + person_email
                + ";"
                + parent_phone
                + ";"
                + family_email
                + ";"
                + person.zipcode
                + ";"
                + '"'
                + person.notes.replace('"', '""')
                + '"'
                + "\n"
            )
            response = HttpResponse(
                f"{codecs.BOM_UTF8.decode('utf-8')}{result_string}",
                content_type="text/csv; charset=utf-8",
            )
            response["Content-Disposition"] = 'attachment; filename="personer.csv"'
        return response

    export_csv.short_description = "Eksporter personinformationer (CSV)"

    def anonymize_persons(self, request, queryset):
        class MassConfirmForm(forms.Form):
            confirmation = forms.BooleanField(
                label="Jeg godkender at ovenstående person anonymiseres",
                required=True,
                widget=forms.CheckboxInput(
                    attrs={"style": "color: blue; width: unset;"}
                ),
            )

        if not request.user.has_perm("members.anonymize_persons"):
            self.message_user(
                request, "Du har ikke tilladelse til at anonymisere personer."
            )
            return HttpResponseRedirect(request.get_full_path())

        if queryset.count() > 1:
            self.message_user(
                request, "Kun én person kan anonymiseres ad gangen.", level="error"
            )
            return HttpResponseRedirect(request.get_full_path())

        for person in queryset:
            if person.anonymized:
                self.message_user(
                    request,
                    "Den valgte person er allerede anonymiseret.",
                    level="error",
                )
                return HttpResponseRedirect(request.get_full_path())

        persons = queryset

        context = admin.site.each_context(request)
        context["persons"] = persons
        context["queryset"] = queryset

        if request.method == "POST" and "confirmation" in request.POST:
            form = MassConfirmForm(request.POST)

            if form.is_valid():
                context["mass_confirmation_form"] = form
                for person in queryset:
                    try:
                        # from Admin UI, allow anonymizing even if person has been logged in or created recently
                        # likely this is by request from user
                        person.anonymize(request, relaxed=True)
                    except Exception as e:
                        self.message_user(
                            request,
                            f"Fejl under anonymisering: {str(e)}",
                            level="error",
                        )
                        return HttpResponseRedirect(request.get_full_path())

                self.message_user(request, "Personen er blevet anonymiseret.")
                return HttpResponseRedirect(request.get_full_path())

        context["mass_confirmation_form"] = MassConfirmForm()

        return render(
            request,
            "admin/anonymize_persons.html",
            context,
        )

    anonymize_persons.short_description = "Anonymisér person"

    # Include department volunteers and families related via participants, waiting lists or invites.
    def get_queryset(self, request):
        qs = super(PersonAdmin, self).get_queryset(request)
        if (
            request.user.is_superuser
            or request.user.has_perm("members.view_all_persons")
            or request.user.has_perm("members.view_all_departments")
        ):
            return qs
        else:
            departments = Department.objects.filter(
                adminuserinformation__user=request.user
            ).values("id")
            return qs.filter(
                Q(
                    family__person__activityparticipant__activity__department__in=departments
                )
                | Q(family__person__waitinglist__department__in=departments)
                | Q(
                    family__person__activityinvite__activity__department__in=departments
                )
                | Q(volunteer__department__in=departments)
            ).distinct()
