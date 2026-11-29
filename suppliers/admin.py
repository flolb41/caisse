from django.contrib import admin
from django.utils.html import format_html
from django.urls import reverse

from .models import PurchaseInvoice, PurchaseInvoiceItem, Supplier

admin.site.register(Supplier)


@admin.register(PurchaseInvoice)
class PurchaseInvoiceAdmin(admin.ModelAdmin):
    exclude = ('receipt',)
    readonly_fields = ('receipt_download',)

    @admin.display(description='Justificatif')
    def receipt_download(self, obj):
        if not obj or not obj.receipt:
            return '—'
        return format_html(
            '<a href="{}">Télécharger le justificatif</a>',
            reverse('supplier_invoice_receipt', args=[obj.pk]),
        )


admin.site.register(PurchaseInvoiceItem)
