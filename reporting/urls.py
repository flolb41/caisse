from django.urls import path

from . import views

urlpatterns = [
    path('', views.report_overview, name='report_overview'),
    path('pdf/', views.report_pdf, name='report_pdf'),
]
