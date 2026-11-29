from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import ProtectedError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from accounts.permissions import MANAGEMENT_ROLES, role_required, role_required_for_write
from inventory.models import StockMovement

from .models import Category, Product
from .forms import ProductForm


@role_required_for_write(MANAGEMENT_ROLES)
def product_list(request):
    products = Product.objects.select_related('category').all()
    categories = Category.objects.all()
    query = (request.GET.get('q') or '').strip()
    category_id = request.GET.get('category', '')
    active_filter = request.GET.get('active', '')

    if query:
        products = products.filter(
            Q(name__icontains=query)
            | Q(barcode__icontains=query)
            | Q(size_or_content__icontains=query)
        )
    if category_id.isdigit() and categories.filter(id=category_id).exists():
        products = products.filter(category_id=category_id)
    else:
        category_id = ''
    if active_filter in ('active', 'inactive'):
        products = products.filter(active=(active_filter == 'active'))
    else:
        active_filter = ''

    products = products.order_by('name', 'id')
    paginator = Paginator(products, 25)
    page_obj = paginator.get_page(request.GET.get('page'))
    filter_params = request.GET.copy()
    filter_params.pop('page', None)
    return render(
        request,
        'products/product_list.html',
        {
            'products': page_obj,
            'page_obj': page_obj,
            'categories': categories,
            'query': query,
            'category_id': category_id,
            'active_filter': active_filter,
            'filter_query': filter_params.urlencode(),
        },
    )


@role_required(MANAGEMENT_ROLES)
def product_edit(request, product_id=None):
    if request.method == 'POST':
        with transaction.atomic():
            product = (
                get_object_or_404(Product.objects.select_for_update(), id=product_id)
                if product_id
                else None
            )
            previous_stock = product.stock_quantity if product else 0
            form = ProductForm(request.POST, request.FILES, instance=product)
            if form.is_valid():
                saved_product = form.save()
                stock_delta = saved_product.stock_quantity - previous_stock
                if stock_delta:
                    StockMovement.objects.create(
                        product=saved_product,
                        quantity=stock_delta,
                        movement_type=StockMovement.MOVEMENT_ADJUSTMENT,
                        reference='product_edit',
                        user=request.user,
                        notes='Stock initial saisi sur la fiche produit' if product is None
                        else 'Ajustement saisi sur la fiche produit',
                    )
                messages.success(request, f'Produit « {saved_product.name} » enregistré.')
                return redirect('product_list')
    else:
        product = get_object_or_404(Product, id=product_id) if product_id else None
        form = ProductForm(instance=product)

    return render(
        request,
        'products/product_form.html',
        {'form': form, 'product': product},
    )


@role_required_for_write(MANAGEMENT_ROLES)
def product_delete(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    has_sales = product.sale_items.exists()
    has_stock_movements = product.stock_movements.exists()
    if request.method == 'POST':
        try:
            product_name = product.name
            product.delete()
            messages.success(request, f'Produit « {product_name} » supprimé.')
        except ProtectedError:
            messages.error(
                request,
                f'Impossible de supprimer « {product.name} » : des ventes ou des mouvements de stock y font référence.'
            )
        return redirect('product_list')
    return render(
        request,
        'products/product_confirm_delete.html',
        {
            'product': product,
            'has_sales': has_sales,
            'has_stock_movements': has_stock_movements,
        },
    )
