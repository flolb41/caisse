from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from accounts.models import CustomUser
from inventory.models import StockMovement
from products.models import Category, Product
from register.models import CashSession
from suppliers.models import PurchaseInvoice, PurchaseInvoiceItem, Supplier
from suppliers.storage import private_receipt_storage


@contextmanager
def temporary_receipt_storage():
    original_location = private_receipt_storage.location
    with TemporaryDirectory() as storage_location:
        private_receipt_storage.location = storage_location
        try:
            yield
        finally:
            private_receipt_storage.location = original_location


class SupplierDeliveryTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username='buyer',
            password='secret123',
            role=CustomUser.TREASURER,
        )
        self.supplier = Supplier.objects.create(name='Brasserie locale', email='fournisseur@bar.local')
        self.category = Category.objects.create(name='Boissons', slug='boissons')
        self.product = Product.objects.create(
            category=self.category,
            name='Bière IPA',
            selling_price=Decimal('5.50'),
            purchase_price=Decimal('2.20'),
            stock_quantity=Decimal('6'),
            alert_threshold=Decimal('3'),
            unit='bouteille',
        )
        self.client.force_login(self.user)

    def test_supplier_page_renders(self):
        response = self.client.get(reverse('supplier_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Réception de marchandise')
        self.assertContains(response, 'Enregistrer un achat en magasin')

    def test_supplier_contact_information_can_be_edited(self):
        response = self.client.post(
            reverse('supplier_edit', args=[self.supplier.pk]),
            {
                'name': 'Brasserie du quartier',
                'phone': '0102030405',
                'email': 'contact@example.test',
                'address': '12 rue des Associations',
                'notes': 'Livraison le mardi',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.supplier.refresh_from_db()
        self.assertEqual(self.supplier.name, 'Brasserie du quartier')
        self.assertEqual(self.supplier.phone, '0102030405')
        self.assertEqual(self.supplier.email, 'contact@example.test')
        self.assertContains(response, 'Brasserie du quartier')

    def test_supplier_edit_rejects_invalid_contact_data(self):
        response = self.client.post(
            reverse('supplier_edit', args=[self.supplier.pk]),
            {
                'name': ' ',
                'phone': '',
                'email': 'adresse-invalide',
                'address': '',
                'notes': '',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.supplier.refresh_from_db()
        self.assertEqual(self.supplier.name, 'Brasserie locale')
        self.assertContains(response, 'obligatoire')
        self.assertContains(response, 'valid')

    def test_create_invoice_saves_valid_open_invoice(self):
        response = self.client.post(
            reverse('supplier_list'),
            {
                'action': 'create_invoice',
                'supplier_id': self.supplier.id,
                'invoice_number': 'FAC-MANUAL-001',
                'issue_date': '2026-11-05',
                'subtotal': '10.00',
                'vat': '2.00',
                'total': '12.00',
                'status': PurchaseInvoice.STATUS_OPEN,
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        invoice = PurchaseInvoice.objects.get(invoice_number='FAC-MANUAL-001')
        self.assertEqual(invoice.total, Decimal('12.00'))
        self.assertEqual(invoice.issue_date.isoformat(), '2026-11-05')

    def test_create_invoice_rejects_invalid_amount_without_saving(self):
        response = self.client.post(
            reverse('supplier_list'),
            {
                'action': 'create_invoice',
                'supplier_id': self.supplier.id,
                'invoice_number': 'FAC-INVALID-AMOUNT',
                'issue_date': '2026-11-05',
                'subtotal': 'NaN',
                'vat': '0',
                'total': '10.00',
                'status': PurchaseInvoice.STATUS_OPEN,
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(PurchaseInvoice.objects.filter(invoice_number='FAC-INVALID-AMOUNT').exists())
        self.assertContains(response, 'Les montants doivent être positifs')

    def test_create_invoice_rejects_total_inconsistent_with_subtotal_and_vat(self):
        response = self.client.post(
            reverse('supplier_list'),
            {
                'action': 'create_invoice',
                'supplier_id': self.supplier.id,
                'invoice_number': 'FAC-INCONSISTENT-TOTAL',
                'issue_date': '2026-11-05',
                'subtotal': '10.00',
                'vat': '2.00',
                'total': '15.00',
                'status': PurchaseInvoice.STATUS_OPEN,
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(PurchaseInvoice.objects.filter(invoice_number='FAC-INCONSISTENT-TOTAL').exists())
        self.assertContains(response, 'Le total doit correspondre au sous-total augmenté de la TVA.')

    def test_create_invoice_cannot_be_marked_paid_without_payment(self):
        response = self.client.post(
            reverse('supplier_list'),
            {
                'action': 'create_invoice',
                'supplier_id': self.supplier.id,
                'invoice_number': 'FAC-UNPAID-STATUS',
                'issue_date': '2026-11-05',
                'subtotal': '10.00',
                'vat': '0',
                'total': '10.00',
                'status': PurchaseInvoice.STATUS_PAID,
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(PurchaseInvoice.objects.filter(invoice_number='FAC-UNPAID-STATUS').exists())
        self.assertContains(response, 'Le statut d’une nouvelle facture doit être ouverte ou en retard.')

    def test_create_invoice_rejects_invalid_date(self):
        response = self.client.post(
            reverse('supplier_list'),
            {
                'action': 'create_invoice',
                'supplier_id': self.supplier.id,
                'invoice_number': 'FAC-INVALID-DATE',
                'issue_date': 'not-a-date',
                'subtotal': '10.00',
                'vat': '0',
                'total': '10.00',
                'status': PurchaseInvoice.STATUS_OPEN,
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(PurchaseInvoice.objects.filter(invoice_number='FAC-INVALID-DATE').exists())
        self.assertContains(response, 'Saisissez une date de facture valide.')

    def test_invoice_list_can_search_and_filter_without_changing_global_totals(self):
        matching_invoice = PurchaseInvoice.objects.create(
            supplier=self.supplier,
            invoice_number='FAC-SEARCH-MATCH',
            issue_date='2026-11-05',
            total=Decimal('15.00'),
            status=PurchaseInvoice.STATUS_OPEN,
        )
        PurchaseInvoice.objects.create(
            supplier=self.supplier,
            invoice_number='FAC-SEARCH-PAID',
            issue_date='2026-11-05',
            total=Decimal('25.00'),
            status=PurchaseInvoice.STATUS_PAID,
        )

        response = self.client.get(
            reverse('supplier_list'),
            {'invoice_search': 'SEARCH', 'invoice_status': PurchaseInvoice.STATUS_OPEN},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['invoices'].object_list), [matching_invoice])
        self.assertEqual(response.context['open_invoices_count'], 1)
        self.assertEqual(response.context['open_invoices_total'], Decimal('15.00'))

    def test_invoice_date_filters_apply_to_list_and_csv_without_changing_totals(self):
        matching_invoice = PurchaseInvoice.objects.create(
            supplier=self.supplier,
            invoice_number='FAC-DATE-IN',
            issue_date='2026-11-05',
            total=Decimal('15.00'),
            status=PurchaseInvoice.STATUS_OPEN,
        )
        PurchaseInvoice.objects.create(
            supplier=self.supplier,
            invoice_number='FAC-DATE-OUT',
            issue_date='2026-10-30',
            total=Decimal('20.00'),
            status=PurchaseInvoice.STATUS_LATE,
        )

        filters = {
            'invoice_start': '2026-11-01',
            'invoice_end': '2026-11-30',
        }
        response = self.client.get(reverse('supplier_list'), filters)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['invoices'].object_list), [matching_invoice])
        self.assertEqual(response.context['open_invoices_count'], 2)
        self.assertEqual(response.context['open_invoices_total'], Decimal('35.00'))

        export = self.client.get(reverse('supplier_list'), {**filters, 'export': 'csv'})
        csv_content = export.content.decode('utf-8-sig')
        self.assertIn('FAC-DATE-IN', csv_content)
        self.assertNotIn('FAC-DATE-OUT', csv_content)

    def test_invoice_date_filter_reports_invalid_and_reversed_ranges(self):
        invalid_response = self.client.get(
            reverse('supplier_list'),
            {'invoice_start': 'invalid-date'},
            follow=True,
        )
        self.assertContains(invalid_response, 'Les dates de recherche doivent être des dates valides.')

        reversed_response = self.client.get(
            reverse('supplier_list'),
            {'invoice_start': '2026-11-30', 'invoice_end': '2026-11-01'},
            follow=True,
        )
        self.assertContains(
            reversed_response,
            'La date de début doit précéder ou être égale à la date de fin.',
        )

    def test_invoice_totals_include_open_and_late_invoices(self):
        PurchaseInvoice.objects.create(
            supplier=self.supplier,
            invoice_number='FAC-OPEN',
            issue_date='2026-11-05',
            total=Decimal('15.00'),
            status=PurchaseInvoice.STATUS_OPEN,
        )
        PurchaseInvoice.objects.create(
            supplier=self.supplier,
            invoice_number='FAC-LATE',
            issue_date='2026-10-05',
            total=Decimal('35.00'),
            status=PurchaseInvoice.STATUS_LATE,
        )
        PurchaseInvoice.objects.create(
            supplier=self.supplier,
            invoice_number='FAC-PAID',
            issue_date='2026-10-05',
            total=Decimal('20.00'),
            status=PurchaseInvoice.STATUS_PAID,
        )

        response = self.client.get(reverse('supplier_list'))

        self.assertEqual(response.context['open_invoices_count'], 2)
        self.assertEqual(response.context['open_invoices_total'], Decimal('50.00'))
        self.assertContains(response, 'Factures impayées')

    def test_open_invoice_can_be_marked_late_and_reopened(self):
        invoice = PurchaseInvoice.objects.create(
            supplier=self.supplier,
            invoice_number='FAC-STATUS-TOGGLE',
            issue_date='2026-11-05',
            total=Decimal('15.00'),
            status=PurchaseInvoice.STATUS_OPEN,
        )

        late_response = self.client.post(
            reverse('supplier_list'),
            {'action': 'toggle_invoice_late', 'invoice_id': invoice.id},
            follow=True,
        )
        invoice.refresh_from_db()
        self.assertEqual(late_response.status_code, 200)
        self.assertEqual(invoice.status, PurchaseInvoice.STATUS_LATE)
        self.assertContains(late_response, 'Facture FAC-STATUS-TOGGLE marquée')

        open_response = self.client.post(
            reverse('supplier_list'),
            {'action': 'toggle_invoice_late', 'invoice_id': invoice.id},
            follow=True,
        )
        invoice.refresh_from_db()
        self.assertEqual(open_response.status_code, 200)
        self.assertEqual(invoice.status, PurchaseInvoice.STATUS_OPEN)

    def test_paid_invoice_cannot_be_marked_late_or_reopened(self):
        invoice = PurchaseInvoice.objects.create(
            supplier=self.supplier,
            invoice_number='FAC-PAID-STATUS-TOGGLE',
            issue_date='2026-11-05',
            total=Decimal('15.00'),
            status=PurchaseInvoice.STATUS_PAID,
        )

        response = self.client.post(
            reverse('supplier_list'),
            {'action': 'toggle_invoice_late', 'invoice_id': invoice.id},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, PurchaseInvoice.STATUS_PAID)
        self.assertContains(response, 'Une facture réglée ne peut pas changer de statut.')

    def test_invoice_list_paginates_beyond_first_page(self):
        PurchaseInvoice.objects.bulk_create([
            PurchaseInvoice(
                supplier=self.supplier,
                invoice_number=f'FAC-PAGE-{index:02d}',
                issue_date='2026-11-05',
                total=Decimal('1.00'),
            )
            for index in range(27)
        ])

        first_page = self.client.get(reverse('supplier_list'))
        second_page = self.client.get(reverse('supplier_list'), {'page': '2'})

        self.assertEqual(first_page.context['invoices'].paginator.count, 27)
        self.assertEqual(first_page.context['invoices'].number, 1)
        self.assertEqual(len(first_page.context['invoices']), 25)
        self.assertEqual(second_page.context['invoices'].number, 2)
        self.assertEqual(len(second_page.context['invoices']), 2)

    def test_invoice_csv_export_respects_filters_and_sanitizes_formula_cells(self):
        matching_supplier = Supplier.objects.create(name='=FORMULA Supplier')
        invoice = PurchaseInvoice.objects.create(
            supplier=matching_supplier,
            invoice_number='=HYPERLINK("https://example.test")',
            issue_date='2026-11-05',
            subtotal=Decimal('10.00'),
            vat=Decimal('2.00'),
            total=Decimal('12.00'),
            status=PurchaseInvoice.STATUS_OPEN,
            payment_reference=' +CMD',
        )
        PurchaseInvoice.objects.create(
            supplier=self.supplier,
            invoice_number='FAC-CSV-EXCLUDED',
            issue_date='2026-11-05',
            total=Decimal('20.00'),
            status=PurchaseInvoice.STATUS_PAID,
        )

        response = self.client.get(
            reverse('supplier_list'),
            {
                'invoice_search': 'FORMULA',
                'invoice_status': PurchaseInvoice.STATUS_OPEN,
                'export': 'csv',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'text/csv; charset=utf-8')
        content = response.content.decode('utf-8-sig')
        self.assertIn("'=HYPERLINK", content)
        self.assertIn("'=FORMULA Supplier", content)
        self.assertIn("' +CMD", content)
        self.assertIn('12,00', content)
        self.assertIn(invoice.get_status_display(), content)
        self.assertNotIn('FAC-CSV-EXCLUDED', content)

    def test_invoice_csv_export_includes_records_beyond_first_page(self):
        PurchaseInvoice.objects.bulk_create([
            PurchaseInvoice(
                supplier=self.supplier,
                invoice_number=f'FAC-EXPORT-{index:02d}',
                issue_date='2026-11-05',
                total=Decimal('1.00'),
            )
            for index in range(27)
        ])

        response = self.client.get(
            reverse('supplier_list'),
            {'export': 'csv', 'page': '2'},
        )

        content = response.content.decode('utf-8-sig')
        self.assertIn('FAC-EXPORT-00', content)
        self.assertIn('FAC-EXPORT-26', content)

    def test_receive_delivery_updates_stock_and_logs_movement(self):
        response = self.client.post(
            reverse('supplier_list'),
            {
                'action': 'receive_delivery',
                'supplier_id': self.supplier.id,
                'product_id': self.product.id,
                'quantity': '12',
                'unit_cost': '2.50',
                'invoice_number': 'FAC-2026-001',
                'issue_date': '2026-11-04',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal('18'))
        self.assertEqual(self.product.purchase_price, Decimal('2.50'))
        self.assertTrue(
            StockMovement.objects.filter(
                product=self.product,
                movement_type=StockMovement.MOVEMENT_DELIVERY,
                user=self.user,
            ).exists()
        )
        invoice = PurchaseInvoice.objects.get(invoice_number='FAC-2026-001')
        self.assertEqual(invoice.total, Decimal('30.00'))
        item = PurchaseInvoiceItem.objects.get(invoice=invoice)
        self.assertEqual(item.quantity, Decimal('12'))
        self.assertEqual(item.line_total, Decimal('30.00'))

    def test_delivery_without_invoice_number_creates_accounting_invoice_and_reference(self):
        response = self.client.post(
            reverse('supplier_list'),
            {
                'action': 'receive_delivery',
                'supplier_id': self.supplier.id,
                'product_id': self.product.id,
                'quantity': '4',
                'unit_cost': '2.25',
                'issue_date': '2026-11-06',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        invoice = PurchaseInvoice.objects.get(supplier=self.supplier)
        self.assertTrue(invoice.invoice_number.startswith('LIV-'))
        self.assertEqual(invoice.issue_date.isoformat(), '2026-11-06')
        self.assertEqual(invoice.total, Decimal('9.00'))
        self.assertEqual(invoice.items.count(), 1)
        self.assertEqual(invoice.items.get().product, self.product)
        self.assertContains(response, invoice.invoice_number)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal('10'))

    def test_receiving_delivery_with_invalid_quantity_does_not_change_stock(self):
        response = self.client.post(
            reverse('supplier_list'),
            {
                'action': 'receive_delivery',
                'supplier_id': self.supplier.id,
                'product_id': self.product.id,
                'quantity': 'invalid',
                'unit_cost': '2.50',
                'invoice_number': 'FAC-INVALID-QTY',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal('6'))
        self.assertFalse(PurchaseInvoice.objects.filter(invoice_number='FAC-INVALID-QTY').exists())
        self.assertContains(response, 'Saisissez une quantité et un coût valides.')

    def test_receiving_delivery_with_same_invoice_adds_amount_and_item(self):
        payload = {
            'action': 'receive_delivery',
            'supplier_id': self.supplier.id,
            'product_id': self.product.id,
            'quantity': '2',
            'unit_cost': '2.50',
            'invoice_number': 'FAC-MULTI-DELIVERY',
            'issue_date': '2026-11-05',
        }
        self.client.post(reverse('supplier_list'), payload, follow=True)
        payload['quantity'] = '3'
        self.client.post(reverse('supplier_list'), payload, follow=True)

        invoice = PurchaseInvoice.objects.get(invoice_number='FAC-MULTI-DELIVERY')
        self.assertEqual(invoice.total, Decimal('12.50'))
        self.assertEqual(invoice.items.count(), 2)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal('11'))

    def test_delivery_invoice_reference_cannot_be_reused_for_another_supplier(self):
        PurchaseInvoice.objects.create(
            supplier=self.supplier,
            invoice_number='FAC-OWNED',
            issue_date='2026-11-05',
            total=Decimal('5.00'),
        )
        other_supplier = Supplier.objects.create(name='Autre fournisseur')

        response = self.client.post(
            reverse('supplier_list'),
            {
                'action': 'receive_delivery',
                'supplier_id': other_supplier.id,
                'product_id': self.product.id,
                'quantity': '2',
                'unit_cost': '2.50',
                'invoice_number': 'FAC-OWNED',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal('6'))
        self.assertEqual(PurchaseInvoice.objects.get(invoice_number='FAC-OWNED').total, Decimal('5.00'))
        self.assertContains(response, 'déjà associée à un autre fournisseur')

    def test_delivery_cannot_add_items_to_paid_invoice(self):
        PurchaseInvoice.objects.create(
            supplier=self.supplier,
            invoice_number='FAC-PAID',
            issue_date='2026-11-05',
            total=Decimal('5.00'),
            status=PurchaseInvoice.STATUS_PAID,
        )

        response = self.client.post(
            reverse('supplier_list'),
            {
                'action': 'receive_delivery',
                'supplier_id': self.supplier.id,
                'product_id': self.product.id,
                'quantity': '2',
                'unit_cost': '2.50',
                'invoice_number': 'FAC-PAID',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.product.refresh_from_db()
        invoice = PurchaseInvoice.objects.get(invoice_number='FAC-PAID')
        self.assertEqual(self.product.stock_quantity, Decimal('6'))
        self.assertEqual(invoice.total, Decimal('5.00'))
        self.assertFalse(invoice.items.exists())
        self.assertContains(response, 'Cette facture n’est plus ouverte')

    def test_supermarket_purchase_with_multiple_products_updates_stock_and_records_expense(self):
        soft_category = Category.objects.create(name='Épicerie', slug='epicerie')
        second_product = Product.objects.create(
            category=soft_category,
            name='Jus de pomme',
            selling_price=Decimal('2.50'),
            purchase_price=Decimal('1.00'),
            stock_quantity=Decimal('2'),
        )
        response = self.client.post(
            reverse('supplier_list'),
            {
                'action': 'record_purchase',
                'supplier_id': self.supplier.id,
                'invoice_number': 'TICKET-SUPER-001',
                'issue_date': '2026-11-05',
                'payment_method': PurchaseInvoice.PAYMENT_CARD,
                'payment_reference': 'CB-123',
                'product_ids': [self.product.id, second_product.id],
                'quantities': ['6', '4'],
                'unit_costs': ['2.50', '1.20'],
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        invoice = PurchaseInvoice.objects.get(invoice_number='TICKET-SUPER-001')
        self.assertEqual(invoice.total, Decimal('19.80'))
        self.assertEqual(invoice.status, PurchaseInvoice.STATUS_PAID)
        self.assertEqual(invoice.payment_method, PurchaseInvoice.PAYMENT_CARD)
        self.assertEqual(invoice.items.count(), 2)

        self.product.refresh_from_db()
        second_product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal('12'))
        self.assertEqual(self.product.purchase_price, Decimal('2.50'))
        self.assertEqual(second_product.stock_quantity, Decimal('6'))
        self.assertEqual(
            StockMovement.objects.filter(reference='TICKET-SUPER-001').count(),
            2,
        )

    def test_supermarket_purchase_saves_valid_receipt_image(self):
        image_buffer = BytesIO()
        Image.new('RGB', (1, 1), color='white').save(image_buffer, format='PNG')
        receipt = SimpleUploadedFile(
            'ticket.png',
            image_buffer.getvalue(),
            content_type='image/png',
        )

        with temporary_receipt_storage():
            response = self.client.post(
                reverse('supplier_list'),
                {
                    'action': 'record_purchase',
                    'supplier_id': self.supplier.id,
                    'invoice_number': 'TICKET-WITH-RECEIPT',
                    'issue_date': '2026-11-06',
                    'payment_method': PurchaseInvoice.PAYMENT_CARD,
                    'product_ids': [self.product.id],
                    'quantities': ['1'],
                    'unit_costs': ['2.50'],
                    'receipt': receipt,
                },
                follow=True,
            )

            self.assertEqual(response.status_code, 200)
            invoice = PurchaseInvoice.objects.get(invoice_number='TICKET-WITH-RECEIPT')
            self.assertTrue(invoice.receipt.name.startswith('supplier_receipts/'))
            self.assertFalse(
                Path(invoice.receipt.path).resolve().is_relative_to(
                    Path(settings.MEDIA_ROOT).resolve()
                )
            )
            self.assertContains(response, 'Télécharger le justificatif')
            download = self.client.get(
                reverse('supplier_invoice_receipt', args=[invoice.id]),
            )
            self.assertEqual(download.status_code, 200)
            self.assertEqual(download['Content-Type'], 'application/octet-stream')
            self.assertEqual(download['X-Content-Type-Options'], 'nosniff')
            downloaded_content = b''.join(download.streaming_content)
            download.close()
            self.assertEqual(downloaded_content, image_buffer.getvalue())

    def test_receipt_download_requires_authentication(self):
        image_buffer = BytesIO()
        Image.new('RGB', (1, 1), color='blue').save(image_buffer, format='PNG')

        with temporary_receipt_storage():
            invoice = PurchaseInvoice.objects.create(
                supplier=self.supplier,
                invoice_number='FAC-PRIVATE-RECEIPT',
                issue_date='2026-11-06',
                total=Decimal('2.50'),
                receipt=SimpleUploadedFile(
                    'receipt.png',
                    image_buffer.getvalue(),
                    content_type='image/png',
                ),
            )
            self.client.logout()

            response = self.client.get(
                reverse('supplier_invoice_receipt', args=[invoice.id]),
            )

        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response['Location'])

    def test_invalid_receipt_is_rejected_without_recording_purchase(self):
        receipt = SimpleUploadedFile(
            'ticket.png',
            b'not an image',
            content_type='image/png',
        )

        response = self.client.post(
            reverse('supplier_list'),
            {
                'action': 'record_purchase',
                'supplier_id': self.supplier.id,
                'invoice_number': 'TICKET-INVALID-RECEIPT',
                'issue_date': '2026-11-06',
                'payment_method': PurchaseInvoice.PAYMENT_CARD,
                'product_ids': [self.product.id],
                'quantities': ['1'],
                'unit_costs': ['2.50'],
                'receipt': receipt,
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(PurchaseInvoice.objects.filter(invoice_number='TICKET-INVALID-RECEIPT').exists())
        self.assertContains(response, 'Le justificatif doit être une image valide.')
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal('6'))

    def test_cash_purchase_is_subtracted_from_expected_cash(self):
        session = CashSession.objects.create(opened_by=self.user, opened_cash='50.00')

        response = self.client.post(
            reverse('supplier_list'),
            {
                'action': 'record_purchase',
                'supplier_id': self.supplier.id,
                'invoice_number': 'TICKET-CASH-001',
                'issue_date': '2026-11-05',
                'payment_method': PurchaseInvoice.PAYMENT_CASH,
                'product_ids': [self.product.id],
                'quantities': ['2'],
                'unit_costs': ['3.00'],
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        session.refresh_from_db()
        invoice = PurchaseInvoice.objects.get(invoice_number='TICKET-CASH-001')
        self.assertEqual(invoice.cash_session_id, session.id)
        self.assertEqual(session.expected_total, Decimal('44.00'))

    def test_cash_purchase_without_open_session_is_rejected_without_stock_change(self):
        self.client.post(
            reverse('supplier_list'),
            {
                'action': 'record_purchase',
                'supplier_id': self.supplier.id,
                'invoice_number': 'TICKET-NO-CASH-SESSION',
                'payment_method': PurchaseInvoice.PAYMENT_CASH,
                'product_ids': [self.product.id],
                'quantities': ['2'],
                'unit_costs': ['3.00'],
            },
            follow=True,
        )

        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal('6'))
        self.assertFalse(PurchaseInvoice.objects.filter(invoice_number='TICKET-NO-CASH-SESSION').exists())

    def test_duplicate_supermarket_ticket_does_not_apply_stock_twice(self):
        CashSession.objects.create(opened_by=self.user, opened_cash='0')
        payload = {
            'action': 'record_purchase',
            'supplier_id': self.supplier.id,
            'invoice_number': 'TICKET-UNIQUE-001',
            'issue_date': '2026-11-05',
            'payment_method': PurchaseInvoice.PAYMENT_CASH,
            'product_ids': [self.product.id],
            'quantities': ['1'],
            'unit_costs': ['2.00'],
        }
        self.client.post(reverse('supplier_list'), payload, follow=True)
        self.client.post(reverse('supplier_list'), payload, follow=True)

        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal('7'))
        self.assertEqual(PurchaseInvoice.objects.filter(invoice_number='TICKET-UNIQUE-001').count(), 1)

    def test_supermarket_purchase_with_invalid_date_is_rejected(self):
        response = self.client.post(
            reverse('supplier_list'),
            {
                'action': 'record_purchase',
                'supplier_id': self.supplier.id,
                'invoice_number': 'TICKET-INVALID-DATE',
                'issue_date': 'not-a-date',
                'payment_method': PurchaseInvoice.PAYMENT_CARD,
                'product_ids': [self.product.id],
                'quantities': ['2'],
                'unit_costs': ['3.00'],
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Saisissez une date d’achat valide.')
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal('6'))
        self.assertFalse(PurchaseInvoice.objects.filter(invoice_number='TICKET-INVALID-DATE').exists())
