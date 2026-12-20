from django.db import transaction

from members.models.person import Person
from members.utils.admin_log import log_person_changes

ADDRESS_FIELDS = (
    "city",
    "zipcode",
    "streetname",
    "housenumber",
    "floor",
    "door",
    "placename",
    "dawa_id",
)


def save_and_log_person(person, form, request, field_names):
    previous = Person.objects.get(pk=person.pk) if person.pk else None
    person.save()
    if previous is None:
        return

    current = Person.objects.get(pk=person.pk)
    changes = []
    for field_name in field_names:
        old = getattr(previous, field_name)
        new = getattr(current, field_name)
        if old != new:
            field = form.fields[field_name]
            if hasattr(field, "choices"):
                choices = {str(value): str(label) for value, label in field.choices}
                old = choices.get(str(old), old)
                new = choices.get(str(new), new)
            changes.append(
                (
                    str(field.label),
                    "(ikke angivet)" if old is None else old,
                    "(ikke angivet)" if new is None else new,
                )
            )
    log_person_changes(request, current, changes)


@transaction.atomic
def UpdatePersonFromForm(person, form, request):
    # Update person and if selected - relatives

    person.name = form.cleaned_data["name"]
    person.email = form.cleaned_data["email"]
    person.phone = form.cleaned_data["phone"]
    person.birthday = form.cleaned_data["birthday"]
    person.city = form.cleaned_data["city"]
    person.zipcode = form.cleaned_data["zipcode"]
    person.streetname = form.cleaned_data["streetname"]
    person.housenumber = form.cleaned_data["housenumber"]
    person.floor = form.cleaned_data["floor"]
    person.door = form.cleaned_data["door"]
    person.placename = form.cleaned_data["placename"]
    person.dawa_id = form.cleaned_data["dawa_id"]
    save_and_log_person(person, form, request, form.Meta.fields)

    if form.cleaned_data["address_global"] in "True":
        relatives = person.family.person_set.all()

        for relative in relatives:
            relative.city = form.cleaned_data["city"]
            relative.zipcode = form.cleaned_data["zipcode"]
            relative.streetname = form.cleaned_data["streetname"]
            relative.housenumber = form.cleaned_data["housenumber"]
            relative.floor = form.cleaned_data["floor"]
            relative.door = form.cleaned_data["door"]
            relative.placename = form.cleaned_data["placename"]
            relative.dawa_id = form.cleaned_data["dawa_id"]

            save_and_log_person(relative, form, request, ADDRESS_FIELDS)
