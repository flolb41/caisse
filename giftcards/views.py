from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render

from .models import GiftCard


@login_required
def gift_card_list(request):
    gift_cards = GiftCard.objects.all().order_by('-created_at')
    return render(request, 'giftcards/list.html', {'gift_cards': gift_cards})


@login_required
def gift_card_detail(request, code):
    gift_card = get_object_or_404(GiftCard, code=code)
    transactions = gift_card.transactions.all()
    return render(request, 'giftcards/detail.html', {
        'gift_card': gift_card,
        'transactions': transactions,
    })
