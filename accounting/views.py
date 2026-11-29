import csv
from datetime import date
from decimal import Decimal

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from accounts.permissions import FINANCE_ROLES, role_required
from .forms import FinancialEntryForm
from .models import FinancialEntry
from suppliers.models import PurchaseInvoice


def _parse_date(value, fallback):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return fallback


def _safe_csv_cell(value):
    value = str(value)
    if value.startswith(('=', '+', '-', '@', '\t', '\r')):
        return "'" + value
    return value


@role_required(FINANCE_ROLES)
def financial_overview(request):
    today = timezone.localdate()
    month_start = today.replace(day=1)

    if request.method == 'POST':
        form = FinancialEntryForm(request.POST)
        if form.is_valid():
            entry = form.save()
            messages.success(request, f'Écriture « {entry.description} » enregistrée.')
            return redirect('financial_overview')
    else:
        form = FinancialEntryForm(initial={'entry_date': today})

    start_value = request.GET.get('start')
    end_value = request.GET.get('end')
    start_date = _parse_date(start_value, month_start)
    end_date = _parse_date(end_value, today)
    if start_value and start_date == month_start and start_value != month_start.isoformat():
        messages.error(request, 'La date de début est invalide. La période du mois en cours est affichée.')
    if end_value and end_date == today and end_value != today.isoformat():
        messages.error(request, 'La date de fin est invalide. La période du mois en cours est affichée.')
    if start_date > end_date:
        messages.error(request, 'La date de début doit précéder la date de fin. La période du mois en cours est affichée.')
        start_date = month_start
        end_date = today

    manual_entries = FinancialEntry.objects.filter(entry_date__gte=start_date, entry_date__lte=end_date)
    purchase_invoices = PurchaseInvoice.objects.filter(
        issue_date__gte=start_date,
        issue_date__lte=end_date,
    ).select_related('supplier')
    revenue = manual_entries.filter(category=FinancialEntry.CATEGORY_REVENUE).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    manual_expense = manual_entries.filter(category=FinancialEntry.CATEGORY_EXPENSE).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    purchase_expense = purchase_invoices.aggregate(total=Sum('total'))['total'] or Decimal('0.00')
    expense = manual_expense + purchase_expense

    entries = [
        {
            'entry_date': entry.entry_date,
            'description': entry.description,
            'category_display': entry.get_category_display(),
            'amount': entry.amount,
            'source': entry.source,
        }
        for entry in manual_entries
    ]
    entries.extend(
        {
            'entry_date': invoice.issue_date,
            'description': f'Achat fournisseur — {invoice.supplier.name}',
            'category_display': 'Dépense',
            'amount': invoice.total,
            'source': f'Facture {invoice.invoice_number}',
        }
        for invoice in purchase_invoices
    )
    entries.sort(key=lambda entry: (entry['entry_date'], entry['description']), reverse=True)

    if request.GET.get('export') == 'csv':
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = (
            f'attachment; filename="ecritures-comptables-{start_date.isoformat()}-{end_date.isoformat()}.csv"'
        )
        response.write('\ufeff')
        writer = csv.writer(response, delimiter=';')
        writer.writerow(['Date', 'Type', 'Libellé', 'Montant (€)', 'Origine / référence'])
        for entry in reversed(entries):
            writer.writerow([
                entry['entry_date'].strftime('%d/%m/%Y'),
                entry['category_display'],
                _safe_csv_cell(entry['description']),
                f"{entry['amount']:.2f}".replace('.', ','),
                _safe_csv_cell(entry['source']),
            ])
        return response

    page_params = request.GET.copy()
    page_params.pop('page', None)
    page_params.pop('export', None)
    page_obj = Paginator(entries, 50).get_page(request.GET.get('page'))

    return render(
        request,
        'accounting/financial_overview.html',
        {
            'form': form,
            'revenue': revenue,
            'expense': expense,
            'balance': revenue - expense,
            'entries': page_obj,
            'page_obj': page_obj,
            'filter_query': page_params.urlencode(),
            'start_date': start_date,
            'end_date': end_date,
        },
    )
