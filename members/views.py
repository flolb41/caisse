from uuid import uuid4

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Max, Q
from django.shortcuts import get_object_or_404, redirect, render

from accounts.permissions import MANAGEMENT_ROLES, role_required, role_required_for_write
from .forms import MemberForm, MemberPaymentForm
from .models import Member, MemberContribution, MemberLedgerEntry, MemberPayment, Visitor, VisitorVisit
from register.models import CashSession


@role_required_for_write(MANAGEMENT_ROLES)
def member_list(request):
    if request.method == 'POST':
        form = MemberForm(request.POST)
        if form.is_valid():
            member = form.save(commit=False)
            member.member_number = f'ADH-{uuid4().hex[:10].upper()}'
            member.save()
            messages.success(request, f'Fiche adhérent créée pour {member}.')
            return redirect('member_list')
    else:
        form = MemberForm()

    query = (request.GET.get('q') or '').strip()
    members = Member.objects.all()
    visitors = Visitor.objects.annotate(
        visit_count=Count('visits'),
        latest_visit=Max('visits__visit_date'),
    )
    if query:
        members = members.filter(
            Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(member_number__icontains=query)
        )
        visitors = visitors.filter(
            Q(first_name__icontains=query) | Q(last_name__icontains=query)
        )

    members_page_query = request.GET.copy()
    members_page_query.pop('members_page', None)
    members_page = Paginator(
        members.order_by('last_name', 'first_name'),
        25,
    ).get_page(request.GET.get('members_page'))
    for member in members_page:
        member.valid_until = member.contribution_valid_until()

    visitors_page_query = request.GET.copy()
    visitors_page_query.pop('visitors_page', None)
    visitors_page = Paginator(
        visitors.order_by('last_name', 'first_name'),
        25,
    ).get_page(request.GET.get('visitors_page'))

    recent_visits = VisitorVisit.objects.select_related(
        'visitor', 'entrance_sale'
    ).order_by('-visit_date', '-created_at')
    if query:
        recent_visits = recent_visits.filter(
            Q(visitor__first_name__icontains=query)
            | Q(visitor__last_name__icontains=query)
        )

    return render(
        request,
        'members/member_list.html',
        {
            'members': members_page,
            'members_page': members_page,
            'members_page_query': members_page_query.urlencode(),
            'visitors': visitors_page,
            'visitors_page': visitors_page,
            'visitors_page_query': visitors_page_query.urlencode(),
            'recent_visits': recent_visits[:20],
            'recent_payments': MemberPayment.objects.select_related(
                'member', 'performed_by', 'session'
            )[:20],
            'form': form,
            'query': query,
            'membership_fee': MemberContribution._meta.get_field('amount').get_default(),
        },
    )


@role_required(MANAGEMENT_ROLES)
def member_edit(request, member_id):
    member = get_object_or_404(Member, id=member_id)
    if request.method == 'POST':
        form = MemberForm(request.POST, instance=member)
        if form.is_valid():
            form.save()
            messages.success(request, f'Fiche adhérent mise à jour pour {member}.')
            return redirect('member_list')
    else:
        form = MemberForm(instance=member)

    return render(
        request,
        'members/member_form.html',
        {'form': form, 'member': member},
    )


@login_required
def member_payment(request, member_id):
    member = get_object_or_404(Member, id=member_id, active=True)
    if request.method != 'POST':
        return redirect('member_list')

    form = MemberPaymentForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Vérifiez le montant et le mode de règlement.')
        return redirect('member_list')

    session = CashSession.objects.filter(
        status=CashSession.STATUS_OPEN,
        opened_by=request.user,
    ).order_by('-opened_at').first()
    if not session:
        messages.error(request, 'Ouvrez une session de caisse avant d’enregistrer un règlement.')
        return redirect('member_list')

    amount = form.cleaned_data['amount']
    try:
        with transaction.atomic():
            member = Member.objects.select_for_update().get(pk=member.pk)
            if amount > member.current_balance:
                messages.error(
                    request,
                    f'Le règlement dépasse le solde de {member.current_balance:.2f} €.',
                )
                return redirect('member_list')

            payment = MemberPayment.objects.create(
                member=member,
                session=session,
                performed_by=request.user,
                amount=amount,
                payment_method=form.cleaned_data['payment_method'],
                notes=form.cleaned_data['notes'].strip(),
            )
            member.current_balance -= amount
            member.save(update_fields=['current_balance'])
            MemberLedgerEntry.objects.create(
                member=member,
                amount=amount,
                entry_type=MemberLedgerEntry.TYPE_PAYMENT,
                description=f'Règlement {payment.get_payment_method_display()}',
                performed_by=request.user,
            )

            session.refresh_from_db()
            session.recalculate_expected_total()
            session.save(update_fields=['expected_total'])
    except Member.DoesNotExist:
        messages.error(request, 'La fiche adhérent est introuvable.')
        return redirect('member_list')

    messages.success(request, f'Règlement de {amount:.2f} € enregistré pour {member}.')
    return redirect('member_list')
