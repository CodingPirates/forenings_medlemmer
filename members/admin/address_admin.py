import requests

from django import forms
from django.conf import settings
from django.contrib import admin
from django.contrib.admin.views.autocomplete import AutocompleteJsonView
from django.contrib.admin.widgets import AutocompleteSelect
from django.core.exceptions import PermissionDenied
from django.forms.models import BaseInlineFormSet
from django.http import HttpResponseNotAllowed, JsonResponse
from django.urls import path, reverse

from members.models import (
    Activity,
    Address,
    Department,
    Union,
)
from members.utils.address_lookup import (
    get_address_by_id,
    parse_address_data,
    wash_address,
)


def address_label(address):
    if address.descriptiontext:
        return f"{address.descriptiontext} - {address}"
    return str(address)


def address_from_parsed(parsed):
    return Address(
        **{
            name: parsed[name]
            for name in (
                "streetname",
                "housenumber",
                "floor",
                "door",
                "placename",
                "zipcode",
                "city",
            )
        }
    )


def selected_address_accuracy(parsed):
    result = wash_address(str(address_from_parsed(parsed)))
    if result is None or result[0] != parsed["id_lokalid"]:
        return None
    return result[1]


class AddressChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return address_label(obj)


class AddressAutocompleteSelect(AutocompleteSelect):
    url_name = "%s:members_address_autocomplete"


class AddressAutocompleteView(AutocompleteJsonView):
    def serialize_result(self, obj, to_field_name):
        result = super().serialize_result(obj, to_field_name)
        if isinstance(obj, Address):
            result["text"] = address_label(obj)
        return result


class ManualAddressLookupForm(forms.ModelForm):
    city = forms.CharField(label="By", max_length=200, required=False)

    class Meta:
        model = Address
        fields = (
            "streetname",
            "housenumber",
            "floor",
            "door",
            "placename",
            "zipcode",
            "city",
        )


class AddressAdminForm(forms.ModelForm):
    search_address = forms.CharField(label="Søg adresse", required=False)
    manual_entry = forms.BooleanField(label="Indtast adresse manuelt", required=False)
    selected_address_id = forms.CharField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = Address
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "search_address" in self.fields:
            self.fields["search_address"].widget.attrs[
                "data-token"
            ] = settings.ADRESSEVAELGER_TOKEN
            self.fields["search_address"].widget.attrs["data-address-data-url"] = (
                reverse("admin:members_address_data")
            )
            self.fields["search_address"].widget.attrs["data-manual-lookup-url"] = (
                reverse("admin:members_address_manual_lookup")
            )
        if "region" in self.fields:
            self.fields["region"].required = False
        for name in ("ext_address_id", "ext_address_accuracy"):
            if name in self.fields:
                self.fields[name].disabled = True

    def clean(self):
        cleaned_data = super().clean()
        if "region" not in self.fields:
            return cleaned_data
        address_fields = {
            "streetname",
            "housenumber",
            "floor",
            "door",
            "placename",
            "zipcode",
            "city",
            "municipality",
            "region",
        }
        manual_entry = cleaned_data.get("manual_entry")
        if manual_entry and address_fields.intersection(self.changed_data):
            cleaned_data["ext_address_id"] = ""
            cleaned_data["ext_address_accuracy"] = ""
        address_id = None if manual_entry else cleaned_data.get("selected_address_id")
        if not address_id:
            if not cleaned_data.get("region") and "region" not in self.errors:
                self.add_error(
                    "region", self.fields["region"].error_messages["required"]
                )
            return cleaned_data

        try:
            data = get_address_by_id(address_id)
        except requests.RequestException:
            self.add_error(
                "search_address", "Adressevælgeren kunne ikke kontaktes. Prøv igen."
            )
            return cleaned_data
        if data is None:
            self.add_error(
                "search_address", "Den valgte adresse kunne ikke findes. Prøv igen."
            )
            return cleaned_data

        parsed = parse_address_data(data)
        try:
            accuracy = selected_address_accuracy(parsed)
        except requests.RequestException:
            self.add_error(
                "search_address", "Adressevask kunne ikke kontaktes. Prøv igen."
            )
            return cleaned_data
        if accuracy is None:
            self.add_error(
                "search_address",
                "Adressevask kunne ikke bekræfte den valgte adresse. "
                "Prøv igen eller indtast adressen manuelt.",
            )
            return cleaned_data
        values = {
            name: parsed[name]
            for name in (
                "streetname",
                "housenumber",
                "floor",
                "door",
                "placename",
                "zipcode",
                "city",
            )
        }
        values["ext_address_id"] = parsed["id_lokalid"]
        values["ext_address_accuracy"] = accuracy
        if parsed["region"]:
            values["region"] = parsed["region"]
        if parsed["municipality_name"]:
            values["municipality"] = parsed["municipality_name"]
        if not cleaned_data.get("ext_address_overwrite"):
            for name in ("latitude", "longitude"):
                coordinate = parsed[name]
                values[name] = f"{coordinate:.6f}" if coordinate is not None else None

        for name, value in values.items():
            self._errors.pop(name, None)
            try:
                cleaned_data[name] = self.fields[name].clean(value)
            except forms.ValidationError as error:
                self.add_error(name, error)
        if not cleaned_data.get("region") and "region" not in self.errors:
            self.add_error("region", self.fields["region"].error_messages["required"])
        return cleaned_data


