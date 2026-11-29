from django.urls import path

from . import views

urlpatterns = [
    path('', views.supplier_list, name='supplier_list'),
    path('<int:supplier_id>/edit/', views.supplier_edit, name='supplier_edit'),
    path('<int:invoice_id>/receipt/', views.supplier_invoice_receipt, name='supplier_invoice_receipt'),
]
