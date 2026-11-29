from datetime import datetime
from decimal import Decimal

from django.db import models, transaction
from django.utils import timezone

from inventory.models import StockMovement
from members.models import Member, MemberLedgerEntry
from products.models import Product


class Sale(models.Model):
    PAYMENT_CASH = 'cash'
    PAYMENT_CARD = 'card'
    PAYMENT_DEBT = 'debt'
    PAYMENT_GIFT_CARD = 'gift_card'

    PAYMENT_CHOICES = [
        (PAYMENT_CASH, 'Espèces'),
        (PAYMENT_CARD, 'Carte bancaire'),
        (PAYMENT_DEBT, 'Ardoise'),
        (PAYMENT_GIFT_CARD, 'Carte cadeau'),
    ]

    STATUS_VALIDATED = 'validated'
    STATUS_CANCELLED = 'cancelled'

    STATUS_CHOICES = [
        (STATUS_VALIDATED, 'Validée'),
        (STATUS_CANCELLED, 'Annulée'),
    ]

    sale_number = models.CharField(max_length=30, unique=True, editable=False)
    session = models.ForeignKey('register.CashSession', on_delete=models.SET_NULL, null=True, blank=True, related_name='sales')
    cashier = models.ForeignKey('accounts.CustomUser', on_delete=models.PROTECT, related_name='sales')
    sale_date = models.DateTimeField(auto_now_add=True)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_CHOICES, default=PAYMENT_CASH)
    total = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    entrance_fee = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    membership_fee = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    amount_received = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    change = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_VALIDATED)
    member = models.ForeignKey('members.Member', null=True, blank=True, on_delete=models.SET_NULL, related_name='sales')
    visitor_visit = models.ForeignKey(
        'members.VisitorVisit',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='sales',
    )
    cancelled_by = models.ForeignKey('accounts.CustomUser', null=True, blank=True, on_delete=models.SET_NULL, related_name='cancelled_sales')
    cancel_reason = models.TextField(blank=True, default='')

    class Meta:
        ordering = ['-sale_date']

    def save(self, *args, **kwargs):
        if not self.sale_number:
            timestamp = timezone.now().strftime('%Y%m%d%H%M%S%f')
            self.sale_number = f'VTE-{timestamp}'
        super().save(*args, **kwargs)

    def cancel(self, user, reason=''):
        with transaction.atomic():
            sale = Sale.objects.select_for_update().get(pk=self.pk)
            if sale.status == self.STATUS_CANCELLED:
                return False

            member = None
            if sale.member_id:
                member = Member.objects.select_for_update().get(pk=sale.member_id)

            items = list(sale.items.order_by('product_id'))
            for item in items:
                if item.product_id:
                    product = Product.objects.select_for_update().get(pk=item.product_id)
                    product.stock_quantity += item.quantity
                    product.save(update_fields=['stock_quantity'])
                    StockMovement.objects.create(
                        product=product,
                        quantity=item.quantity,
                        movement_type=StockMovement.MOVEMENT_RETURN,
                        user=user,
                        notes=f'Annulation vente {sale.sale_number}',
                        reference=sale.sale_number,
                    )

            if sale.payment_method == self.PAYMENT_DEBT and member:
                member.current_balance -= sale.total
                member.save(update_fields=['current_balance'])
                MemberLedgerEntry.objects.create(
                    member=member,
                    amount=sale.total,
                    entry_type=MemberLedgerEntry.TYPE_CREDIT,
                    description=f'Annulation vente {sale.sale_number}',
                    performed_by=user,
                )

            contribution = getattr(sale, 'membership_contribution', None)
            if contribution and not contribution.cancelled:
                contribution.cancelled = True
                contribution.save(update_fields=['cancelled'])

            if sale.visitor_visit_id and sale.entrance_fee > 0:
                sale.visitor_visit.entrance_sale = None
                sale.visitor_visit.save(update_fields=['entrance_sale'])

            sale.status = self.STATUS_CANCELLED
            sale.cancelled_by = user
            sale.cancel_reason = reason
            sale.save(update_fields=['status', 'cancelled_by', 'cancel_reason'])

            from giftcards.models import GiftCard, GiftCardTransaction

            # Restore gift card balances for items sold and payments redeemed
            for item in sale.items.select_related('gift_card').all():
                if item.gift_card_id:
                    gift_card = item.gift_card
                    gift_card.current_balance += item.line_total
                    if gift_card.status == GiftCard.STATUS_REDEEMED:
                        gift_card.status = GiftCard.STATUS_ACTIVE
                    gift_card.save(update_fields=['current_balance', 'status'])
                    GiftCardTransaction.objects.create(
                        gift_card=gift_card,
                        amount=item.line_total,
                        transaction_type=GiftCardTransaction.TYPE_REFUND,
                        sale=sale,
                        performed_by=user,
                        notes=f'Annulation vente {sale.sale_number}',
                    )

            if sale.payment_method == Sale.PAYMENT_GIFT_CARD and sale.gift_card_transactions.exists():
                for tx in sale.gift_card_transactions.filter(transaction_type=GiftCardTransaction.TYPE_REDEMPTION):
                    gift_card = tx.gift_card
                    gift_card.current_balance += tx.amount
                    if gift_card.status == GiftCard.STATUS_REDEEMED:
                        gift_card.status = GiftCard.STATUS_ACTIVE
                    gift_card.save(update_fields=['current_balance', 'status'])
                    GiftCardTransaction.objects.create(
                        gift_card=gift_card,
                        amount=tx.amount,
                        transaction_type=GiftCardTransaction.TYPE_REFUND,
                        sale=sale,
                        performed_by=user,
                        notes=f'Annulation vente {sale.sale_number}',
                    )

            if sale.session_id:
                sale.session.refresh_from_db()
                sale.session.recalculate_expected_total()
                sale.session.save(update_fields=['expected_total'])

        self.status = sale.status
        self.cancelled_by = sale.cancelled_by
        self.cancel_reason = sale.cancel_reason
        return True

    def __str__(self):
        return self.sale_number


class SaleItem(models.Model):
    sale = models.ForeignKey('Sale', on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey('products.Product', on_delete=models.PROTECT, related_name='sale_items', null=True, blank=True)
    gift_card = models.ForeignKey('giftcards.GiftCard', on_delete=models.PROTECT, null=True, blank=True, related_name='sale_items')
    quantity = models.DecimalField(max_digits=10, decimal_places=3, default=1)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    line_total = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    def __str__(self):
        if self.gift_card_id:
            return f'Carte cadeau {self.gift_card.code} x {self.quantity}'
        return f'{self.product.name} x {self.quantity}'
