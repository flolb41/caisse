from django.db import models


class Category(models.Model):
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(unique=True)

    class Meta:
        verbose_name = 'catégorie'
        verbose_name_plural = 'catégories'

    def __str__(self):
        return self.name


class Product(models.Model):
    UNIT_CHOICES = [
        ('unite', 'Unité'),
        ('litre', 'Litre'),
        ('kg', 'Kilogramme'),
        ('bouteille', 'Bouteille'),
    ]

    category = models.ForeignKey('Category', on_delete=models.PROTECT, related_name='products')
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True, default='')
    size_or_content = models.CharField(max_length=80, blank=True, default='')
    selling_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    purchase_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    unit = models.CharField(max_length=20, choices=UNIT_CHOICES, default='unite')
    stock_quantity = models.DecimalField(max_digits=10, decimal_places=3, default=0)
    alert_threshold = models.DecimalField(max_digits=10, decimal_places=3, default=0)
    barcode = models.CharField(max_length=50, blank=True, default='')
    photo = models.ImageField(upload_to='products/', blank=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name
