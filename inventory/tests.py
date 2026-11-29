from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from accounts.models import CustomUser
from inventory.models import StockMovement
from products.models import Category, Product


class InventoryOverviewTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username='stockkeeper',
            password='secret123',
            role=CustomUser.RESPONSIBLE,
        )
        self.category = Category.objects.create(name='Boissons', slug='boissons')
        self.product = Product.objects.create(
            category=self.category,
            name='Limonade',
            selling_price=Decimal('3.50'),
            purchase_price=Decimal('1.80'),
            stock_quantity=Decimal('12'),
            alert_threshold=Decimal('5'),
            unit='bouteille',
        )
        self.client.force_login(self.user)

    def test_stock_overview_page_renders(self):
        response = self.client.get(reverse('stock_overview'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Ajustement de stock')
        self.assertContains(response, self.product.name)

    def test_stock_movement_history_can_be_searched_filtered_and_paginated(self):
        for index in range(27):
            StockMovement.objects.create(
                product=self.product,
                quantity=Decimal('1'),
                movement_type=(
                    StockMovement.MOVEMENT_DELIVERY
                    if index == 0
                    else StockMovement.MOVEMENT_ADJUSTMENT
                ),
                reference=f'REF-{index:02d}',
                notes='Réception recherchée' if index == 0 else 'Inventaire',
                user=self.user,
            )

        response = self.client.get(
            reverse('stock_overview'),
            {'q': 'recherchée', 'movement_type': StockMovement.MOVEMENT_DELIVERY},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['movement_page'].paginator.count, 1)
        self.assertEqual(response.context['movements'][0].reference, 'REF-00')

        response = self.client.get(
            reverse('stock_overview'),
            {'movement_type': StockMovement.MOVEMENT_ADJUSTMENT, 'page': '2'},
        )
        self.assertEqual(response.context['movement_page'].paginator.count, 26)
        self.assertEqual(response.context['movement_page'].number, 2)
        self.assertEqual(len(response.context['movements']), 1)
        self.assertContains(response, 'movement_type=adjustment')

    def test_manual_stock_adjustment_updates_quantity_and_logs_movement(self):
        response = self.client.post(
            reverse('stock_overview'),
            {
                'product_id': self.product.id,
                'direction': 'in',
                'quantity': '8',
                'notes': 'Livraison test',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal('20'))
        self.assertTrue(
            StockMovement.objects.filter(
                product=self.product,
                movement_type=StockMovement.MOVEMENT_ADJUSTMENT,
                user=self.user,
            ).exists()
        )

    def test_manual_stock_out_adjustment_rejects_insufficient_stock(self):
        response = self.client.post(
            reverse('stock_overview'),
            {
                'product_id': self.product.id,
                'direction': 'out',
                'quantity': '20',
                'notes': 'Sortie trop grande',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal('12'))
        self.assertContains(response, 'insuffisant')

    def test_manual_stock_adjustment_rejects_invalid_quantity_without_movement(self):
        response = self.client.post(
            reverse('stock_overview'),
            {
                'product_id': self.product.id,
                'direction': 'in',
                'quantity': 'NaN',
                'notes': 'Quantité invalide',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal('12'))
        self.assertFalse(StockMovement.objects.exists())
        self.assertContains(response, 'La quantité doit être supérieure à 0.')

    def test_manual_stock_adjustment_rejects_unknown_direction(self):
        response = self.client.post(
            reverse('stock_overview'),
            {
                'product_id': self.product.id,
                'direction': 'sideways',
                'quantity': '2',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal('12'))
        self.assertFalse(StockMovement.objects.exists())
        self.assertContains(response, 'Sélectionnez un type de mouvement valide.')

    def test_physical_stocktake_sets_counted_quantity_and_logs_difference(self):
        response = self.client.post(
            reverse('stock_overview'),
            {
                'action': 'stocktake',
                'product_id': self.product.id,
                'quantity': '9.500',
                'notes': 'Comptage du rayon',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal('9.500'))
        movement = StockMovement.objects.get(reference='stocktake')
        self.assertEqual(movement.quantity, Decimal('-2.500'))
        self.assertEqual(movement.notes, 'Comptage du rayon')
        self.assertContains(response, 'écart de -2.500 bouteille')

    def test_physical_stocktake_rejects_negative_count(self):
        response = self.client.post(
            reverse('stock_overview'),
            {
                'action': 'stocktake',
                'product_id': self.product.id,
                'quantity': '-1',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal('12'))
        self.assertFalse(StockMovement.objects.exists())
        self.assertContains(response, 'Le stock constaté ne peut pas être négatif.')

    def test_physical_stocktake_without_difference_does_not_create_movement(self):
        response = self.client.post(
            reverse('stock_overview'),
            {
                'action': 'stocktake',
                'product_id': self.product.id,
                'quantity': '12.000',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(StockMovement.objects.exists())
        self.assertContains(response, 'aucun écart constaté')
