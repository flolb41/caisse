from django.urls import path

from . import category_views
from . import views

urlpatterns = [
    path('', views.product_list, name='product_list'),
    path('categories/', category_views.category_list, name='category_list'),
    path('categories/<int:category_id>/edit/', category_views.category_edit, name='category_edit'),
    path('add/', views.product_edit, name='product_add'),
    path('<int:product_id>/edit/', views.product_edit, name='product_edit'),
]
