from django.contrib.auth.decorators import login_required
from django.db.models import F, Sum
from django.shortcuts import render
from django.utils import timezone

from accounts.permissions import FINANCE_ROLES, has_role
from products.models import Product
from sales.models import Sale
from suppliers.models import PurchaseInvoice


@login_required
def dashboard(request):
    today = timezone.localdate()
    sales = Sale.objects.filter(
        sale_date__date=today,
        status=Sale.STATUS_VALIDATED,
    )

    can_view_finances = has_role(request.user, FINANCE_ROLES)
    if can_view_finances:
        total_revenue = sales.aggregate(total=Sum('total'))['total'] or 0
        sales_count = sales.count()
        cash_total = sales.filter(payment_method=Sale.PAYMENT_CASH).aggregate(total=Sum('total'))['total'] or 0
        card_total = sales.filter(payment_method=Sale.PAYMENT_CARD).aggregate(total=Sum('total'))['total'] or 0
        unpaid_invoices = PurchaseInvoice.objects.exclude(status=PurchaseInvoice.STATUS_PAID)
        unpaid_invoices_count = unpaid_invoices.count()
        unpaid_invoices_total = unpaid_invoices.aggregate(total=Sum('total'))['total'] or 0
        late_invoices_count = unpaid_invoices.filter(status=PurchaseInvoice.STATUS_LATE).count()
        recent_sales = sales.select_related('cashier').order_by('-sale_date')[:8]
    else:
        total_revenue = sales_count = cash_total = card_total = 0
        unpaid_invoices_count = unpaid_invoices_total = late_invoices_count = 0
        recent_sales = Sale.objects.none()

    low_stock = Product.objects.filter(active=True).filter(stock_quantity__lte=F('alert_threshold')).order_by('name')[:8]

    best_sellers = sales.filter(items__product_id__isnull=False).values('items__product_id').annotate(
        total_quantity=Sum('items__quantity')
    ).order_by('-total_quantity', 'items__product_id')[:5]

    product_quantities = {}
    for row in best_sellers:
        product_quantities[row['items__product_id']] = row['total_quantity']

    popular_products = []
    products_by_id = Product.objects.in_bulk(product_quantities)
    for product_id, total_quantity in product_quantities.items():
        product = products_by_id.get(product_id)
        if product:
            popular_products.append({
                'name': product.name,
                'total_quantity': total_quantity,
            })

    return render(
        request,
        'core/dashboard.html',
        {
            'total_revenue': total_revenue,
            'sales_count': sales_count,
            'cash_total': cash_total,
            'card_total': card_total,
            'unpaid_invoices_count': unpaid_invoices_count,
            'unpaid_invoices_total': unpaid_invoices_total,
            'late_invoices_count': late_invoices_count,
            'low_stock': low_stock,
            'best_sellers': popular_products,
            'recent_sales': recent_sales,
            'can_view_finances': can_view_finances,
        },
    )
