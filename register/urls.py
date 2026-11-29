from django.urls import path

from . import views

urlpatterns = [
    path('', views.pos_home, name='pos_home'),
    path('receipt/<int:sale_id>/', views.sale_receipt, name='sale_receipt'),
]
