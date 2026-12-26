from django.db import migrations


def remove_retired_devices(apps, schema_editor):
    db = schema_editor.connection.alias
    content_types = apps.get_model("contenttypes", "ContentType")
    content_types.objects.using(db).filter(app_label="otp_totp", model="totpdevice").delete()
    schema_editor.execute("DROP TABLE IF EXISTS otp_totp_totpdevice")


class Migration(migrations.Migration):
    dependencies = [
        ("matches", "0003_play_services"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("admin", "0003_logentry_add_action_flag_choices"),
    ]
    operations = [
        migrations.RemoveField(model_name="preferences", name="recovery_hash"),
        migrations.RunPython(remove_retired_devices),
    ]