class ReadOnlyInlineFormSet(BaseInlineFormSet):
    """Skip validation for unchanged read-only inline rows.

    Address admin only shows related objects for context; they are not editable
    from this screen. Marking existing inline forms as empty-permitted avoids
    triggering model validation for unrelated child objects when the address
    itself is saved.
    """

    def _construct_form(self, i, **kwargs):
        form = super()._construct_form(i, **kwargs)
        form.empty_permitted = True
        return form


class AddressUnionInline(admin.TabularInline):
    # Tabular Inline list of Unions using this address object. Read Only
    model = Union
    formset = ReadOnlyInlineFormSet

    class Media:
        css = {"all": ("members/css/custom_admin.css",)}  # Include extra css

    classes = ["hideheader"]
    extra = 0
    fields = ("name",)
    readonly_fields = fields
    can_delete = False

    def get_queryset(self, request):
        return Union.objects.all().order_by("name")

    def has_add_permission(self, request, obj=None):
        return False


class AddressDepartmentInline(admin.TabularInline):
    # Tabular Inline list of Departments using this address object. Read Only
    model = Department
    formset = ReadOnlyInlineFormSet

    class Media:
        css = {"all": ("members/css/custom_admin.css",)}  # Include extra css

    classes = ["hideheader"]
    extra = 0
    fields = ("name",)
    readonly_fields = fields
    can_delete = False

    def get_queryset(self, request):
        return Department.objects.all().order_by("name")

    def has_add_permission(self, request, obj=None):
        return False


class AddressActivityInline(admin.TabularInline):
    # Tabular Inline list of Activities using this address object. Read Only
    model = Activity
    formset = ReadOnlyInlineFormSet

    class Media:
        css = {"all": ("members/css/custom_admin.css",)}  # Include extra css

    classes = ["hideheader"]
    extra = 0
    fields = (
        "name",
        "start_date",
        "end_date",
        "department",
    )
    readonly_fields = fields
    can_delete = False

    def get_queryset(self, request):
        return Activity.objects.all().order_by("name")

    def has_add_permission(self, request, obj=None):
        return False


class AddressRegionListFilter(admin.SimpleListFilter):
    # List filter on region values
    title = "Regioner"
    parameter_name = "region"

    def lookups(self, request, model_admin):
        regionList = [("none", "(ingen region)")]
        lastRegion = ""
        for aRegion in Address.objects.all().order_by("region"):
            if aRegion.region != lastRegion:
                lastRegion = aRegion.region
                regionList += (
                    (
                        str(aRegion.region),
                        str(aRegion.region),
                    ),
                )

        if len(regionList) <= 1:
            return ()

        return regionList

    def queryset(self, request, queryset):
        region_id = request.GET.get(self.parameter_name, None)
        if region_id == "none":
            return queryset.filter(region="")
        if region_id:
            return queryset.filter(region=region_id)
        return queryset


