from django.db import migrations


def repair_product_names(apps, schema_editor):
    Product = apps.get_model('products', 'Product')
    Product.objects.filter(name='Eau min?rale').update(name='Eau minérale')
    Product.objects.filter(name='Eau min�rale').update(name='Eau minérale')


class Migration(migrations.Migration):

    dependencies = [
        ('products', '0003_repair_known_utf8_text_corruption'),
    ]

    operations = [
        migrations.RunPython(repair_product_names, migrations.RunPython.noop),
    ]
