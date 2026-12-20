import random
from datetime import timedelta, datetime, time
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.utils import timezone
from django.conf import settings
from django.core.validators import RegexValidator
from members.models.municipality import Municipality
from members.models.consent import Consent
from django.core.exceptions import PermissionDenied, ValidationError
from members.models.payment import Payment
from members.models.union import Union
from members.utils.address import format_address
from members.utils.admin_log import PERSON_CHANGES_PREFIX
import logging

logger = logging.getLogger(__name__)


class Person(models.Model):
    class Meta:
        verbose_name = "Person"
        verbose_name_plural = "Personer"
        ordering = ["added_at"]
        permissions = (
            (
                "view_full_address",
                "Can view persons full address + phonenumber + email",
            ),
            (
                "view_all_persons",
                "Can view persons not related to department",
            ),
            (
                "anonymize_persons",
                "Can anonymize persons",
            ),
            (
                "view_consent_information",
                "Can view consent information for persons",
            ),
            (
                "see_contacts_shared_with_cpdk",
                "See contacts shared with CPDK",
            ),
            (
                "see_contacts_shared_with_other",
                "See contacts shared with other",
            ),
        )

    PARENT = "PA"
    GUARDIAN = "GU"
    CHILD = "CH"
    OTHER = "NA"
    MEMBER_TYPE_CHOICES = (
        (PARENT, "Forælder"),
        (GUARDIAN, "Værge"),
        (CHILD, "Barn"),
        (OTHER, "Andet"),
    )
    MALE = "MA"
    FEMALE = "FM"
    OTHER_GENDER = "OT"
    SELECT_GENDER_TEXT = "(Vælg køn)"
    MEMBER_GENDER_CHOICES = (
        ("", SELECT_GENDER_TEXT),
        (MALE, "Dreng"),
        (FEMALE, "Pige"),
        (OTHER_GENDER, "Andet"),
    )
    MEMBER_ADULT_GENDER_CHOICES = (
        ("", SELECT_GENDER_TEXT),
        (MALE, "Mand"),
        (FEMALE, "Kvinde"),
        (OTHER_GENDER, "Andet"),
    )
    membertype = models.CharField(
        "Type", max_length=2, choices=MEMBER_TYPE_CHOICES, default=PARENT
    )
    name = models.CharField(
        "Navn",
        max_length=200,
        validators=[
            RegexValidator(
                r'^(?!.*[:;,"[\]{}*&^%$#@!_+=\/\\\\<>|])\S+\s+\S+.*$',  # noqa: W605
                message="Indtast et gyldigt navn bestående af fornavn og minimum et efternavn.",
            )
        ],
    )
    zipcode = models.CharField("Postnummer", max_length=4, blank=True)
    city = models.CharField("By", max_length=200, blank=True)
    streetname = models.CharField("Vejnavn", max_length=200, blank=True)
    housenumber = models.CharField("Husnummer", max_length=5, blank=True)
    floor = models.CharField("Etage", max_length=10, blank=True)
    door = models.CharField("Dør", max_length=5, blank=True)
    dawa_id = models.CharField("DAWA id", max_length=200, blank=True)
    municipality = models.ForeignKey(
        Municipality,
        on_delete=models.RESTRICT,
        blank=True,
        null=True,  # allow blank/null values since we don't have addresses for all persons
        default=None,
    )
    longitude = models.DecimalField(
        "Længdegrad", blank=True, null=True, max_digits=9, decimal_places=6
    )
    latitude = models.DecimalField(
        "Breddegrad", blank=True, null=True, max_digits=9, decimal_places=6
    )
    updated_dtm = models.DateTimeField("Opdateret", auto_now=True)
    placename = models.CharField("Stednavn", max_length=200, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField("Telefon", max_length=50, blank=True)
    allow_contact_from_cpdk_at = models.DateTimeField(
        "Må Coding Pirates Denmark kontakte mig?", blank=True, null=True
    )
    allow_contact_from_other_at = models.DateTimeField(
        "Må andre afdelinger kontakte mig?", blank=True, null=True
    )
    gender = models.CharField(
        "Køn", max_length=20, choices=MEMBER_GENDER_CHOICES, default=None, null=True
    )
    birthday = models.DateField("Fødselsdag", blank=True, null=True)
    has_certificate = models.DateField("Børneattest", blank=True, null=True)
    family = models.ForeignKey("Family", on_delete=models.CASCADE)
    notes = models.TextField("Noter", blank=True, null=False, default="")
    added_at = models.DateTimeField("Tilføjet", default=timezone.now, blank=False)
    deleted_dtm = models.DateTimeField("Slettet", null=True, blank=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_DEFAULT,
        blank=True,
        null=True,
        default=None,
        related_name="person_user",
    )
    address_invalid = models.BooleanField("Ugyldig adresse", default=False)
    anonymized = models.BooleanField("Anonymiseret", default=False)
    consent = models.ForeignKey(
        Consent, null=True, blank=True, on_delete=models.PROTECT
    )
    consent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_DEFAULT,
        blank=True,
        null=True,
        default=None,
        related_name="person_consent_by",
        verbose_name="Samtykke givet af",
    )
    consent_at = models.DateTimeField("Samtykke dato", null=True, blank=True)
    consent_reminder_sent_at = models.DateTimeField(
        "Samtykke-påmindelse sendt",
        null=True,
        blank=True,
    )
    REGION_CHOICES = (
        ("Region Syddanmark", "Syddanmark"),
        ("Region Hovedstaden", "Hovedstaden"),
        ("Region Nordjylland", "Nordjylland"),
        ("Region Midtjylland", "Midtjylland"),
        ("Region Sjælland", "Sjælland"),
        ("Andet", "Andet"),
    )
    region = models.CharField(
        "Region",
        choices=REGION_CHOICES,
        max_length=20,
        blank=True,
        null=True,
        default=None,
    )

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if self.municipality_id == "":
            self.municipality = None

        if not settings.TESTING:
            updated = self.update_dawa_data(force=True, save=False)
            if updated is not None:
                self = updated
        return super().save(*args, **kwargs)

    def address(self):
        return format_address(self.streetname, self.housenumber, self.floor, self.door)

    def addressWithZip(self):
        return self.address() + ", " + self.zipcode + " " + self.city

    def age_from_birthdate(self, date):
        today = timezone.now().date()
        return (
            today.year - date.year - ((today.month, today.day) < (date.month, date.day))
        )

    def age_years(self):
        if self.birthday is not None:
            return self.age_from_birthdate(self.birthday)
        else:
            return 0

    age_years.admin_order_field = "-birthday"
    age_years.short_description = "Alder"

    def firstname(self):
        return self.name.partition(" ")[0]

    def gender_text(self):
        if self.gender == self.MALE:
            return "Dreng/Mand"
        elif self.gender == self.FEMALE:
            return "Pige/Kvinde"
        elif self.gender == self.OTHER_GENDER:
            return "Andet"
        else:
            return "N/A"

    def is_anonymization_candidate(self, relaxed=False, as_of_date=None):
        """
        Determine if person is a candidate for anonymization.
        We cannot anonymize if there is a payment in the last 5 full fiscal years.

        Args:
            relaxed: If True, only checks for financial transactions. Allows anonymization
                    even if person has been logged in or created recently.
            as_of_date: Evaluate rules as of this calendar date (default: same boundaries
                    as ``timezone.now()``). Use e.g. ``timezone.now().date() + timedelta(days=30)``
                    for consent reminders (~one month before typical candidacy).

        Returns: Tuple (is_candidate, reason):
        - is_candidate: False if e.g. latest_activity
        - reason: Description of why the person is not a candidate
        """

        # we operate with two date boundaries:
        # - 2 years for login or participation in activities
        if as_of_date is None:
            now = timezone.now()
            two_years_ago = now - timedelta(days=2 * 365)
            today = now.date()
        else:
            today = as_of_date
            ref_start = timezone.make_aware(datetime.combine(as_of_date, time.min))
            two_years_ago = ref_start - timedelta(days=2 * 365)

        # consent within last 2 years?
        if self.consent_at and self.consent_at.date() >= two_years_ago.date():
            return False, "Har givet samtykke indenfor seneste 2 år."

        # - January 1st of the year before 5 years ago, i.e. at least 5 full years,
        # for financial transactions
        #
        # current date 2025-09-27 => 2020-01-01
        five_full_fiscal_years = timezone.make_aware(datetime(today.year - 5, 1, 1))

        # If person has participated in activities within the last 2 years, then cannot be anonymized
        # Import here to avoid circular imports
        from .activityparticipant import ActivityParticipant

        latest_participation = (
            ActivityParticipant.objects.filter(person=self)
            .select_related("activity")
            .order_by("-activity__end_date")
            .first()
        )

        if latest_participation and latest_participation.activity.end_date:
            if latest_participation.activity.end_date >= two_years_ago.date():
                return False, "Har deltaget i aktiviteter seneste 2 år."

        # if in relaxed mode, we allow aononymization of persons created or logged in
        if not relaxed:
            if self.added_at >= two_years_ago:
                return False, "Oprettet indenfor seneste 2 år."

            if (
                self.user
                and self.user.last_login
                and self.user.last_login >= two_years_ago
            ):
                return False, "Har logget ind seneste 2 år."

        # A person cannot be anonymized while they have recent payments. For parents
        # and guardians, payments for any family member also prevent anonymization.
        # Children are evaluated individually, so a sibling's payment does not keep
        # an otherwise inactive child in the system.
        if Payment.objects.filter(
            person=self, added_at__gte=five_full_fiscal_years
        ).exists():
            return (
                False,
                "Der eksisterer betaling for personen indenfor seneste 5 fulde regnskabsår.",
            )

        if self.membertype in (self.PARENT, self.GUARDIAN):
            if Payment.objects.filter(
                family=self.family, added_at__gte=five_full_fiscal_years
            ).exists():
                return (
                    False,
                    "Der eksisterer betaling indenfor seneste 5 fulde regnskabsår for familien.",
                )

        # otherwise, the person can be anonymized
        return True, ""

    def update_dawa_data(self, force=False, save=True):
        if self.address_invalid and not force:
            return None
        if (
            self.dawa_id is None
            or self.latitude is None
            or self.longitude is None
            or self.municipality is None
            or force
        ):
            try:
                from members.utils.address_lookup import (
                    search_address,
                    get_address_by_id,
                    parse_address_data,
                    apply_address_data,
                )

                id_lokalid = self.dawa_id or search_address(self.addressWithZip())
                if not id_lokalid:
                    self.address_invalid = True
                    if save:
                        self.save()
                    return self

                data = get_address_by_id(id_lokalid)
                if not data:
                    self.address_invalid = True
                    if save:
                        self.save()
                    return self

                parsed = parse_address_data(data)
                apply_address_data(self, parsed)
                self.municipality = parsed["municipality_obj"]
                if save:
                    self.save()
                return self

            except Exception:
                self.address_invalid = True
                if save:
                    self.save()

    # TODO: Move to dawa_data in utils

    def anonymize(self, request, relaxed=False):
        """
        Anonymize a person.

        Args:
            request: Request object with user that has anonymize_persons permission
            relaxed: If True, uses relaxed validation (only checks financial transactions).
                    Allows anonymization even if person has been logged in or created recently.
        """
        if not request.user.has_perm("members.anonymize_persons"):
            raise PermissionDenied(
                "Du har ikke tilladelse til at anonymisere personer."
            )

        if self.anonymized:
            raise ValidationError("Personen er allerede anonymiseret.")

        is_anonymization_candidate, reason = self.is_anonymization_candidate(
            relaxed=relaxed
        )
        if not is_anonymization_candidate:
            raise ValidationError(
                f"Personen {self.name} kan ikke anonymiseres: {reason}"
            )

        self.name = "Anonymiseret"
        self.zipcode = ""
        self.city = ""
        self.streetname = ""
        self.housenumber = ""
        self.floor = ""
        self.door = ""
        self.dawa_id = ""
        self.longitude = None
        self.latitude = None
        self.placename = ""
        self.email = ""
        self.phone = ""

        if self.birthday:
            original_birthday = self.birthday

            # Make sure we don't end up with the same birthday
            while self.birthday == original_birthday:
                self.birthday = self.birthday.replace(day=random.randint(1, 28))

        self.notes = ""
        self.address_invalid = (
            True  # don't try to update address for anonymized persons
        )
        self.anonymized = True
        self.save()

        person_logs = LogEntry.objects.filter(
            content_type=ContentType.objects.get_for_model(self),
            object_id=self.pk,
        )
        person_logs.filter(change_message__startswith=PERSON_CHANGES_PREFIX).update(
            object_repr="Anonymiseret",
            change_message="Personoplysninger ændret (anonymiseret).",
        )
        waiting_list_logs = person_logs.filter(
            models.Q(change_message__startswith="Tilføjet til venteliste: Person ")
            | models.Q(change_message__startswith="Fjernet fra venteliste: Person ")
        )
        for log_entry in waiting_list_logs:
            action, separator, department = log_entry.change_message.partition(
                ", Afdeling "
            )
            if separator:
                action = action.split(" venteliste: ", 1)[0]
                log_entry.change_message = (
                    f"{action} venteliste: Person Anonymiseret (id:{self.pk}), "
                    f"Afdeling {department}"
                )
                log_entry.object_repr = "Anonymiseret"
                log_entry.save(update_fields=["change_message", "object_repr"])

        if user_id := getattr(request.user, "pk", None):
            LogEntry.objects.create(
                user_id=user_id,
                content_type=ContentType.objects.get_for_model(self),
                object_id=self.pk,
                object_repr=str(self),
                action_flag=CHANGE,
                change_message="Person anonymiseret.",
            )

        # Remove person from all waiting lists
        for waiting_list in self.waitinglist_set.all():
            waiting_list.delete()

        # Remove department/union relationships
        self.department_set.clear()
        self.union_set.clear()

        # Remove union roles
        Union.objects.filter(chairman=self).update(chairman=None)
        Union.objects.filter(second_chair=self).update(second_chair=None)
        Union.objects.filter(cashier=self).update(cashier=None)
        Union.objects.filter(secretary=self).update(secretary=None)

        self.family.anonymize_if_all_persons_anonymized(request)

        # anonymize sent emails
        email_items = self.emailitem_set.all()
        for email_item in email_items:
            email_item.subject = "Anonymiseret"
            email_item.body_text = ""
            email_item.body_html = ""
            email_item.receiver = ""
            email_item.save()

        # anonymize activity participation notes
        activity_items = self.activityparticipant_set.all()
        for activity_item in activity_items:
            activity_item.note = ""
            activity_item.save()

        # anonymize Django user if exists
        if self.user is not None:
            try:
                user = User.objects.get(pk=self.user.pk)
                user.username = f"anonymized-{user.id}"
                user.first_name = "Anonymiseret"
                user.last_name = ""
                user.email = f"anonymized-{user.id}@localhost"
                user.is_superuser = False
                user.is_staff = False
                user.is_active = False
                user.groups.clear()
                user.save()
            except User.DoesNotExist:
                pass  # no user account found for this person, nothing to update then

    firstname.admin_order_field = "name"
    firstname.short_description = "Fornavn"
