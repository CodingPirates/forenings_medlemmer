from django.db import migrations


def rename_activity_type(apps, schema_editor, old_id, new_id, display_name):
    ActivityType = apps.get_model("members", "ActivityType")
    Activity = apps.get_model("members", "Activity")
    db = schema_editor.connection.alias
    activity_types = ActivityType.objects.using(db)

    old_type = activity_types.filter(pk=old_id).first()
    if old_type is None:
        return
    if activity_types.filter(pk=new_id).exists():
        raise RuntimeError(
            f"Cannot rename activity type {old_id!r}: {new_id!r} already exists."
        )

    activity_types.create(
        id=new_id, display_name=display_name, description=old_type.description
    )
    activity_types.filter(pk=new_id).update(updated_dtm=old_type.updated_dtm)
    Activity.objects.using(db).filter(activitytype_id=old_id).update(
        activitytype_id=new_id
    )
    old_type.delete(using=db)


def forwards(apps, schema_editor):
    rename_activity_type(apps, schema_editor, "FORLØB", "SÆSON", "Sæson")


def backwards(apps, schema_editor):
    rename_activity_type(apps, schema_editor, "SÆSON", "FORLØB", "Forløb")


class Migration(migrations.Migration):
    dependencies = [
        ("members", "0127_alter_activity_price_in_dkk"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
