import json

from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.contenttypes.models import ContentType

PERSON_CHANGES_PREFIX = "Personoplysninger ændret: "


def log_person_changes(request, person, changes):
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return

    if not changes:
        return

    details = "; ".join(
        f"{label}: {json.dumps(str(old), ensure_ascii=False)} → "
        f"{json.dumps(str(new), ensure_ascii=False)}"
        for label, old, new in changes
    )
    LogEntry.objects.create(
        user_id=request.user.pk,
        content_type=ContentType.objects.get_for_model(person),
        object_id=person.pk,
        object_repr=str(person),
        action_flag=CHANGE,
        change_message=PERSON_CHANGES_PREFIX + details,
    )
