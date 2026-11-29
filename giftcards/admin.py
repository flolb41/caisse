from django.contrib import admin

from .models import GiftCard, GiftCardTransaction


@admin.register(GiftCard)
class GiftCardAdmin(admin.ModelAdmin):
    list_display = ['code', 'initial_amount', 'current_balance', 'status', 'sold_at', 'sold_by', 'expires_at']
    list_filter = ['status', 'sold_at', 'expires_at']
    search_fields = ['code']
    readonly_fields = ['code', 'created_at', 'transactions_count']
    date_hierarchy = 'created_at'

    def transactions_count(self, obj):
        return obj.transactions.count()
    transactions_count.short_description = 'Nb transactions'


@admin.register(GiftCardTransaction)
class GiftCardTransactionAdmin(admin.ModelAdmin):
    list_display = ['gift_card', 'amount', 'transaction_type', 'sale', 'performed_by', 'created_at']
    list_filter = ['transaction_type', 'created_at']
    search_fields = ['gift_card__code', 'notes']
    readonly_fields = ['created_at']
    date_hierarchy = 'created_at'