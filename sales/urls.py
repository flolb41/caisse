from django.urls import path

from . import views

urlpatterns = [
    path('', views.sale_list, name='sale_list'),
    path('<int:sale_id>/ticket/', views.sale_receipt, name='sale_receipt'),
    path('<int:sale_id>/cancel/', views.cancel_sale, name='cancel_sale'),
]
