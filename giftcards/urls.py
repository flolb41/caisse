from django.urls import path

from . import views

app_name = 'giftcards'

urlpatterns = [
    path('', views.gift_card_list, name='list'),
    path('<str:code>/', views.gift_card_detail, name='detail'),
]
