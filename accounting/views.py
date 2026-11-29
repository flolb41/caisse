import csv
from datetime import date, timedelta
from decimal import Decimal

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from accounts.permissions import FINANCE_ROLES, role_required
from members.models import MemberContribution
from products.models import Product
from register.models import CashSession
from sales.models import Sale, SaleItem
from suppliers.models import PurchaseInvoice
from .forms import FinancialEntryForm
from .models import FinancialEntry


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


@role_required(FINANCE_ROLES)
def fec_export(request):
    """Export FEC (Fichier des Écritures Comptables) au format DGFiP.

    Colonnes (séparateur point-virgule) :
    JournalCode;JournalLibelle;EcritureNum;EcritureDate;CompteNum;
    CompteLibelle;CompteAuxNum;CompteAuxLibelle;PieceRef;PieceDate;
    EcritureLib;Debit;Credit;EcritureLet;DateLet;ValidDate;Montantdevise;Idevise
    """
    start_value = request.GET.get('start')
    end_value = request.GET.get('end')
    today = timezone.localdate()
    start_date = _parse_date(start_value, today.replace(day=1))
    end_date = _parse_date(end_value, today)

    lines = []
    counter = 0

    def _fmt_amount(value):
        return f"{Decimal(value or 0):.2f}".replace('.', ',')

    def _fmt_date(value):
        if isinstance(value, date):
            return value.strftime('%Y%m%d')
        return ''

    def _add(journal_code, journal_lib, piece_ref, piece_date, ecriture_lib,
             compte_num, compte_lib, compte_aux_num, compte_aux_lib,
             debit, credit, valid_date=None):
        nonlocal counter
        counter += 1
        lines.append(
            ';'.join([
                journal_code,
                journal_lib,
                f'EC{counter:08d}',
                _fmt_date(piece_date),
                compte_num,
                compte_lib,
                compte_aux_num,
                compte_aux_lib,
                piece_ref,
                _fmt_date(piece_date),
                ecriture_lib,
                _fmt_amount(debit),
                _fmt_amount(credit),
                '', '', _fmt_date(valid_date or piece_date), '', '',
            ])
        )

    # --- Ventes (caisses) ---
    sales = Sale.objects.filter(
        status=Sale.STATUS_VALIDATED,
        sale_date__date__gte=start_date,
        sale_date__date__lte=end_date,
    ).select_related('cashier', 'session').order_by('sale_date', 'sale_number')

    for sale in sales:
        journal = 'VENTES'
        piece = sale.sale_number
        date_piece = sale.sale_date.date()
        libelle = f'Vente {sale.sale_number}'
        # Débit caisse/banque selon moyen de paiement
        if sale.payment_method == Sale.PAYMENT_CASH:
            compte_debit = '53000000'
            lib_debit = 'Caisse'
        elif sale.payment_method == Sale.PAYMENT_CARD:
            compte_debit = '51200000'
            lib_debit = 'Banque'
        elif sale.payment_method == Sale.PAYMENT_DEBT:
            compte_debit = '41100000'
            lib_debit = 'Clients adhérents'
        else:  # gift_card
            compte_debit = '53000000'
            lib_debit = 'Caisse (carte cadeau)'
        total = sale.total
        if total > 0:
            _add(journal, 'Ventes bar', piece, date_piece, libelle,
                 compte_debit, lib_debit, '', '', total, Decimal('0'), date_piece)
            _add(journal, 'Ventes bar', piece, date_piece, libelle,
                 '70600000', 'Ventes de boissons / bar', '', '', Decimal('0'), total, date_piece)
        if sale.entrance_fee > 0:
            _add(journal, 'Ventes bar', piece, date_piece, 'Droit de visite',
                 compte_debit, lib_debit, '', '', sale.entrance_fee, Decimal('0'), date_piece)
            _add(journal, 'Ventes bar', piece, date_piece, 'Droit de visite',
                 '70600000', 'Ventes de boissons / bar', '', '', Decimal('0'), sale.entrance_fee, date_piece)
        if sale.membership_fee > 0 and sale.member_id:
            _add(journal, 'Ventes bar', piece, date_piece, 'Cotisation annuelle',
                 compte_debit, lib_debit, '', '', sale.membership_fee, Decimal('0'), date_piece)
            _add(journal, 'Ventes bar', piece, date_piece, 'Cotisation annuelle',
                 '70600000', 'Cotisations adhérents', '', '', Decimal('0'), sale.membership_fee, date_piece)

    # --- Factures fournisseurs ---
    invoices = PurchaseInvoice.objects.filter(
        issue_date__gte=start_date,
        issue_date__lte=end_date,
    ).select_related('supplier').order_by('issue_date', 'invoice_number')

    for invoice in invoices:
        journal = 'ACHATS'
        piece = invoice.invoice_number
        date_piece = invoice.issue_date
        libelle = f'Achat {invoice.supplier.name}'
        if invoice.total > 0:
            _add(journal, 'Achats fournisseurs', piece, date_piece, libelle,
                 '60600000', 'Achats de matières et fournitures', '', '',
                 invoice.total, Decimal('0'), date_piece)
            if invoice.status == PurchaseInvoice.STATUS_PAID:
                compte_credit = '53000000' if invoice.payment_method == PurchaseInvoice.PAYMENT_CASH else '51200000'
                lib_credit = 'Caisse' if invoice.payment_method == PurchaseInvoice.PAYMENT_CASH else 'Banque'
                _add(journal, 'Achats fournisseurs', piece, date_piece, libelle,
                     compte_credit, lib_credit, '', '', Decimal('0'), invoice.total, date_piece)
            else:
                _add(journal, 'Achats fournisseurs', piece, date_piece, libelle,
                     '40100000', 'Fournisseurs', invoice.supplier.name, '', Decimal('0'), invoice.total, date_piece)

    # --- Écritures manuelles ---
    manual_entries = FinancialEntry.objects.filter(
        entry_date__gte=start_date,
        entry_date__lte=end_date,
    ).order_by('entry_date', 'id')

    for entry in manual_entries:
        journal = 'OD'
        if entry.category == FinancialEntry.CATEGORY_REVENUE:
            compte = '70600000'
            libelle_compte = 'Produits divers'
            _add(journal, 'Opérations diverses', entry.source or 'OD', entry.entry_date, entry.description,
                 compte, libelle_compte, '', '', Decimal('0'), entry.amount, entry.entry_date)
        else:
            compte = '60600000'
            libelle_compte = 'Charges diverses'
            _add(journal, 'Opérations diverses', entry.source or 'OD', entry.entry_date, entry.description,
                 compte, libelle_compte, '', '', entry.amount, Decimal('0'), entry.entry_date)

    # --- Cotisations adhérents non encore couvertes par une vente ---
    contributions = MemberContribution.objects.filter(
        paid_at__date__gte=start_date,
        paid_at__date__lte=end_date,
        cancelled=False,
    ).select_related('member', 'sale').order_by('paid_at')

    for contribution in contributions:
        if contribution.sale_id:
            continue  # déjà couvert par la vente
        journal = 'ADHERENTS'
        piece = f'COT-{contribution.member.member_number}-{contribution.paid_at.date().isoformat()}'
        date_piece = contribution.paid_at.date()
        _add(journal, 'Cotisations adhérents', piece, date_piece,
             f'Cotisation {contribution.member}',
             '53000000', 'Caisse', '', '', contribution.amount, Decimal('0'), date_piece)
        _add(journal, 'Cotisations adhérents', piece, date_piece,
             f'Cotisation {contribution.member}',
             '70600000', 'Cotisations adhérents', '', '', Decimal('0'), contribution.amount, date_piece)

    header = (
        'JournalCode;JournalLibelle;EcritureNum;EcritureDate;CompteNum;'
        'CompteLibelle;CompteAuxNum;CompteAuxLibelle;PieceRef;PieceDate;'
        'EcritureLib;Debit;Credit;EcritureLet;DateLet;ValidDate;Montantdevise;Idevise'
    )
    content = header + '\r\n' + '\r\n'.join(lines)

    filename = f'FEC_{start_date.isoformat()}_{end_date.isoformat()}.csv'
    response = HttpResponse(content, content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response.write('\ufeff')  # BOM pour Excel
    response.write(content)
    return response
