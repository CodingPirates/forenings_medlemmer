from django.db import models
from django.conf import settings

from members.utils.address_lookup import (
    get_address_by_id,
    parse_address_data,
    apply_address_data,
    wash_address,
)

from .department import Department
from .union import Union
from .activity import Activity


class Address(models.Model):
    class Meta:
        verbose_name = "Adresse"
        verbose_name_plural = "Adresser"
        ordering = ["zipcode"]

    streetname = models.CharField("Vejnavn", max_length=200)
    housenumber = models.CharField("Husnummer", max_length=5)
    floor = models.CharField("Etage", max_length=10, blank=True)
    door = models.CharField("Dør", max_length=10, blank=True)
    placename = models.CharField("Stednavn", max_length=200, blank=True)
    city = models.CharField("By", max_length=200)
    zipcode = models.CharField("Postnummer", max_length=4)
    REGION_CHOICES = (
        ("Region Syddanmark", "Syddanmark"),
        ("Region Hovedstaden", "Hovedstaden"),
        ("Region Nordjylland", "Nordjylland"),
        ("Region Midtjylland", "Midtjylland"),
        ("Region Sjælland", "Sjælland"),
        ("Online", "Online"),
        ("Andet", "Andet"),
    )
    region = models.CharField("Region", choices=REGION_CHOICES, max_length=20)
    municipality = models.CharField("Kommune", max_length=100, blank=True)
    longitude = models.DecimalField(
        "Længdegrad", blank=True, null=True, max_digits=9, decimal_places=6
    )
    latitude = models.DecimalField(
        "Breddegrad", blank=True, null=True, max_digits=9, decimal_places=6
    )
    help_temp = """
    Lader dig gemme en anden længde- og breddegrad end oplyst fra DAWA \
    (hvor vi henter adressedata). \
    Spørg os i #medlemsssystem_support på Slack hvis du mangler hjælp.
    """
    ext_address_overwrite = models.BooleanField(
        "Overskriv eksterne adresse data", default=False, help_text=help_temp
    )
    ext_address_id = models.CharField("Eksternt adresse id", max_length=200, blank=True)
    ext_address_accuracy = models.CharField(
        "Ekstern adresse nøjagtighed", max_length=5, blank=True
    )
    created_at = models.DateTimeField(
        "Oprettet", auto_now=False, auto_now_add=True, auto_created=True
    )
    created_by = models.PositiveIntegerField("Oprettet af", default=0)
    descriptiontext = models.CharField("Beskrivelse", max_length=100, blank=True)

    def __str__(self):
        address = f"{self.streetname} {self.housenumber}"
        address = f"{address} {self.floor}" if self.floor != "" else address
        address = f"{address} {self.door}" if self.door != "" else address
        address = f"{address}, {self.placename}" if self.placename != "" else address
        return f"{address}, {self.zipcode} {self.city}"

    def save(self, *args, **kwargs):
        if settings.USE_ADRESSEVASK_ON_SAVE and not self.ext_address_overwrite:
            self.get_ext_address_data()
        super().save(*args, **kwargs)

    def get_ext_address_data(self):
        if self.ext_address_id == "":
            result = wash_address(str(self))
            if result is None:
                return False
            self.ext_address_id, self.ext_address_accuracy = result

        data = get_address_by_id(self.ext_address_id)
        if data is None:
            self.ext_address_id = ""
            return False

        parsed = parse_address_data(data)
        region = self.region
        apply_address_data(self, parsed)
        if not parsed["region"]:
            self.region = region
        if parsed["municipality_name"]:
            self.municipality = parsed["municipality_name"]
        return True

    @staticmethod
    def get_all_address_ids(model):
        return set(model.objects.all().values_list("address_id", flat="True"))

    @staticmethod
    def get_user_addresses(user):
        # If superuser, return all addresses
        if user.is_superuser:
            return Address.objects.all().order_by("streetname", "housenumber", "city")

        # Get addresses for Departments that user can administrate
        if user.has_perm("members.view_all_departments"):
            department_qs = Department.objects.all()
        else:
            department_qs = Department.objects.filter(adminuserinformation__user=user)
        department_address_ids = set(department_qs.values_list("address_id", flat=True))
        department_ids = set(department_qs.values_list("id", flat=True))

        # Get addresses for Unions that user can administrate:
        if user.has_perm("members.view_all_unions"):
            union_qs = Union.objects.all()
        else:
            union_qs = Union.objects.filter(adminuserinformation__user=user)
        union_address_ids = set(union_qs.values_list("address_id", flat=True))

        # Get addresses for Activities that are linked to departments that user can administrate
        activity_address_ids = set(
            Activity.objects.filter(department_id__in=department_ids).values_list(
                "address_id", flat=True
            )
        )

        # All used address IDs the Unions, Departments, and Activities that user can administrate
        used_address_ids = (
            department_address_ids | union_address_ids | activity_address_ids
        )

        # Unused addresses: not linked to any department, union, or activity in the system
        all_address_ids = set(Address.objects.all().values_list("id", flat=True))
        all_department_address_ids = Address.get_all_address_ids(Department)
        all_union_address_ids = Address.get_all_address_ids(Union)
        all_activity_address_ids = Address.get_all_address_ids(Activity)
        all_used_address_ids = (
            all_department_address_ids
            | all_union_address_ids
            | all_activity_address_ids
        )
        unused_address_ids = all_address_ids - all_used_address_ids

        # Final set of address IDs to show
        address_ids = used_address_ids | unused_address_ids

        return Address.objects.filter(pk__in=address_ids).order_by(
            "streetname", "housenumber", "city"
        )
