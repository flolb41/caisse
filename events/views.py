from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.permissions import MANAGEMENT_ROLES, role_required, role_required_for_write
from .forms import EventForm
from .models import Event


@role_required_for_write(MANAGEMENT_ROLES)
def event_list(request):
    if request.method == 'POST':
        form = EventForm(request.POST)
        if form.is_valid():
            event = form.save()
            messages.success(request, f'Événement « {event.name} » créé.')
            return redirect('event_list')
    else:
        form = EventForm()

    query = (request.GET.get('q') or '').strip()
    active_filter = request.GET.get('active', '')
    events = Event.objects.all()
    if query:
        events = events.filter(
            Q(name__icontains=query)
            | Q(description__icontains=query)
            | Q(responsible__icontains=query)
        )
    if active_filter in ('active', 'inactive'):
        events = events.filter(active=(active_filter == 'active'))
    else:
        active_filter = ''
    events = events.order_by('-start_date', '-id')
    page_params = request.GET.copy()
    page_params.pop('page', None)
    page_obj = Paginator(events, 25).get_page(request.GET.get('page'))
    return render(
        request,
        'events/event_list.html',
        {
            'events': page_obj,
            'page_obj': page_obj,
            'filter_query': page_params.urlencode(),
            'query': query,
            'active_filter': active_filter,
            'form': form,
            'now': timezone.now(),
        },
    )


@role_required(MANAGEMENT_ROLES)
def event_edit(request, event_id):
    event = get_object_or_404(Event, id=event_id)
    if request.method == 'POST':
        form = EventForm(request.POST, instance=event)
        if form.is_valid():
            saved_event = form.save()
            messages.success(request, f'Événement « {saved_event.name} » modifié.')
            return redirect('event_list')
    else:
        form = EventForm(instance=event)

    return render(
        request,
        'events/event_form.html',
        {'form': form, 'event': event},
    )
