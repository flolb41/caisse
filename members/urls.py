from django.urls import path

from . import views

urlpatterns = [
    path('', views.member_list, name='member_list'),
    path('<int:member_id>/edit/', views.member_edit, name='member_edit'),
    path('<int:member_id>/payment/', views.member_payment, name='member_payment'),
]
