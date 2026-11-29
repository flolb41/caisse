from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F, Q
from django.shortcuts import get_object_or_404, redirect, render

from accounts.permissions import MANAGEMENT_ROLES, role_required_for_write
from products.models import Product

from .models import StockMovement


@role_required_for_write(MANAGEMENT_ROLES)
def stock_overview(request):
    if request.method == 'POST':
        action = request.POST.get('action', 'adjustment')
        if action not in ('adjustment', 'stocktake'):
            messages.error(request, 'Sélectionnez une opération de stock valide.')
            return redirect('stock_overview')

        product_id = request.POST.get('product_id')
        if not product_id:
            messages.error(request, 'Sélectionnez un produit.')
            return redirect('stock_overview')

        try:
            quantity = Decimal(request.POST.get('quantity', ''))
        except (InvalidOperation, TypeError, ValueError):
            messages.error(request, 'Saisissez une quantité valide.')
            return redirect('stock_overview')

        minimum_quantity = Decimal('0') if action == 'stocktake' else Decimal('0.001')
        if not quantity.is_finite() or quantity < minimum_quantity:
            if action == 'stocktake':
                messages.error(request, 'Le stock constaté ne peut pas être négatif.')
            else:
                messages.error(request, 'La quantité doit être supérieure à 0.')
            return redirect('stock_overview')

        if quantity > Decimal('9999999.999') or quantity != quantity.quantize(Decimal('0.001')):
            messages.error(request, 'La quantité doit respecter le format prévu (maximum trois décimales).')
            return redirect('stock_overview')

        direction = request.POST.get('direction', 'in')
        if action == 'adjustment' and direction not in ('in', 'out'):
            messages.error(request, 'Sélectionnez un type de mouvement valide.')
            return redirect('stock_overview')
        default_notes = 'Inventaire physique' if action == 'stocktake' else 'Ajustement manuel'
        notes = (request.POST.get('notes') or '').strip() or default_notes

        with transaction.atomic():
            product = get_object_or_404(Product.objects.select_for_update(), id=product_id)
            if action == 'stocktake':
                delta = quantity - product.stock_quantity
                product.stock_quantity = quantity
            else:
                if direction == 'out' and product.stock_quantity < quantity:
                    messages.error(request, f'Le stock de {product.name} est insuffisant pour cette sortie.')
                    return redirect('stock_overview')
                delta = quantity if direction == 'in' else -quantity
                product.stock_quantity = product.stock_quantity + delta

            if delta == 0:
                messages.success(request, f'Inventaire confirmé pour {product.name}, aucun écart constaté.')
                return redirect('stock_overview')

            product.save(update_fields=['stock_quantity'])

            StockMovement.objects.create(
                product=product,
                quantity=delta,
                movement_type=StockMovement.MOVEMENT_ADJUSTMENT,
                user=request.user,
                notes=notes,
                reference='stocktake' if action == 'stocktake' else 'manual_adjustment',
            )

        if action == 'stocktake':
            messages.success(request, f'Inventaire enregistré pour {product.name} : écart de {delta:+} {product.unit}.')
        else:
            messages.success(request, f'Stock mis à jour pour {product.name}.')
        return redirect('stock_overview')

    products = Product.objects.select_related('category').order_by('category__name', 'name')
    low_stock = products.filter(stock_quantity__lte=F('alert_threshold'))
    movement_query = (request.GET.get('q') or '').strip()
    movement_type = request.GET.get('movement_type', '')
    movements = StockMovement.objects.select_related('product', 'user')
    if movement_query:
        movements = movements.filter(
            Q(product__name__icontains=movement_query)
            | Q(product__barcode__icontains=movement_query)
            | Q(reference__icontains=movement_query)
            | Q(notes__icontains=movement_query)
        )
    if movement_type in dict(StockMovement.MOVEMENT_CHOICES):
        movements = movements.filter(movement_type=movement_type)
    else:
        movement_type = ''
    movements = movements.order_by('-occurred_at', '-id')
    movement_page_params = request.GET.copy()
    movement_page_params.pop('page', None)
    movement_page = Paginator(movements, 25).get_page(request.GET.get('page'))
    inventory_value = sum((product.stock_quantity * product.purchase_price) for product in products)

    return render(
        request,
        'inventory/stock_overview.html',
        {
            'products': products,
            'low_stock': low_stock,
            'movements': movement_page,
            'movement_page': movement_page,
            'movement_page_query': movement_page_params.urlencode(),
            'movement_query': movement_query,
            'movement_type': movement_type,
            'movement_type_choices': StockMovement.MOVEMENT_CHOICES,
            'inventory_value': inventory_value,
            'inventory_count': products.count(),
            'low_stock_count': low_stock.count(),
        },
    )
