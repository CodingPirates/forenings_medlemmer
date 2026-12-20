#!/usr/bin/env python
# -*- coding: utf-8 -*-
import uuid
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

import members.models.emailtemplate
import members.models.waitinglist


# Calculate a day 14 days in the future
# TODO: make configurable in settings file
def _defaultInviteExpiretime():
    now = timezone.now()
    return now + timedelta(days=14)


class ActivityInvite(models.Model):
    class Meta:
        verbose_name = "Invitation"
        verbose_name_plural = "Invitationer"
        unique_together = ("activity", "person")

    activity = models.ForeignKey(
        "Activity", on_delete=models.DO_NOTHING, verbose_name="Aktivitet"
    )
    person = models.ForeignKey("Person", on_delete=models.CASCADE)
    invite_dtm = models.DateField("Inviteret", default=timezone.now)
    expire_dtm = models.DateField("Udløber", default=_defaultInviteExpiretime)
    rejected_at = models.DateField("Afslået", blank=True, null=True)
    help_price = f"Hvis det er et forløb / en sæsonaktivitet fratrækkes der automatisk {settings.MINIMUM_SEASON_PRICE_IN_DKK} kr. "
    help_price += (
        "til Coding Pirates Denmark pr. deltager. Denne pris overskriver prisen "
    )
    help_price += "på aktiviteten. Angiv kun en pris hvis denne deltager skal have en "
    help_price += "anden pris end angivet i aktiviteten. Hvis der angives en anden "
    help_price += (
        "pris, skal noten udfyldes med en begrundelse for denne prisoverskrivelse. "
    )
    help_price += "Denne note er synlig for den inviterede deltager."
    price_in_dkk = models.DecimalField(
        "Pris",
        max_digits=10,
        decimal_places=2,
        help_text=help_price,
        null=True,
        blank=True,
    )
    price_note = models.TextField("Note om særpris", blank=True)
    extra_email_info = models.TextField("Ekstra email info", blank=True)
    reminder_sent_at = models.DateField("Påmindet", blank=True, null=True)
    decline_uuid = models.UUIDField(
        "UUID til at afvise invitationen",
        blank=True,
        null=True,
        default=uuid.uuid4,
        unique=True,
    )
    decline_reason = models.TextField("Grund til afslag", blank=True, null=True)

    def clean(self):
        # Make sure we are not inviting outside activivty age limit
        if not (
            self.activity.start_date < timezone.now().date()
            or self.activity.min_age <= self.person.age_years() <= self.activity.max_age
        ):
            raise ValidationError(
                "Aktiviteten er kun for personer mellem "
                + str(self.activity.min_age)
                + " og "
                + str(self.activity.max_age)
                + " år"
            )

        if (
            self.price_in_dkk != self.activity.price_in_dkk
            and self.price_in_dkk is not None
            and self.price_note == ""
        ):
            raise ValidationError(
                "Du skal angive en begrundelse for den særlige pris for denne deltager. Noten er ikke synlig for deltageren."
            )

        errors = {}
        min_amount = self.activity.get_min_amount(self.activity.activitytype.id)

        if self.price_in_dkk is not None and self.price_in_dkk < min_amount:
            errors["price_in_dkk"] = (
                f"Prisen er for lav. Denne type aktivitet skal koste mindst {min_amount} kr."
            )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        # Make sure price note is filled if there is a special price
        if self.price_in_dkk is None:
            self.price_in_dkk = self.activity.price_in_dkk

        if not self.id:
            super(ActivityInvite, self).save(*args, **kwargs)

            # Send out invitation email
            template = members.models.emailtemplate.EmailTemplate.objects.get(
                idname="ACT_INVITE"
            )

            context = {
                "activity": self.activity,
                "activity_invite": self,
                "person": self.person,
                "family": self.person.family,
                "email_extra_info": self.extra_email_info,
            }

            if self.person.email and (self.person.email != self.person.family.email):
                # If invited has own email, also send to that.
                template.makeEmail(
                    [self.person, self.person.family],
                    context,
                    True,
                )
            else:
                # otherwise use only family
                template.makeEmail(
                    self.person.family,
                    context,
                    True,
                )

            # Remove from the activity department's waiting list when configured.
            if (
                self.activity.is_season()
                and self.activity.remove_from_waiting_list_on_invite
            ):
                reason = (
                    f"invitation til aktivitet {self.activity.name} "
                    f"(id:{self.activity_id})"
                )
                with members.models.waitinglist.waiting_list_removal_reason(reason):
                    members.models.waitinglist.WaitingList.objects.filter(
                        person=self.person, department=self.activity.department
                    ).delete()
        else:
            return super(ActivityInvite, self).save(*args, **kwargs)

    def __str__(self):
        return "{}, {}".format(self.activity, self.person)
