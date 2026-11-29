from django.urls import path

from . import category_views
from . import views

urlpatterns = [
    path('', views.product_list, name='product_list'),
    path('categories/', category_views.category_list, name='category_list'),
    path('categories/<int:category_id>/edit/', category_views.category_edit, name='category_edit'),
    path('categories/<int:category_id>/delete/', category_views.category_delete, name='category_delete'),
    path('add/', views.product_edit, name='product_add'),
    path('<int:product_id>/edit/', views.product_edit, name='product_edit'),
    path('<int:product_id>/delete/', views.product_delete, name='product_delete'),
]
