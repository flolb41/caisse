from decimal import Decimal

from django.db import models
from django.utils import timezone


class CashSession(models.Model):
    STATUS_OPEN = 'open'
    STATUS_CLOSED = 'closed'

    STATUS_CHOICES = [
        (STATUS_OPEN, 'Ouverte'),
        (STATUS_CLOSED, 'Clôturée'),
    ]

    opened_by = models.ForeignKey('accounts.CustomUser', on_delete=models.PROTECT, related_name='opened_sessions')
    opened_at = models.DateTimeField(auto_now_add=True)
    opened_cash = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES, default=STATUS_OPEN)
    expected_total = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    actual_total = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    difference = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    closed_by = models.ForeignKey('accounts.CustomUser', null=True, blank=True, on_delete=models.SET_NULL, related_name='closed_sessions')
    closed_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, default='')

    class Meta:
        ordering = ['-opened_at']

    def recalculate_expected_total(self):
        from sales.models import Sale
        from members.models import MemberPayment
        from suppliers.models import PurchaseInvoice

        cash_sales_total = self.sales.filter(status=Sale.STATUS_VALIDATED, payment_method=Sale.PAYMENT_CASH).aggregate(total=models.Sum('total'))['total'] or Decimal('0.00')
        cash_member_payments = self.member_payments.filter(
            payment_method=MemberPayment.PAYMENT_CASH,
        ).aggregate(total=models.Sum('amount'))['total'] or Decimal('0.00')
        cash_supplier_payments = self.supplier_cash_payments.filter(
            status=PurchaseInvoice.STATUS_PAID,
            payment_method=PurchaseInvoice.PAYMENT_CASH,
        ).aggregate(total=models.Sum('total'))['total'] or Decimal('0.00')
        self.expected_total = (
            self.opened_cash + cash_sales_total + cash_member_payments - cash_supplier_payments
        )
        return self.expected_total

    def close_session(self, closed_by_user, actual_cash, notes=''):
        if self.status == self.STATUS_CLOSED:
            return False

        self.actual_total = Decimal(str(actual_cash or '0'))
        self.difference = self.actual_total - self.recalculate_expected_total()
        self.status = self.STATUS_CLOSED
        self.closed_by = closed_by_user
        self.closed_at = timezone.now()
        self.notes = notes or self.notes
        self.save(update_fields=['expected_total', 'actual_total', 'difference', 'status', 'closed_by', 'closed_at', 'notes'])
        return True

    def __str__(self):
        return f'Session du {self.opened_at:%d/%m/%Y}'
