from django.db import models


class FinancialEntry(models.Model):
    CATEGORY_REVENUE = 'revenue'
    CATEGORY_EXPENSE = 'expense'

    CATEGORY_CHOICES = [
        (CATEGORY_REVENUE, 'Recette'),
        (CATEGORY_EXPENSE, 'Dépense'),
    ]

    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default=CATEGORY_REVENUE)
    entry_date = models.DateField()
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    description = models.CharField(max_length=200)
    source = models.CharField(max_length=80, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-entry_date']

    def __str__(self):
        return f'{self.description} - {self.amount} €'
