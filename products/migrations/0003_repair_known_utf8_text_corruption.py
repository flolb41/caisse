from django.db import migrations


def repair_known_text(apps, schema_editor):
    Category = apps.get_model('products', 'Category')
    Product = apps.get_model('products', 'Product')
    Event = apps.get_model('events', 'Event')

    for category in Category.objects.all().iterator():
        corrected_name = category.name.replace('Bi?res', 'Bières').replace(
            'Bieres',
            'Bières',
        )
        if corrected_name == category.name:
            continue

        duplicate = Category.objects.filter(name=corrected_name).exclude(
            pk=category.pk
        ).first()
        if not duplicate:
            category.name = corrected_name
            category.save(update_fields=['name'])
            continue

        canonical = Category.objects.filter(slug='bieres').first()
        if canonical and canonical.pk in (category.pk, duplicate.pk):
            keeper = canonical
            removed = duplicate if keeper.pk == category.pk else category
            Product.objects.filter(category_id=removed.pk).update(
                category_id=keeper.pk
            )
            removed.delete()
            if keeper.name != corrected_name:
                keeper.name = corrected_name
                keeper.save(update_fields=['name'])
            if keeper.slug != 'bieres':
                keeper.slug = 'bieres'
                keeper.save(update_fields=['slug'])
        else:
            Product.objects.filter(category_id=category.pk).update(
                category_id=duplicate.pk
            )
            category.delete()

    product_name_corrections = (
        ('Bi?re', 'Bière'),
        ('Bi�re', 'Bière'),
        ('Biere ', 'Bière '),
    )
    for product in Product.objects.all().iterator():
        corrected_name = product.name
        for incorrect, correct in product_name_corrections:
            if corrected_name.startswith(incorrect):
                corrected_name = correct + corrected_name[len(incorrect):]
                break

        corrected_description = product.description.replace(
            'Snack sal?',
            'Snack salé',
        ).replace('Snack sal�', 'Snack salé')

        update_fields = []
        if corrected_name != product.name:
            product.name = corrected_name
            update_fields.append('name')
        if corrected_description != product.description:
            product.description = corrected_description
            update_fields.append('description')
        if update_fields:
            product.save(update_fields=update_fields)

    Event.objects.filter(name='Soir?e associative').update(
        name='Soirée associative'
    )
    Event.objects.filter(name='Soir�e associative').update(
        name='Soirée associative'
    )


class Migration(migrations.Migration):

    dependencies = [
        ('events', '0001_initial'),
        ('products', '0002_product_size_or_content_and_photo_image'),
    ]

    operations = [
        migrations.RunPython(repair_known_text, migrations.RunPython.noop),
    ]
