from django.db import models

from .storage import private_receipt_storage


class Supplier(models.Model):
    name = models.CharField(max_length=150)
    address = models.TextField(blank=True, default='')
    phone = models.CharField(max_length=30, blank=True, default='')
    email = models.EmailField(blank=True, default='')
    notes = models.TextField(blank=True, default='')

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class PurchaseInvoice(models.Model):
    STATUS_OPEN = 'open'
    STATUS_PAID = 'paid'
    STATUS_LATE = 'late'

    STATUS_CHOICES = [
        (STATUS_OPEN, 'Ouverte'),
        (STATUS_PAID, 'Payée'),
        (STATUS_LATE, 'En retard'),
    ]

    PAYMENT_CASH = 'cash'
    PAYMENT_CARD = 'card'
    PAYMENT_TRANSFER = 'transfer'
    PAYMENT_CHEQUE = 'cheque'
    PAYMENT_METHOD_CHOICES = [
        (PAYMENT_CASH, 'Espèces'),
        (PAYMENT_CARD, 'Carte bancaire'),
        (PAYMENT_TRANSFER, 'Virement'),
        (PAYMENT_CHEQUE, 'Chèque'),
    ]

    supplier = models.ForeignKey('Supplier', on_delete=models.PROTECT, related_name='invoices')
    invoice_number = models.CharField(max_length=60)
    issue_date = models.DateField()
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    vat = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_OPEN)
    paid_date = models.DateField(null=True, blank=True)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD_CHOICES, blank=True, default='')
    payment_reference = models.CharField(max_length=120, blank=True, default='')
    paid_by = models.ForeignKey(
        'accounts.CustomUser',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='paid_supplier_invoices',
    )
    cash_session = models.ForeignKey(
        'register.CashSession',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='supplier_cash_payments',
    )
    attachment = models.CharField(max_length=255, blank=True, default='')
    receipt = models.ImageField(
        upload_to='supplier_receipts/',
        storage=private_receipt_storage,
        blank=True,
    )

    class Meta:
        ordering = ['-issue_date']

    def __str__(self):
        return self.invoice_number


class PurchaseInvoiceItem(models.Model):
    invoice = models.ForeignKey(
        PurchaseInvoice,
        on_delete=models.CASCADE,
        related_name='items',
    )
    product = models.ForeignKey(
        'products.Product',
        on_delete=models.PROTECT,
        related_name='purchase_items',
    )
    quantity = models.DecimalField(max_digits=10, decimal_places=3)
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2)
    line_total = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return f'{self.product.name} x {self.quantity}'
