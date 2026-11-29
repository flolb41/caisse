from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from accounts.permissions import FINANCE_ROLES, role_required
from .models import Sale


@login_required
def sale_list(request):
    sales = Sale.objects.select_related(
        'cashier',
        'member',
        'visitor_visit__visitor',
    ).all()
    query = (request.GET.get('q') or '').strip()
    status = request.GET.get('status', '')
    payment_method = request.GET.get('payment_method', '')
    if query:
        sales = sales.filter(
            Q(sale_number__icontains=query)
            | Q(cashier__username__icontains=query)
            | Q(member__first_name__icontains=query)
            | Q(member__last_name__icontains=query)
            | Q(visitor_visit__visitor__first_name__icontains=query)
            | Q(visitor_visit__visitor__last_name__icontains=query)
        )
    if status in dict(Sale.STATUS_CHOICES):
        sales = sales.filter(status=status)
    if payment_method in dict(Sale.PAYMENT_CHOICES):
        sales = sales.filter(payment_method=payment_method)

    sales = sales.order_by('-sale_date', '-id')
    paginator = Paginator(sales, 25)
    page_obj = paginator.get_page(request.GET.get('page'))
    filter_params = request.GET.copy()
    filter_params.pop('page', None)
    return render(
        request,
        'sales/sale_list.html',
        {
            'sales': page_obj,
            'page_obj': page_obj,
            'query': query,
            'status': status,
            'payment_method': payment_method,
            'status_choices': Sale.STATUS_CHOICES,
            'payment_choices': Sale.PAYMENT_CHOICES,
            'filter_query': filter_params.urlencode(),
        },
    )


@login_required
def sale_receipt(request, sale_id):
    sale = get_object_or_404(
        Sale.objects.select_related('cashier', 'session', 'member').prefetch_related('items__product'),
        id=sale_id,
    )
    items = sale.items.select_related('product').all()
    return render(request, 'sales/sale_receipt.html', {'sale': sale, 'items': items})


@role_required(FINANCE_ROLES)
def cancel_sale(request, sale_id):
    sale = get_object_or_404(Sale.objects.select_related('member', 'cashier', 'session'), id=sale_id)

    if request.method != 'POST':
        return redirect('sale_list')

    reason = (request.POST.get('cancel_reason') or '').strip()
    if not reason:
        messages.error(request, 'Renseignez une raison pour annuler la vente.')
        return redirect('sale_list')

    if sale.status == Sale.STATUS_CANCELLED:
        messages.info(request, f'La vente {sale.sale_number} est déjà annulée.')
        return redirect('sale_list')

    sale.cancel(request.user, reason)
    messages.success(request, f'Vente {sale.sale_number} annulée.')
    return redirect('sale_list')
