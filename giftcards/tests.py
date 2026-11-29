from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import CustomUser
from giftcards.models import GiftCard, GiftCardTransaction
from products.models import Category, Product
from sales.models import Sale


class GiftCardModelTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username='cashier-gc',
            password='secret123',
            role=CustomUser.VOLUNTEER,
        )

    def test_gift_card_creation(self):
        gc = GiftCard.objects.create(
            initial_amount=Decimal('50.00'),
            current_balance=Decimal('50.00'),
            sold_by=self.user,
        )
        self.assertIsNotNone(gc.code)
        self.assertEqual(len(gc.code), 19)
        self.assertEqual(gc.status, GiftCard.STATUS_ACTIVE)
        self.assertEqual(str(gc), f'{gc.code} — 50.00 € / 50.00 €')

    def test_gift_card_code_format(self):
        gc = GiftCard.objects.create(
            initial_amount=Decimal('25.00'),
            current_balance=Decimal('25.00'),
            sold_by=self.user,
        )
        parts = gc.code.split('-')
        self.assertEqual(len(parts), 4)
        for part in parts:
            self.assertEqual(len(part), 4)

    def test_gift_card_redemption(self):
        gc = GiftCard.objects.create(
            initial_amount=Decimal('50.00'),
            current_balance=Decimal('50.00'),
            sold_by=self.user,
        )
        sale = Sale.objects.create(
            cashier=self.user,
            payment_method=Sale.PAYMENT_CASH,
            total=Decimal('20.00'),
            amount_received=Decimal('20.00'),
        )
        gc.redeem(Decimal('20.00'), sale, self.user)
        gc.refresh_from_db()
        self.assertEqual(gc.current_balance, Decimal('30.00'))
        self.assertEqual(gc.status, GiftCard.STATUS_ACTIVE)

    def test_gift_card_full_redemption(self):
        gc = GiftCard.objects.create(
            initial_amount=Decimal('50.00'),
            current_balance=Decimal('50.00'),
            sold_by=self.user,
        )
        sale = Sale.objects.create(
            cashier=self.user,
            payment_method=Sale.PAYMENT_CASH,
            total=Decimal('50.00'),
            amount_received=Decimal('50.00'),
        )
        gc.redeem(Decimal('50.00'), sale, self.user)
        gc.refresh_from_db()
        self.assertEqual(gc.current_balance, Decimal('0'))
        self.assertEqual(gc.status, GiftCard.STATUS_REDEEMED)

    def test_gift_card_insufficient_balance(self):
        gc = GiftCard.objects.create(
            initial_amount=Decimal('10.00'),
            current_balance=Decimal('10.00'),
            sold_by=self.user,
        )
        sale = Sale.objects.create(
            cashier=self.user,
            payment_method=Sale.PAYMENT_CASH,
            total=Decimal('20.00'),
            amount_received=Decimal('20.00'),
        )
        with self.assertRaises(ValueError):
            gc.redeem(Decimal('20.00'), sale, self.user)

    def test_gift_card_transaction_creation(self):
        gc = GiftCard.objects.create(
            initial_amount=Decimal('50.00'),
            current_balance=Decimal('50.00'),
            sold_by=self.user,
        )
        sale = Sale.objects.create(
            cashier=self.user,
            payment_method=Sale.PAYMENT_CASH,
            total=Decimal('20.00'),
            amount_received=Decimal('20.00'),
        )
        gc.redeem(Decimal('20.00'), sale, self.user)
        self.assertEqual(gc.transactions.count(), 1)
        tx = gc.transactions.first()
        self.assertEqual(tx.transaction_type, GiftCardTransaction.TYPE_REDEMPTION)
        self.assertEqual(tx.amount, Decimal('20.00'))

    def test_gift_card_expiry(self):
        gc = GiftCard.objects.create(
            initial_amount=Decimal('50.00'),
            current_balance=Decimal('50.00'),
            sold_by=self.user,
            expires_at=timezone.now() - timedelta(days=1),
        )
        self.assertEqual(gc.status, GiftCard.STATUS_ACTIVE)
        sale = Sale.objects.create(
            cashier=self.user,
            payment_method=Sale.PAYMENT_CASH,
            total=Decimal('10.00'),
            amount_received=Decimal('10.00'),
        )
        with self.assertRaises(ValueError):
            gc.redeem(Decimal('10.00'), sale, self.user)
        gc.refresh_from_db()
        self.assertEqual(gc.status, GiftCard.STATUS_EXPIRED)


class GiftCardSaleTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username='cashier-gc-sale',
            password='secret123',
            role=CustomUser.VOLUNTEER,
        )
        self.client.force_login(self.user)
        self.client.post(reverse('pos_home'), {'action': 'open_session', 'opening_cash': '100.00'})
        self.category = Category.objects.create(name='Bières', slug='bieres')
        self.product = Product.objects.create(
            category=self.category,
            name='Bière Blonde',
            selling_price=Decimal('5.00'),
            purchase_price=Decimal('2.20'),
            stock_quantity=Decimal('10'),
            alert_threshold=Decimal('2'),
            unit='bouteille',
        )
        session = self.client.session
        session['pos_cart'] = {str(self.product.id): '1'}
        session.save()

    def test_sell_gift_card(self):
        response = self.client.post(
            reverse('pos_home'),
            {
                'action': 'add_gift_card',
                'amount': '50.00',
            },
        )
        self.assertEqual(response.status_code, 302)
        session = self.client.session
        cart = session.get('pos_cart', {})
        self.assertIn('gift_card_50.00', cart)

    def test_checkout_with_gift_card_sale(self):
        self.client.post(
            reverse('pos_home'),
            {
                'action': 'add_gift_card',
                'amount': '50.00',
            },
        )
        session = self.client.session
        cart = session.get('pos_cart', {})
        self.assertIn('gift_card_50.00', cart)

        response = self.client.post(
            reverse('pos_home'),
            {
                'action': 'checkout',
                'customer_type': 'visitor',
                'visitor_first_name': 'Jean',
                'visitor_last_name': 'Dupont',
                'payment_method': Sale.PAYMENT_CASH,
                'amount_received': '56.00',
            },
        )
        self.assertEqual(response.status_code, 302)
        sale = Sale.objects.get(cashier=self.user)
        self.assertEqual(sale.total, Decimal('56.00'))
        self.assertEqual(GiftCard.objects.count(), 1)
        gc = GiftCard.objects.first()
        self.assertEqual(gc.initial_amount, Decimal('50.00'))
        self.assertEqual(gc.current_balance, Decimal('50.00'))

    def test_pay_with_gift_card_full(self):
        gc = GiftCard.objects.create(
            initial_amount=Decimal('100.00'),
            current_balance=Decimal('100.00'),
            sold_by=self.user,
        )

        self.client.post(
            reverse('pos_home'),
            {
                'action': 'checkout',
                'customer_type': 'visitor',
                'visitor_first_name': 'Jean',
                'visitor_last_name': 'Dupont',
                'payment_method': Sale.PAYMENT_GIFT_CARD,
                'gift_card_code': gc.code,
                'gift_card_amount': '6.00',
                'amount_received': '6.00',
            },
        )
        gc.refresh_from_db()
        self.assertEqual(gc.current_balance, Decimal('94.00'))
        self.assertEqual(gc.status, GiftCard.STATUS_ACTIVE)
        sale = Sale.objects.get(cashier=self.user)
        self.assertEqual(sale.payment_method, Sale.PAYMENT_GIFT_CARD)

    def test_pay_with_gift_card_insufficient(self):
        gc = GiftCard.objects.create(
            initial_amount=Decimal('10.00'),
            current_balance=Decimal('10.00'),
            sold_by=self.user,
        )

        response = self.client.post(
            reverse('pos_home'),
            {
                'action': 'checkout',
                'customer_type': 'visitor',
                'visitor_first_name': 'Jean',
                'visitor_last_name': 'Dupont',
                'payment_method': Sale.PAYMENT_GIFT_CARD,
                'gift_card_code': gc.code,
                'gift_card_amount': '15.00',
                'amount_received': '15.00',
            },
        )
        self.assertEqual(response.status_code, 302)
        gc.refresh_from_db()
        self.assertEqual(gc.current_balance, Decimal('10.00'))

    def test_gift_card_cancellation_refund(self):
        gc = GiftCard.objects.create(
            initial_amount=Decimal('100.00'),
            current_balance=Decimal('100.00'),
            sold_by=self.user,
        )

        self.client.post(
            reverse('pos_home'),
            {
                'action': 'checkout',
                'customer_type': 'visitor',
                'visitor_first_name': 'Jean',
                'visitor_last_name': 'Dupont',
                'payment_method': Sale.PAYMENT_GIFT_CARD,
                'gift_card_code': gc.code,
                'gift_card_amount': '6.00',
                'amount_received': '6.00',
            },
        )
        gc.refresh_from_db()
        self.assertEqual(gc.current_balance, Decimal('94.00'))

        sale = Sale.objects.get(cashier=self.user)
        sale.cancel(self.user, 'Test cancellation')
        gc.refresh_from_db()
        self.assertEqual(gc.current_balance, Decimal('100.00'))
        self.assertEqual(gc.status, GiftCard.STATUS_ACTIVE)
