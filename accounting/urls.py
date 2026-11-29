from django.urls import path

from . import views

urlpatterns = [
    path('', views.financial_overview, name='financial_overview'),
]
