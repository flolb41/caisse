from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import CustomUser
from inventory.models import StockMovement
from members.models import Member, MemberContribution, MemberLedgerEntry, Visitor, VisitorVisit
from products.models import Category, Product
from register.models import CashSession
from sales.models import Sale


class PosFlowTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username='cashier',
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
            member_number='M-CASH',
            first_name='Alice',
            last_name='Martin',
            credit_limit=Decimal('50.00'),
        )
        MemberContribution.objects.create(
            member=self.member,
            amount=Decimal('10.00'),
            valid_until=timezone.localdate() + timedelta(days=365),
        )

    def test_pos_page_requires_login(self):
        response = self.client.get(reverse('pos_home'))
        self.assertEqual(response.status_code, 302)

    def test_pos_product_buttons_show_prices(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse('pos_home'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="product-price">4,50 €</span>')
        self.assertContains(response, 'name="action" value="open_session"')
        self.assertContains(response, 'Ouvrir la caisse')
        self.assertNotContains(response, 'Nouvelle vente')

    def test_cash_url_resolves_to_pos_page(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse('pos_home'))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'register/pos_home.html')
        self.assertContains(response, 'Session de caisse')

    def test_opening_cash_rejects_negative_or_invalid_amount(self):
        self.client.force_login(self.user)

        for invalid_amount in ('-1.00', 'NaN', '1.001', '100000000.00'):
            with self.subTest(amount=invalid_amount):
                response = self.client.post(
                    reverse('pos_home'),
                    {'action': 'open_session', 'opening_cash': invalid_amount},
                    follow=True,
                )

                self.assertEqual(response.status_code, 200)
                self.assertFalse(CashSession.objects.filter(opened_by=self.user).exists())
                self.assertContains(response, 'Le fond initial doit être positif ou nul')

    def test_closing_cash_rejects_invalid_amount_and_keeps_session_open(self):
        self.client.force_login(self.user)
        self.client.post(
            reverse('pos_home'),
            {'action': 'open_session', 'opening_cash': '20.00'},
        )
        session = CashSession.objects.get(opened_by=self.user)

        response = self.client.post(
            reverse('pos_home'),
            {'action': 'close_session', 'actual_cash': '-0.01'},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        session.refresh_from_db()
        self.assertEqual(session.status, CashSession.STATUS_OPEN)
        self.assertContains(response, 'L’encaisse réelle doit être positive ou nulle')

    def test_cash_checkout_rejects_invalid_received_amount(self):
        self.client.force_login(self.user)
        self.client.post(
            reverse('pos_home'),
            {'action': 'open_session', 'opening_cash': '20.00'},
        )

        for invalid_amount in ('NaN', '-0.01', '1.001', '1e-99999999'):
            with self.subTest(amount=invalid_amount):
                session_data = self.client.session
                session_data['pos_cart'] = {str(self.product.id): '1'}
                session_data.save()

                response = self.client.post(
                    reverse('pos_home'),
                    {
                        'action': 'checkout',
                        'customer_type': 'visitor',
                        'visitor_first_name': 'Jules',
                        'visitor_last_name': 'Moreau',
                        'payment_method': Sale.PAYMENT_CASH,
                        'amount_received': invalid_amount,
                    },
                    follow=True,
                )

                self.assertEqual(response.status_code, 200)
                self.assertFalse(Sale.objects.exists())
                self.assertFalse(Visitor.objects.exists())
                self.assertContains(response, 'Le montant reçu doit être positif ou nul')

    def test_pos_supports_fractional_product_quantities_and_rounds_money(self):
        self.client.force_login(self.user)
        self.product.unit = 'kg'
        self.product.save(update_fields=['unit'])
        self.client.post(
            reverse('pos_home'),
            {'action': 'open_session', 'opening_cash': '20.00'},
        )

        response = self.client.post(
            reverse('pos_home'),
            {
                'action': 'add_item',
                'product_id': self.product.id,
                'quantity': '0.125',
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)

        response = self.client.post(
            reverse('pos_home'),
            {
                'action': 'checkout',
                'customer_type': 'member',
                'member_id': self.member.id,
                'payment_method': Sale.PAYMENT_CASH,
                'amount_received': '1.56',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        sale = Sale.objects.get(cashier=self.user)
        item = sale.items.get(product=self.product)
        self.assertEqual(item.quantity, Decimal('0.125'))
        self.assertEqual(item.line_total, Decimal('0.56'))
        self.assertEqual(sale.total, Decimal('0.56'))
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal('9.875'))

    def test_checkout_creates_sale_and_updates_stock(self):
        self.client.force_login(self.user)
        self.client.post(reverse('pos_home'), {'action': 'open_session', 'opening_cash': '100.00'})
        session = CashSession.objects.get(opened_by=self.user, status=CashSession.STATUS_OPEN)

        session_data = self.client.session
        session_data['pos_cart'] = {str(self.product.id): '2'}
        session_data.save()

        response = self.client.post(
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

        self.assertEqual(response.status_code, 200)
        sale = Sale.objects.get(cashier=self.user)
        self.assertEqual(sale.total, Decimal('9.00'))
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal('8'))
        self.assertEqual(StockMovement.objects.filter(product=self.product, movement_type=StockMovement.MOVEMENT_SALE).count(), 1)
        self.assertTrue(CashSession.objects.filter(id=session.id, status=CashSession.STATUS_OPEN).exists())

    def test_cancel_sale_restores_stock_and_member_balance(self):
        self.client.force_login(self.user)
        self.client.post(reverse('pos_home'), {'action': 'open_session', 'opening_cash': '100.00'})

        member = Member.objects.create(
            member_number='M-001',
            first_name='Jean',
            last_name='Dupont',
            credit_limit=Decimal('50.00'),
            current_balance=Decimal('0.00'),
        )
        MemberContribution.objects.create(
            member=member,
            amount=Decimal('10.00'),
            valid_until=timezone.localdate() + timedelta(days=365),
        )

        session_data = self.client.session
        session_data['pos_cart'] = {str(self.product.id): '2'}
        session_data.save()

        self.client.post(
            reverse('pos_home'),
            {
                'action': 'checkout',
                'customer_type': 'member',
                'payment_method': Sale.PAYMENT_DEBT,
                'member_id': member.id,
            },
            follow=True,
        )

        sale = Sale.objects.get(member=member)
        self.assertEqual(sale.status, Sale.STATUS_VALIDATED)

        self.assertTrue(sale.cancel(self.user, 'Erreur de saisie'))
        self.assertFalse(sale.cancel(self.user, 'Nouvelle annulation'))

        self.product.refresh_from_db()
        member.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, Decimal('10'))
        self.assertEqual(member.current_balance, Decimal('0.00'))
        self.assertEqual(StockMovement.objects.filter(product=self.product, movement_type=StockMovement.MOVEMENT_RETURN).count(), 1)
        self.assertEqual(MemberLedgerEntry.objects.filter(member=member, entry_type=MemberLedgerEntry.TYPE_CREDIT).count(), 1)
        self.assertEqual(sale.status, Sale.STATUS_CANCELLED)
        sale.refresh_from_db()
        self.assertEqual(sale.cancel_reason, 'Erreur de saisie')

    def test_close_session_updates_expected_total_and_status(self):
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
        response = self.client.post(
            reverse('pos_home'),
            {'action': 'close_session', 'actual_cash': '109.00', 'notes': 'Caisse stable'},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        session.refresh_from_db()
        self.assertEqual(session.status, CashSession.STATUS_CLOSED)
        self.assertEqual(session.expected_total, Decimal('109.00'))
        self.assertEqual(session.actual_total, Decimal('109.00'))
        self.assertEqual(session.difference, Decimal('0.00'))
        self.assertEqual(session.closed_by, self.user)

    def test_non_member_entry_fee_is_charged_only_on_first_sale_of_day(self):
        self.client.force_login(self.user)
        self.client.post(reverse('pos_home'), {'action': 'open_session', 'opening_cash': '100.00'})

        for expected_fee, amount_received in (
            (Decimal('1.00'), '10.00'),
            (Decimal('0.00'), '9.00'),
        ):
            session_data = self.client.session
            session_data['pos_cart'] = {str(self.product.id): '2'}
            session_data.save()
            self.client.post(
                reverse('pos_home'),
                {
                    'action': 'checkout',
                    'customer_type': 'visitor',
                    'visitor_first_name': '  Camille ',
                    'visitor_last_name': ' Dupont ',
                    'payment_method': Sale.PAYMENT_CASH,
                    'amount_received': amount_received,
                },
                follow=True,
            )

        sales = list(Sale.objects.order_by('sale_date'))
        self.assertEqual([sale.entrance_fee for sale in sales], [Decimal('1.00'), Decimal('0.00')])
        self.assertEqual([sale.total for sale in sales], [Decimal('10.00'), Decimal('9.00')])
        self.assertEqual(sales[0].visitor_visit_id, sales[1].visitor_visit_id)
        self.assertEqual(Visitor.objects.count(), 1)
        self.assertEqual(VisitorVisit.objects.count(), 1)

    def test_unpaid_member_cotisation_is_charged_once_and_expires_after_one_year(self):
        member = Member.objects.create(
            member_number='M-DUES',
            first_name='Louise',
            last_name='Durand',
        )
        self.client.force_login(self.user)
        self.client.post(reverse('pos_home'), {'action': 'open_session', 'opening_cash': '100.00'})

        for expected_fee, amount_received in (
            (Decimal('10.00'), '19.00'),
            (Decimal('0.00'), '9.00'),
        ):
            session_data = self.client.session
            session_data['pos_cart'] = {str(self.product.id): '2'}
            session_data.save()
            self.client.post(
                reverse('pos_home'),
                {
                    'action': 'checkout',
                    'customer_type': 'member',
                    'member_id': member.id,
                    'payment_method': Sale.PAYMENT_CASH,
                    'amount_received': amount_received,
                },
                follow=True,
            )

        sales = list(Sale.objects.filter(member=member).order_by('sale_date'))
        self.assertEqual([sale.membership_fee for sale in sales], [Decimal('10.00'), Decimal('0.00')])
        self.assertEqual([sale.total for sale in sales], [Decimal('19.00'), Decimal('9.00')])
        self.assertEqual(MemberContribution.objects.filter(member=member, cancelled=False).count(), 1)
        self.assertTrue(member.contribution_valid_until())

    def test_cancelling_first_visitor_sale_allows_fee_on_replacement_sale(self):
        self.client.force_login(self.user)
        self.client.post(reverse('pos_home'), {'action': 'open_session', 'opening_cash': '100.00'})
        session_data = self.client.session
        session_data['pos_cart'] = {str(self.product.id): '1'}
        session_data.save()

        self.client.post(
            reverse('pos_home'),
            {
                'action': 'checkout',
                'customer_type': 'visitor',
                'visitor_first_name': 'Camille',
                'visitor_last_name': 'Dupont',
                'payment_method': Sale.PAYMENT_CASH,
                'amount_received': '5.50',
            },
            follow=True,
        )
        sale = Sale.objects.get()
        sale.cancel(self.user, 'Erreur de saisie')
        sale.visitor_visit.refresh_from_db()
        self.assertIsNone(sale.visitor_visit.entrance_sale)

        session_data = self.client.session
        session_data['pos_cart'] = {str(self.product.id): '1'}
        session_data.save()
        self.client.post(
            reverse('pos_home'),
            {
                'action': 'checkout',
                'customer_type': 'visitor',
                'visitor_first_name': 'Camille',
                'visitor_last_name': 'Dupont',
                'payment_method': Sale.PAYMENT_CASH,
                'amount_received': '5.50',
            },
            follow=True,
        )
        replacement_sale = Sale.objects.exclude(id=sale.id).get()
        self.assertEqual(replacement_sale.entrance_fee, Decimal('1.00'))

    def test_unpaid_member_cannot_charge_annual_contribution_to_debt(self):
        member = Member.objects.create(
            member_number='M-UNPAID',
            first_name='Noémie',
            last_name='Petit',
            credit_limit=Decimal('50.00'),
        )
        self.client.force_login(self.user)
        self.client.post(reverse('pos_home'), {'action': 'open_session', 'opening_cash': '100.00'})
        session_data = self.client.session
        session_data['pos_cart'] = {str(self.product.id): '1'}
        session_data.save()

        self.client.post(
            reverse('pos_home'),
            {
                'action': 'checkout',
                'customer_type': 'member',
                'member_id': member.id,
                'payment_method': Sale.PAYMENT_DEBT,
            },
            follow=True,
        )

        self.assertFalse(Sale.objects.filter(member=member).exists())
        self.assertEqual(member.contributions.count(), 0)

    def test_cancelling_cotisation_removes_membership_validity(self):
        member = Member.objects.create(
            member_number='M-CANCEL-DUES',
            first_name='Emma',
            last_name='Leroy',
        )
        self.client.force_login(self.user)
        self.client.post(reverse('pos_home'), {'action': 'open_session', 'opening_cash': '100.00'})
        session_data = self.client.session
        session_data['pos_cart'] = {str(self.product.id): '1'}
        session_data.save()

        self.client.post(
            reverse('pos_home'),
            {
                'action': 'checkout',
                'customer_type': 'member',
                'member_id': member.id,
                'payment_method': Sale.PAYMENT_CASH,
                'amount_received': '14.50',
            },
            follow=True,
        )
        sale = Sale.objects.get(member=member)
        self.assertIsNotNone(member.contribution_valid_until())

        sale.cancel(self.user, 'Cotisation enregistrée par erreur')

        self.assertIsNone(member.contribution_valid_until())
        self.assertTrue(member.contributions.get().cancelled)

    def test_insufficient_cash_does_not_persist_visitor_or_daily_visit(self):
        self.client.force_login(self.user)
        self.client.post(reverse('pos_home'), {'action': 'open_session', 'opening_cash': '100.00'})
        session_data = self.client.session
        session_data['pos_cart'] = {str(self.product.id): '1'}
        session_data.save()

        self.client.post(
            reverse('pos_home'),
            {
                'action': 'checkout',
                'customer_type': 'visitor',
                'visitor_first_name': 'Jules',
                'visitor_last_name': 'Moreau',
                'payment_method': Sale.PAYMENT_CASH,
                'amount_received': '4.50',
            },
            follow=True,
        )

        self.assertFalse(Visitor.objects.filter(first_name='Jules').exists())
        self.assertFalse(Sale.objects.exists())
