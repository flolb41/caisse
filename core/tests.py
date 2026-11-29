from decimal import Decimal
import sqlite3
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command, CommandError
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from accounts.models import CustomUser
from products.models import Category, Product
from sales.models import Sale, SaleItem
from suppliers.models import PurchaseInvoice, Supplier


class DashboardAccessTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(username='alice', password='secret123', role=CustomUser.RESPONSIBLE)

    def test_dashboard_requires_login(self):
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 302)

    def test_dashboard_is_reachable_for_logged_user(self):
        self.client.login(username='alice', password='secret123')
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 200)

    def test_dashboard_displays_unpaid_and_late_supplier_invoices(self):
        supplier = Supplier.objects.create(name='Supermarché')
        PurchaseInvoice.objects.create(
            supplier=supplier,
            invoice_number='FAC-OPEN-DASHBOARD',
            issue_date='2026-11-06',
            total='12.50',
            status=PurchaseInvoice.STATUS_OPEN,
        )
        PurchaseInvoice.objects.create(
            supplier=supplier,
            invoice_number='FAC-LATE-DASHBOARD',
            issue_date='2026-10-06',
            total='25.00',
            status=PurchaseInvoice.STATUS_LATE,
        )
        PurchaseInvoice.objects.create(
            supplier=supplier,
            invoice_number='FAC-PAID-DASHBOARD',
            issue_date='2026-10-01',
            total='8.00',
            status=PurchaseInvoice.STATUS_PAID,
        )

        self.client.force_login(self.user)
        response = self.client.get(reverse('dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['unpaid_invoices_count'], 2)
        self.assertEqual(response.context['unpaid_invoices_total'], Decimal('37.50'))
        self.assertEqual(response.context['late_invoices_count'], 1)
        self.assertContains(response, 'Factures fournisseurs impayées')
        self.assertContains(response, 'Voir les factures')

    def test_dashboard_best_sellers_distinguishes_products_with_same_name_and_ignores_cancelled_sales(self):
        first_category = Category.objects.create(name='Boissons', slug='dashboard-boissons')
        second_category = Category.objects.create(name='Épicerie', slug='dashboard-epicerie')
        first_product = Product.objects.create(
            category=first_category,
            name='Cola',
            selling_price='2.00',
            stock_quantity='10',
        )
        second_product = Product.objects.create(
            category=second_category,
            name='Cola',
            selling_price='2.00',
            stock_quantity='10',
        )

        valid_sale = Sale.objects.create(
            cashier=self.user,
            payment_method=Sale.PAYMENT_CASH,
            total='6.00',
            status=Sale.STATUS_VALIDATED,
        )
        SaleItem.objects.create(
            sale=valid_sale,
            product=first_product,
            quantity='2',
            unit_price='2.00',
            line_total='4.00',
        )
        SaleItem.objects.create(
            sale=valid_sale,
            product=second_product,
            quantity='1',
            unit_price='2.00',
            line_total='2.00',
        )
        cancelled_sale = Sale.objects.create(
            cashier=self.user,
            payment_method=Sale.PAYMENT_CASH,
            total='20.00',
            status=Sale.STATUS_CANCELLED,
        )
        SaleItem.objects.create(
            sale=cancelled_sale,
            product=first_product,
            quantity='10',
            unit_price='2.00',
            line_total='20.00',
        )

        self.client.force_login(self.user)
        response = self.client.get(reverse('dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context['best_sellers'],
            [
                {'name': 'Cola', 'total_quantity': Decimal('2')},
                {'name': 'Cola', 'total_quantity': Decimal('1')},
            ],
        )


class ReadinessCommandTests(TransactionTestCase):
    def test_catalog_audit_reports_candidates_without_changing_records(self):
        category = Category.objects.create(name='Boissons', slug='audit-boissons')
        product = Product.objects.create(
            category=category,
            name='Bière Debug 123abc',
            selling_price='4.50',
        )
        original_count = Product.objects.count()
        output = StringIO()

        call_command('audit_catalog', stdout=output)

        self.assertIn(f'id={product.pk}', output.getvalue())
        self.assertIn('nom de test ou suffixe généré', output.getvalue())
        self.assertEqual(Product.objects.count(), original_count)
        self.assertTrue(Product.objects.filter(pk=product.pk).exists())

    def test_database_backup_is_integrity_checked_and_does_not_overwrite(self):
        with TemporaryDirectory() as temporary_directory:
            output_path = Path(temporary_directory) / 'bar-backup.sqlite3'
            call_command('backup_database', output=str(output_path), stdout=StringIO())

            backup = sqlite3.connect(output_path)
            try:
                integrity = backup.execute('PRAGMA integrity_check').fetchone()[0]
                self.assertEqual(integrity, 'ok')
                self.assertIsNotNone(
                    backup.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name='django_migrations'"
                    ).fetchone()
                )
            finally:
                backup.close()

            with self.assertRaises(CommandError):
                call_command('backup_database', output=str(output_path), stdout=StringIO())

    @override_settings(DEBUG=False)
    def test_demo_data_command_refuses_to_run_with_debug_disabled(self):
        with self.assertRaises(CommandError):
            call_command('populate_demo_data', stdout=StringIO())