class AddressAdmin(admin.ModelAdmin):
    form = AddressAdminForm
    list_per_page = settings.LIST_PER_PAGE

    readonly_fields = (
        "created_at",
        "created_by",
    )

    search_fields = (
        "streetname",
        "housenumber",
        "floor",
        "door",
        "placename",
        "zipcode",
        "city",
        "region",
        "descriptiontext",
        "ext_address_id",
    )

    list_display = (
        "id",
        "streetname",
        "housenumber",
        "floor",
        "door",
        "placename",
        "zipcode",
        "city",
        "region",
        "descriptiontext",
        "ext_address_id",
        "ext_address_accuracy",
    )

    class Media:
        # Remove title for each record
        # see : https://stackoverflow.com/questions/41376406/remove-title-from-tabularinline-in-admin
        css = {
            "all": ("members/css/custom_admin.css", "members/css/adressevaelger.css")
        }
        js = ("members/js/dawa-autocomplete.js", "members/js/admin-address.js")

    inlines = [AddressUnionInline, AddressDepartmentInline, AddressActivityInline]

    list_filter = (AddressRegionListFilter,)

    def get_queryset(self, request):
        return Address.get_user_addresses(request.user)

    def get_urls(self):
        return [
            path(
                "manual-lookup/",
                self.admin_site.admin_view(self.manual_lookup),
                name="members_address_manual_lookup",
            ),
            path(
                "address-data/",
                self.admin_site.admin_view(self.address_data),
                name="members_address_data",
            ),
            path(
                "autocomplete/",
                self.admin_site.admin_view(
                    AddressAutocompleteView.as_view(admin_site=self.admin_site)
                ),
                name="members_address_autocomplete",
            ),
        ] + super().get_urls()

    def manual_lookup(self, request):
        if not (
            self.has_view_or_change_permission(request)
            or self.has_add_permission(request)
        ):
            raise PermissionDenied
        if request.method != "POST":
            return HttpResponseNotAllowed(["POST"])
        form = ManualAddressLookupForm(request.POST)
        if not form.is_valid():
            return JsonResponse(
                {"error": f"Kontrollér adressefelterne:\n{form.errors.as_text()}"},
                status=400,
            )
        try:
            result = wash_address(str(form.instance).strip())
            if result is None:
                return JsonResponse(
                    {
                        "error": (
                            "Adressevask kunne ikke finde en sikker, aktuel adresse."
                        )
                    },
                    status=422,
                )
            address_id, accuracy = result
            data = get_address_by_id(address_id)
        except requests.RequestException:
            return JsonResponse(
                {"error": "Adresseopslaget kunne ikke gennemføres. Prøv igen."},
                status=502,
            )
        if data is None:
            return JsonResponse(
                {"error": "Den fundne adresse kunne ikke hentes. Prøv igen."},
                status=502,
            )
        parsed = parse_address_data(data)
        if parsed["id_lokalid"] != address_id:
            return JsonResponse(
                {"error": "Adresseopslaget returnerede en anden adresse. Prøv igen."},
                status=502,
            )
        keys = (
            "id_lokalid",
            "streetname",
            "housenumber",
            "floor",
            "door",
            "placename",
            "zipcode",
            "city",
            "municipality_name",
            "region",
            "latitude",
            "longitude",
        )
        return JsonResponse(
            {
                "address": {name: parsed[name] for name in keys},
                "label": str(address_from_parsed(parsed)),
                "accuracy": accuracy,
            }
        )

    def address_data(self, request):
        if not (
            self.has_view_or_change_permission(request)
            or self.has_add_permission(request)
        ):
            raise PermissionDenied
        address_id = request.GET.get("id")
        if not address_id:
            return JsonResponse({"error": "Adresse-id mangler."}, status=400)
        try:
            data = get_address_by_id(address_id)
        except requests.RequestException:
            return JsonResponse(
                {"error": "Adressevælgeren kunne ikke kontaktes. Prøv igen."},
                status=502,
            )
        if data is None:
            return JsonResponse({"error": "Adressen blev ikke fundet."}, status=404)
        parsed = parse_address_data(data)
        try:
            accuracy = selected_address_accuracy(parsed)
        except requests.RequestException:
            return JsonResponse(
                {"error": "Adressevask kunne ikke kontaktes. Prøv igen."}, status=502
            )
        if accuracy is None:
            return JsonResponse(
                {"error": "Adressevask kunne ikke bekræfte den valgte adresse."},
                status=422,
            )
        return JsonResponse(
            {
                "name": parsed["municipality_name"],
                "region": parsed["region"],
                "latitude": parsed["latitude"],
                "longitude": parsed["longitude"],
                "accuracy": accuracy,
            }
        )

    fieldsets = [
        (
            "Adresse",
            {
                "description": (
                    "Adressefelterne udfyldes fra det offentlige adresseregister. "
                    "Beskrivelse indtastes frit. Vælg manuel indtastning for at ændre "
                    "adressefelterne og kontrollere adressen før gemning. "
                    "Manuelle adresser forsøges vasket ved gemning, "
                    "medmindre overskrivning af eksterne adressedata er valgt."
                ),
                "fields": (
                    "search_address",
                    "manual_entry",
                    "selected_address_id",
                    (
                        "streetname",
                        "housenumber",
                    ),
                    (
                        "floor",
                        "door",
                    ),
                    "placename",
                    (
                        "zipcode",
                        "city",
                    ),
                    (
                        "municipality",
                        "region",
                    ),
                    "descriptiontext",
                ),
            },
        ),
        (
            "External address info",
            {
                "description": """
                    <p>Adresse-id og koordinater kommer fra Klimadatastyrelsen.
                    Nøjagtighed angiver resultatet af adressevask.</p>
                    <p>Vælg overskrivning for at beholde egne værdier for længde- og breddegrad.</p>""",
                "fields": (
                    (
                        "ext_address_id",
                        "ext_address_accuracy",
                    ),
                    "ext_address_overwrite",
                    (
                        "longitude",
                        "latitude",
                    ),
                ),
                "classes": ("collapse",),
            },
        ),
        (
            "Yderlige data",
            {
                "fields": ("created_at", "created_by"),
                "description": "Hvornår er denne adresse oprettet og af hvem ?",
                "classes": ("collapse",),
            },
        ),
    ]
