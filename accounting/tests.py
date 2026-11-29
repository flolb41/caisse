from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import CustomUser
from accounting.models import FinancialEntry
from suppliers.models import PurchaseInvoice, Supplier


class FinancialOverviewTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username='treasurer',
            password='secret123',
            role=CustomUser.TREASURER,
        )
        self.client.force_login(self.user)

    def test_financial_overview_filters_period_and_shows_totals(self):
        FinancialEntry.objects.create(
            entry_date=date(2026, 11, 2),
            category=FinancialEntry.CATEGORY_REVENUE,
            amount=Decimal('120.00'),
            description='Don',
        )
        FinancialEntry.objects.create(
            entry_date=date(2026, 11, 3),
            category=FinancialEntry.CATEGORY_EXPENSE,
            amount=Decimal('35.50'),
            description='Petit matériel',
        )
        FinancialEntry.objects.create(
            entry_date=date(2026, 10, 31),
            category=FinancialEntry.CATEGORY_REVENUE,
            amount=Decimal('40.00'),
            description='Hors période',
        )

        response = self.client.get(
            reverse('financial_overview'),
            {'start': '2026-11-01', 'end': '2026-11-30'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['revenue'], Decimal('120.00'))
        self.assertEqual(response.context['expense'], Decimal('35.50'))
        self.assertEqual(response.context['balance'], Decimal('84.50'))
        self.assertContains(response, 'Don')
        self.assertNotContains(response, 'Hors période')

    def test_manual_entry_is_validated_and_saved(self):
        response = self.client.post(
            reverse('financial_overview'),
            {
                'entry_date': '2026-11-04',
                'category': FinancialEntry.CATEGORY_EXPENSE,
                'description': 'Achat décoration',
                'amount': '24.90',
                'source': 'Ticket 123',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        entry = FinancialEntry.objects.get(description='Achat décoration')
        self.assertEqual(entry.amount, Decimal('24.90'))
        self.assertEqual(entry.category, FinancialEntry.CATEGORY_EXPENSE)

    def test_zero_amount_is_rejected(self):
        response = self.client.post(
            reverse('financial_overview'),
            {
                'entry_date': '2026-11-04',
                'category': FinancialEntry.CATEGORY_REVENUE,
                'description': 'Montant nul',
                'amount': '0',
                'source': '',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(FinancialEntry.objects.exists())
        self.assertContains(response, 'supérieur à zéro')

    def test_csv_export_contains_filtered_entries_and_sanitizes_formulas(self):
        FinancialEntry.objects.create(
            entry_date=date(2026, 11, 4),
            category=FinancialEntry.CATEGORY_REVENUE,
            amount=Decimal('12.50'),
            description='=HYPERLINK("https://example.test")',
            source='Caisse',
        )
        FinancialEntry.objects.create(
            entry_date=date(2026, 10, 31),
            category=FinancialEntry.CATEGORY_REVENUE,
            amount=Decimal('99.00'),
            description='Ancienne ligne',
        )

        response = self.client.get(
            reverse('financial_overview'),
            {'start': '2026-11-01', 'end': '2026-11-30', 'export': 'csv'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'text/csv; charset=utf-8')
        self.assertIn("'=HYPERLINK", response.content.decode('utf-8-sig'))
        self.assertNotIn('Ancienne ligne', response.content.decode('utf-8-sig'))

    def test_supplier_invoices_are_included_in_expenses_and_period_listing(self):
        supplier = Supplier.objects.create(name='Super Marché')
        PurchaseInvoice.objects.create(
            supplier=supplier,
            invoice_number='TICKET-ACCOUNTING-001',
            issue_date=date(2026, 11, 5),
            subtotal=Decimal('18.00'),
            total=Decimal('18.00'),
            status=PurchaseInvoice.STATUS_PAID,
        )
        PurchaseInvoice.objects.create(
            supplier=supplier,
            invoice_number='TICKET-OUTSIDE-PERIOD',
            issue_date=date(2026, 10, 31),
            total=Decimal('99.00'),
        )

        response = self.client.get(
            reverse('financial_overview'),
            {'start': '2026-11-01', 'end': '2026-11-30'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['expense'], Decimal('18.00'))
        self.assertContains(response, 'Achat fournisseur — Super Marché')
        self.assertContains(response, 'TICKET-ACCOUNTING-001')
        self.assertNotContains(response, 'TICKET-OUTSIDE-PERIOD')

    def test_supplier_invoice_is_included_in_csv_export(self):
        supplier = Supplier.objects.create(name='Épicerie')
        PurchaseInvoice.objects.create(
            supplier=supplier,
            invoice_number='TICKET-CSV-001',
            issue_date=date(2026, 11, 5),
            subtotal=Decimal('7.50'),
            total=Decimal('7.50'),
            status=PurchaseInvoice.STATUS_PAID,
        )

        response = self.client.get(
            reverse('financial_overview'),
            {'start': '2026-11-01', 'end': '2026-11-30', 'export': 'csv'},
        )

        self.assertEqual(response.status_code, 200)
        csv_content = response.content.decode('utf-8-sig')
        self.assertIn('TICKET-CSV-001', csv_content)
        self.assertIn('7,50', csv_content)

    def test_financial_overview_paginates_entries_and_preserves_period(self):
        FinancialEntry.objects.bulk_create([
            FinancialEntry(
                entry_date=date(2026, 11, 5),
                category=FinancialEntry.CATEGORY_EXPENSE,
                amount=Decimal('1.00'),
                description=f'Dépense {index:02d}',
            )
            for index in range(52)
        ])

        response = self.client.get(
            reverse('financial_overview'),
            {'start': '2026-11-01', 'end': '2026-11-30', 'page': '2'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['page_obj'].paginator.count, 52)
        self.assertEqual(response.context['page_obj'].number, 2)
        self.assertEqual(len(response.context['entries']), 2)
        self.assertContains(response, 'start=2026-11-01')

        csv_response = self.client.get(
            reverse('financial_overview'),
            {'start': '2026-11-01', 'end': '2026-11-30', 'export': 'csv'},
        )
        self.assertEqual(csv_response.status_code, 200)
        self.assertEqual(csv_response.content.decode('utf-8-sig').count('Dépense '), 52)

    def test_invalid_or_reversed_period_shows_message_and_uses_current_month(self):
        today = timezone.localdate()
        month_start = today.replace(day=1)
        response = self.client.get(
            reverse('financial_overview'),
            {'start': today.isoformat(), 'end': month_start.isoformat()},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['start_date'], month_start)
        self.assertEqual(response.context['end_date'], today)
        self.assertContains(response, 'La date de début doit précéder la date de fin.')

        invalid_response = self.client.get(
            reverse('financial_overview'),
            {'start': 'invalid', 'end': today.isoformat()},
        )
        self.assertEqual(invalid_response.status_code, 200)
        self.assertContains(invalid_response, 'La date de début est invalide.')
