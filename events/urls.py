from django.urls import path

from . import views

urlpatterns = [
    path('', views.event_list, name='event_list'),
    path('add/', views.event_list, name='event_add'),
    path('<int:event_id>/edit/', views.event_edit, name='event_edit'),
]
