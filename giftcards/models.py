import uuid
from decimal import Decimal

from django.db import models
from django.utils import timezone

from accounts.models import CustomUser
from sales.models import Sale


class GiftCard(models.Model):
    STATUS_ACTIVE = 'active'
    STATUS_REDEEMED = 'redeemed'
    STATUS_EXPIRED = 'expired'

    STATUS_CHOICES = [
        (STATUS_ACTIVE, 'Active'),
        (STATUS_REDEEMED, 'Entièrement utilisée'),
        (STATUS_EXPIRED, 'Expirée'),
    ]

    code = models.CharField(max_length=20, unique=True, editable=False)
    initial_amount = models.DecimalField(max_digits=10, decimal_places=2)
    current_balance = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)
    sold_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    sold_by = models.ForeignKey(
        CustomUser,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='sold_gift_cards',
    )
    sale = models.ForeignKey(
        Sale,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='gift_cards',
    )

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'carte cadeau'
        verbose_name_plural = 'cartes cadeau'

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = self._generate_unique_code()
        if not self.pk and self.current_balance == 0 and self.initial_amount:
            self.current_balance = self.initial_amount
        super().save(*args, **kwargs)

    def _generate_unique_code(self):
        while True:
            code = uuid.uuid4().hex[:16].upper()
            formatted = '-'.join([code[i:i+4] for i in range(0, 16, 4)])
            if not GiftCard.objects.filter(code=formatted).exists():
                return formatted

    def redeem(self, amount, sale, user):
        if self.status != self.STATUS_ACTIVE:
            raise ValueError('Cette carte cadeau n\'est plus utilisable.')
        if self.expires_at and timezone.now() > self.expires_at:
            self.status = self.STATUS_EXPIRED
            self.save(update_fields=['status'])
            raise ValueError('Cette carte cadeau a expiré.')
        if amount > self.current_balance:
            raise ValueError(f'Solde insuffisant : {self.current_balance:.2f} € disponibles.')
        self.current_balance -= amount
        if self.current_balance == 0:
            self.status = self.STATUS_REDEEMED
        self.save(update_fields=['current_balance', 'status'])
        GiftCardTransaction.objects.create(
            gift_card=self,
            amount=amount,
            transaction_type=GiftCardTransaction.TYPE_REDEMPTION,
            sale=sale,
            performed_by=user,
        )

    def __str__(self):
        return f'{self.code} — {self.current_balance:.2f} € / {self.initial_amount:.2f} €'


class GiftCardTransaction(models.Model):
    TYPE_SALE = 'sale'
    TYPE_REDEMPTION = 'redemption'
    TYPE_REFUND = 'refund'

    TRANSACTION_TYPES = [
        (TYPE_SALE, 'Vente'),
        (TYPE_REDEMPTION, 'Utilisation'),
        (TYPE_REFUND, 'Remboursement'),
    ]

    gift_card = models.ForeignKey(GiftCard, on_delete=models.CASCADE, related_name='transactions')
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    transaction_type = models.CharField(max_length=20, choices=TRANSACTION_TYPES)
    sale = models.ForeignKey(
        Sale,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='gift_card_transactions',
    )
    performed_by = models.ForeignKey(
        CustomUser,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='gift_card_transactions',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    notes = models.TextField(blank=True, default='')

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'transaction carte cadeau'
        verbose_name_plural = 'transactions cartes cadeau'

    def __str__(self):
        return f'{self.gift_card.code} — {self.get_transaction_type_display()} {self.amount:.2f} €'