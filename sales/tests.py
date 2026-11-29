from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import CustomUser
from members.models import Member, MemberContribution
from products.models import Category, Product
from sales.models import Sale


class SaleReceiptTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username='cashier-receipt',
            password='secret123',
            role=CustomUser.VOLUNTEER,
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
            member_number='M-REC',
            first_name='Aline',
            last_name='Martin',
        )
        MemberContribution.objects.create(
            member=self.member,
            valid_until=timezone.localdate() + timedelta(days=365),
        )

    def test_sale_receipt_page_displays_ticket_details(self):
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
        )

        sale = Sale.objects.get(cashier=self.user)
        response = self.client.get(reverse('sale_receipt', args=[sale.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, sale.sale_number)
        self.assertContains(response, self.product.name)
        self.assertContains(response, '9,00')


class SaleListTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(username='sales-list-cashier', password='secret123')
        self.client.force_login(self.user)

    def test_sale_list_searches_and_filters_status_and_payment(self):
        matching = Sale.objects.create(
            cashier=self.user,
            payment_method=Sale.PAYMENT_CASH,
            total=Decimal('12.00'),
            status=Sale.STATUS_VALIDATED,
        )
        Sale.objects.create(
            cashier=self.user,
            payment_method=Sale.PAYMENT_CARD,
            total=Decimal('20.00'),
            status=Sale.STATUS_VALIDATED,
        )
        Sale.objects.create(
            cashier=self.user,
            payment_method=Sale.PAYMENT_CASH,
            total=Decimal('5.00'),
            status=Sale.STATUS_CANCELLED,
        )

        response = self.client.get(
            reverse('sale_list'),
            {
                'q': matching.sale_number,
                'status': Sale.STATUS_VALIDATED,
                'payment_method': Sale.PAYMENT_CASH,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['sales']), [matching])

    def test_sale_list_paginates_all_sales(self):
        Sale.objects.bulk_create([
            Sale(
                cashier=self.user,
                sale_number=f'VTE-PAGE-{index:03d}',
                payment_method=Sale.PAYMENT_CASH,
                total=Decimal('1.00'),
            )
            for index in range(27)
        ])

        first_page = self.client.get(reverse('sale_list'))
        second_page = self.client.get(reverse('sale_list'), {'page': '2'})

        self.assertEqual(first_page.context['page_obj'].paginator.count, 27)
        self.assertEqual(len(first_page.context['sales']), 25)
        self.assertEqual(second_page.context['page_obj'].number, 2)
        self.assertEqual(len(second_page.context['sales']), 2)

    def test_sale_list_requires_login(self):
        self.client.logout()

        response = self.client.get(reverse('sale_list'))

        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response['Location'])
