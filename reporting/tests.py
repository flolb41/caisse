from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import CustomUser
from members.models import Member, MemberContribution
from products.models import Category, Product
from register.models import CashSession
from sales.models import Sale
from suppliers.models import PurchaseInvoice, Supplier


class ReportingTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username='report-user',
            password='secret123',
            role=CustomUser.TREASURER,
        )
        self.category = Category.objects.create(name='Bières', slug='bieres')
        self.product = Product.objects.create(
            category=self.category,
            name='Bière Blonde',
            selling_price=Decimal('4.50'),
            purchase_price=Decimal('2.20'),
            stock_quantity=Decimal('10'),
            alert_threshold=Decimal('2'),
            unit='bouteille',
        )
        self.member = Member.objects.create(
            member_number='M-REPORT',
            first_name='Alex',
            last_name='Martin',
        )
        MemberContribution.objects.create(
            member=self.member,
            valid_until=timezone.localdate() + timedelta(days=365),
        )

    def test_report_overview_lists_session_summary_and_cash_totals(self):
        self.client.force_login(self.user)
        self.client.post(reverse('pos_home'), {'action': 'open_session', 'opening_cash': '100.00'})

        session_data = self.client.session
        session_data['pos_cart'] = {str(self.product.id): '2'}
        session_data.save()

        self.client.post(
            reverse('pos_home'),
            {
                'action': 'checkout',
                'customer_type': 'member',
                'member_id': self.member.id,
                'payment_method': Sale.PAYMENT_CASH,
                'amount_received': '9.00',
            },
            follow=True,
        )

        session = CashSession.objects.get(opened_by=self.user, status=CashSession.STATUS_OPEN)
        session.close_session(self.user, Decimal('109.00'), 'Caisse stable')

        response = self.client.get(reverse('report_overview'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Rapports')
        self.assertContains(response, '1')
        self.assertContains(response, '9,00')
        self.assertContains(response, '0,00')

    def test_report_overview_includes_daily_purchases_and_cash_supplier_payments(self):
        today = timezone.localdate()
        supplier = Supplier.objects.create(name='Supermarché')
        PurchaseInvoice.objects.create(
            supplier=supplier,
            invoice_number='TICKET-REPORT-CASH',
            issue_date=today,
            paid_date=today,
            subtotal=Decimal('12.50'),
            total=Decimal('12.50'),
            status=PurchaseInvoice.STATUS_PAID,
            payment_method=PurchaseInvoice.PAYMENT_CASH,
        )
        PurchaseInvoice.objects.create(
            supplier=supplier,
            invoice_number='FACTURE-REPORT-CARD',
            issue_date=today,
            paid_date=today,
            subtotal=Decimal('8.00'),
            total=Decimal('8.00'),
            status=PurchaseInvoice.STATUS_PAID,
            payment_method=PurchaseInvoice.PAYMENT_CARD,
        )

        self.client.force_login(self.user)
        response = self.client.get(reverse('report_overview'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['purchases_count'], 2)
        self.assertEqual(response.context['purchases_total'], Decimal('20.50'))
        self.assertEqual(response.context['cash_supplier_payments'], Decimal('12.50'))
        self.assertContains(response, 'Achats enregistrés')
        self.assertContains(response, 'Achats payés en espèces')

    def test_report_overview_excludes_cancelled_sales_from_daily_totals(self):
        sale = Sale.objects.create(
            cashier=self.user,
            sale_date=timezone.now(),
            payment_method=Sale.PAYMENT_CASH,
            total=Decimal('9.00'),
            status=Sale.STATUS_CANCELLED,
        )

        self.client.force_login(self.user)
        response = self.client.get(reverse('report_overview'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['sales_count'], 0)
        self.assertEqual(response.context['cash_total'], Decimal('0.00'))
