from django.db import models


class Event(models.Model):
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True, default='')
    start_date = models.DateTimeField()
    end_date = models.DateTimeField()
    responsible = models.CharField(max_length=120, blank=True, default='')
    ticket_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['start_date']

    def __str__(self):
        return self.name
