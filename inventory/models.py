from django.db import models


class StockMovement(models.Model):
    MOVEMENT_IN = 'in'
    MOVEMENT_OUT = 'out'
    MOVEMENT_SALE = 'sale'
    MOVEMENT_ADJUSTMENT = 'adjustment'
    MOVEMENT_LOSS = 'loss'
    MOVEMENT_RETURN = 'return'
    MOVEMENT_DELIVERY = 'delivery'

    MOVEMENT_CHOICES = [
        (MOVEMENT_IN, 'Entrée'),
        (MOVEMENT_OUT, 'Sortie'),
        (MOVEMENT_SALE, 'Vente'),
        (MOVEMENT_ADJUSTMENT, 'Ajustement'),
        (MOVEMENT_LOSS, 'Perte'),
        (MOVEMENT_RETURN, 'Retour'),
        (MOVEMENT_DELIVERY, 'Livraison'),
    ]

    product = models.ForeignKey('products.Product', on_delete=models.PROTECT, related_name='stock_movements')
    quantity = models.DecimalField(max_digits=10, decimal_places=3, default=0)
    movement_type = models.CharField(max_length=20, choices=MOVEMENT_CHOICES, default=MOVEMENT_IN)
    reference = models.CharField(max_length=120, blank=True, default='')
    user = models.ForeignKey('accounts.CustomUser', on_delete=models.PROTECT, related_name='stock_movements')
    notes = models.TextField(blank=True, default='')
    occurred_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-occurred_at']

    def __str__(self):
        return f'{self.product.name} - {self.quantity} ({self.movement_type})'
