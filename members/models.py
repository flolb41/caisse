from django.db import models
from django.utils import timezone


class Member(models.Model):
    member_number = models.CharField(max_length=30, unique=True)
    first_name = models.CharField(max_length=80)
    last_name = models.CharField(max_length=80)
    phone = models.CharField(max_length=30, blank=True, default='')
    email = models.EmailField(blank=True, default='')
    join_date = models.DateField(auto_now_add=True)
    end_date = models.DateField(null=True, blank=True)
    active = models.BooleanField(default=True)
    credit_limit = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    current_balance = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    class Meta:
        ordering = ['last_name', 'first_name']

    def __str__(self):
        return f'{self.first_name} {self.last_name}'

    def contribution_valid_until(self, on_date=None):
        on_date = on_date or timezone.localdate()
        return self.contributions.filter(
            cancelled=False,
            valid_until__gte=on_date,
        ).order_by('-valid_until').values_list('valid_until', flat=True).first()


class Visitor(models.Model):
    first_name = models.CharField(max_length=80)
    last_name = models.CharField(max_length=80)
    name_key = models.CharField(max_length=161, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['last_name', 'first_name']

    def save(self, *args, **kwargs):
        self.first_name = ' '.join(self.first_name.split())
        self.last_name = ' '.join(self.last_name.split())
        self.name_key = f'{self.first_name} {self.last_name}'.casefold()
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.first_name} {self.last_name}'


class VisitorVisit(models.Model):
    visitor = models.ForeignKey(Visitor, on_delete=models.PROTECT, related_name='visits')
    visit_date = models.DateField(default=timezone.localdate)
    entrance_sale = models.ForeignKey(
        'sales.Sale',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='visitor_entrance_visits',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-visit_date', '-created_at']
        constraints = [
            models.UniqueConstraint(fields=['visitor', 'visit_date'], name='unique_visitor_daily_visit'),
        ]

    def __str__(self):
        return f'{self.visitor} - {self.visit_date:%d/%m/%Y}'


class MemberContribution(models.Model):
    member = models.ForeignKey(Member, on_delete=models.PROTECT, related_name='contributions')
    sale = models.OneToOneField(
        'sales.Sale',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='membership_contribution',
    )
    amount = models.DecimalField(max_digits=7, decimal_places=2, default=10)
    paid_at = models.DateTimeField(auto_now_add=True)
    valid_until = models.DateField()
    cancelled = models.BooleanField(default=False)

    class Meta:
        ordering = ['-paid_at']

    def __str__(self):
        return f'Cotisation de {self.member} jusqu’au {self.valid_until:%d/%m/%Y}'


class MemberPayment(models.Model):
    PAYMENT_CASH = 'cash'
    PAYMENT_CARD = 'card'
    PAYMENT_CHOICES = [
        (PAYMENT_CASH, 'Espèces'),
        (PAYMENT_CARD, 'Carte bancaire'),
    ]

    member = models.ForeignKey(Member, on_delete=models.PROTECT, related_name='payments')
    session = models.ForeignKey(
        'register.CashSession',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='member_payments',
    )
    performed_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        related_name='member_payments',
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    payment_method = models.CharField(max_length=10, choices=PAYMENT_CHOICES)
    notes = models.CharField(max_length=200, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Règlement de {self.member} - {self.amount} €'


class MemberLedgerEntry(models.Model):
    TYPE_DEBIT = 'debit'
    TYPE_CREDIT = 'credit'
    TYPE_PAYMENT = 'payment'

    ENTRY_TYPES = [
        (TYPE_DEBIT, 'Débit'),
        (TYPE_CREDIT, 'Crédit'),
        (TYPE_PAYMENT, 'Règlement'),
    ]

    member = models.ForeignKey('Member', on_delete=models.CASCADE, related_name='ledger_entries')
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    entry_type = models.CharField(max_length=20, choices=ENTRY_TYPES, default=TYPE_DEBIT)
    description = models.CharField(max_length=200, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    performed_by = models.ForeignKey('accounts.CustomUser', on_delete=models.PROTECT, related_name='member_entries', null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.member} - {self.amount} €'
