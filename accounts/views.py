import hmac

from django.contrib.auth import login
from django.conf import settings
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from .forms import FirstRunSetupForm
from .models import CustomUser


@require_http_methods(['GET', 'POST'])
def initial_setup(request):
    if not settings.ANDROID_STANDALONE:
        raise Http404
    expected_token = settings.ANDROID_INITIAL_SETUP_TOKEN
    supplied_token = (
        request.POST.get('setup_token', '')
        if request.method == 'POST'
        else request.GET.get('token', '')
    )
    if not expected_token or not hmac.compare_digest(supplied_token, expected_token):
        raise Http404
    if CustomUser.objects.filter(is_superuser=True).exists():
        return redirect('login')

    form = FirstRunSetupForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        login(request, user, backend='django.contrib.auth.backends.ModelBackend')
        return redirect('dashboard')

    return render(
        request,
        'registration/initial_setup.html',
        {'form': form, 'setup_token': expected_token},
    )
