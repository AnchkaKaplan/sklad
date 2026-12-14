import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models
from django.db.models.functions import Cast, Concat


def label_existing_products(apps, schema_editor):
    product = apps.get_model("product", "Product")
    product.objects.using(schema_editor.connection.alias).filter(short_name="").update(
        short_name=Concat(models.Value("Товар #"), Cast("pk", models.CharField()))
    )


class Migration(migrations.Migration):
    dependencies = [
        ("product", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterField(
            model_name="productgroup",
            name="parent",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="parent_group", to="product.productgroup",
            ),
        ),
        migrations.AlterField(
            model_name="product", name="group",
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="product.productgroup"),
        ),
        migrations.AlterField(
            model_name="product", name="type",
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="product.producttype"),
        ),
        migrations.AddField(
            model_name="product", name="base_unit",
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.PROTECT, to="product.unitofmeasure"),
        ),
        migrations.AddField(
            model_name="product", name="created_by",
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name="product", name="short_name",
            field=models.CharField(default="", max_length=150), preserve_default=False,
        ),
        migrations.RunPython(label_existing_products, migrations.RunPython.noop),
        migrations.AddField(model_name="product", name="full_name", field=models.CharField(blank=True, max_length=500)),
        migrations.AddField(model_name="product", name="brand", field=models.CharField(blank=True, max_length=150)),
        migrations.AddField(model_name="product", name="description", field=models.TextField(blank=True)),
        migrations.AddField(model_name="product", name="is_archived", field=models.BooleanField(default=False)),
        migrations.AddField(
            model_name="product", name="created_at",
            field=models.DateTimeField(auto_now_add=True, default=django.utils.timezone.now), preserve_default=False,
        ),
        migrations.AddField(
            model_name="product", name="updated_at",
            field=models.DateTimeField(auto_now=True, default=django.utils.timezone.now), preserve_default=False,
        ),
    ]
