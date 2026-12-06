import datetime
import json

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils import timezone

from members.models.family import Family
from members.models.person import Person
from members.utils.user import has_user, user_to_person
from members.views.UnacceptedInvitations import get_unaccepted_invitations_for_family


class FamilyEmailPreferenceForm(forms.ModelForm):
    class Meta:
        model = Family
        fields = ["dont_send_mails"]
        labels = {"dont_send_mails": "Jeg ønsker ikke at modtage e-mails"}


@login_required
@user_passes_test(has_user, "/admin_signup/")
def FamilyDetails(request):
    family = user_to_person(request.user).family

    form = FamilyEmailPreferenceForm(
        request.POST if request.method == "POST" else None, instance=family
    )
    if request.method == "POST" and form.is_valid():
        if form.has_changed():
            with transaction.atomic():
                form.save()
                LogEntry.objects.log_action(
                    user_id=request.user.pk,
                    content_type_id=ContentType.objects.get_for_model(family).pk,
                    object_id=family.pk,
                    object_repr=str(family),
                    action_flag=CHANGE,
                    change_message=json.dumps(
                        [
                            {
                                "changed": {
                                    "fields": [
                                        str(
                                            Family._meta.get_field(
                                                "dont_send_mails"
                                            ).verbose_name
                                        )
                                    ]
                                }
                            }
                        ]
                    ),
                )
        messages.success(request, "Familiens e-mailindstilling er gemt.")
        return redirect("family_detail")

    need_confirmation = family.confirmed_at is None or (
        family.confirmed_at
        < timezone.now()
        - datetime.timedelta(days=settings.REQUEST_FAMILY_VALIDATION_PERIOD)
    )
    unaccepted_invitations = get_unaccepted_invitations_for_family(family)

    context = {
        "family": family,
        "email_preference_form": form,
        "need_confirmation": need_confirmation,
        "children": family.person_set.filter(membertype=Person.CHILD),
        "request_parents": family.person_set.exclude(membertype=Person.CHILD).count()
        < 1,
        "ordered_persons": family.person_set.order_by("membertype").all(),
        "invites": unaccepted_invitations,
    }
    return render(request, "members/family_details.html", context)
