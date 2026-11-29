import re
from collections import Counter

from django.core.management.base import BaseCommand
from django.db.models import Count

from products.models import Category, Product
from sales.models import SaleItem
from suppliers.models import PurchaseInvoiceItem


DEMO_MARKER = re.compile(r'\b(debug|test|demo|dummy|exemple|essai)\b', re.IGNORECASE)
GENERATED_SUFFIX = re.compile(r'(?:^|[_\s])[0-9a-f]{6,8}$', re.IGNORECASE)


class Command(BaseCommand):
    help = 'Report potential demo or duplicate catalog entries without changing data.'

    def handle(self, *args, **options):
        categories = list(
            Category.objects.order_by('name', 'pk')
        )
        products = list(
            Product.objects.select_related('category').order_by('name', 'pk')
        )
        product_name_counts = Counter(product.name.casefold() for product in products)
        sale_counts = dict(
            SaleItem.objects.values_list('product_id')
            .annotate(count=Count('product_id'))
        )
        purchase_counts = dict(
            PurchaseInvoiceItem.objects.values_list('product_id')
            .annotate(count=Count('product_id'))
        )

        self.stdout.write('CATÉGORIES')
        for category in categories:
            reasons = []
            if DEMO_MARKER.search(category.name) or GENERATED_SUFFIX.search(category.name):
                reasons.append('nom à vérifier')
            marker = ', candidat à vérifier' if reasons else ''
            self.stdout.write(
                f'  id={category.pk} | {category.name} | '
                f'{Product.objects.filter(category_id=category.pk).count()} produit(s){marker}'
            )

        self.stdout.write('PRODUITS')
        candidate_count = 0
        for product in products:
            reasons = []
            if DEMO_MARKER.search(product.name) or GENERATED_SUFFIX.search(product.name):
                reasons.append('nom de test ou suffixe généré')
            if product_name_counts[product.name.casefold()] > 1:
                reasons.append('nom en doublon')
            if reasons:
                candidate_count += 1
            review = '; '.join(reasons) if reasons else 'aucun indicateur automatique'
            self.stdout.write(
                f'  id={product.pk} | {product.name} | catégorie={product.category.name} | '
                f'stock={product.stock_quantity} | ventes={sale_counts.get(product.pk, 0)} | '
                f'achats={purchase_counts.get(product.pk, 0)} | {review}'
            )

        self.stdout.write(
            self.style.WARNING(
                f'{candidate_count} produit(s) à vérifier manuellement. '
                'Aucune donnée n’a été modifiée.'
            )
        )
