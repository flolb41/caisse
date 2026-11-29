from django.contrib import messages
from django.db.models import Count, ProtectedError
from django.core.paginator import Paginator
from django.db.models import Count, ProtectedError
from django.shortcuts import get_object_or_404, redirect, render

from accounts.permissions import MANAGEMENT_ROLES, role_required, role_required_for_write
from .category_forms import CategoryForm
from .models import Category


@role_required_for_write(MANAGEMENT_ROLES)
def category_list(request):
    if request.method == 'POST':
        form = CategoryForm(request.POST)
        if form.is_valid():
            category = form.save()
            messages.success(request, f'Catégorie « {category.name} » créée.')
            return redirect('category_list')
    else:
        form = CategoryForm()

    page_obj = Paginator(
        Category.objects.annotate(product_count=Count('products')).order_by('name', 'id'),
        25,
    ).get_page(
        request.GET.get('page')
    )
    return render(
        request,
        'products/category_list.html',
        {'form': form, 'categories': page_obj, 'page_obj': page_obj},
    )


@role_required(MANAGEMENT_ROLES)
def category_edit(request, category_id):
    category = get_object_or_404(Category, id=category_id)
    if request.method == 'POST':
        form = CategoryForm(request.POST, instance=category)
        if form.is_valid():
            saved_category = form.save()
            messages.success(request, f'Catégorie « {saved_category.name} » modifiée.')
            return redirect('category_list')
    else:
        form = CategoryForm(instance=category)

    return render(
        request,
        'products/category_form.html',
        {'form': form, 'category': category},
    )


@role_required_for_write(MANAGEMENT_ROLES)
def category_delete(request, category_id):
    category = get_object_or_404(Category, id=category_id)
    if request.method == 'POST':
        try:
            category_name = category.name
            category.delete()
            messages.success(request, f'Catégorie « {category_name } » supprimée.')
        except ProtectedError:
            messages.error(
                request,
                f'Impossible de supprimer « {category.name} » : des produits y sont associés. '
                'Modifiez ou supprimez d’abord ces produits.'
            )
        return redirect('category_list')
    return render(
        request,
        'products/category_confirm_delete.html',
        {'category': category},
    )
