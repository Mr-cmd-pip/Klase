from django.contrib.auth.hashers import identify_hasher, make_password
from django.db import migrations


def hash_plain(apps, schema_editor):
    # Historical models do not run the save() mixin, so hash explicitly; update() skips save() on purpose.
    for name in ('Student', 'Instructor'):
        Model = apps.get_model('main', name)
        for row in Model.objects.all().only('pk', 'password'):
            try:
                identify_hasher(row.password)
            except ValueError:
                Model.objects.filter(pk=row.pk).update(password=make_password(row.password))


class Migration(migrations.Migration):
    dependencies = [('main', '0003_alter_student_photo')]
    # Irreversible by design: the original plain-text passwords are not kept.
    operations = [migrations.RunPython(hash_plain, migrations.RunPython.noop)]
