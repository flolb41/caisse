import csv
from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q, Sum
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.permissions import FINANCE_ROLES, role_required
from inventory.models import StockMovement
from products.models import Product
from register.models import CashSession

from .forms import SupplierForm
from .models import PurchaseInvoice, PurchaseInvoiceItem, Supplier


MAX_RECEIPT_SIZE = 10 * 1024 * 1024


def _validate_receipt(uploaded_file):
    if not uploaded_file:
        return None
    if uploaded_file.size > MAX_RECEIPT_SIZE:
        raise ValidationError('Le justificatif ne peut pas dépasser 10 Mo.')
    try:
        return forms.ImageField().clean(uploaded_file)
    except ValidationError as exc:
        raise ValidationError('Le justificatif doit être une image valide.') from exc


def _safe_csv_cell(value):
    value = str(value)
    if value.lstrip().startswith(('=', '+', '-', '@', '\t', '\r')):
        return "'" + value
    return value


@role_required(FINANCE_ROLES)
def supplier_list(request):
    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'create_supplier':
            form = SupplierForm(request.POST)
            if not form.is_valid():
                errors = form.errors.as_text().replace('\n', '; ')
                messages.error(request, f'Vérifiez les informations du fournisseur : {errors}')
                return redirect('supplier_list')
            form.save()
            messages.success(request, 'Fournisseur créé.')
            return redirect('supplier_list')

        if action == 'create_invoice':
            supplier_id = request.POST.get('supplier_id')
            if not supplier_id:
                messages.error(request, 'Sélectionnez un fournisseur pour créer une facture.')
                return redirect('supplier_list')
            supplier = get_object_or_404(Supplier, id=supplier_id)
            invoice_number = (request.POST.get('invoice_number') or '').strip() or f'FAC-{supplier.id}-{supplier.invoices.count() + 1}'
            if PurchaseInvoice.objects.filter(invoice_number=invoice_number).exists():
                messages.error(request, f'La facture {invoice_number} existe déjà.')
                return redirect('supplier_list')

            try:
                subtotal = Decimal(request.POST.get('subtotal', '0'))
                vat = Decimal(request.POST.get('vat', '0'))
                total = Decimal(request.POST.get('total', '0'))
            except (InvalidOperation, TypeError, ValueError):
                messages.error(request, 'Saisissez des montants de facture valides.')
                return redirect('supplier_list')

            max_amount = Decimal('99999999.99')
            amounts = (subtotal, vat, total)
            if any(
                not amount.is_finite()
                or amount < 0
                or amount > max_amount
                or amount != amount.quantize(Decimal('0.01'))
                for amount in amounts
            ):
                messages.error(request, 'Les montants doivent être positifs et comporter au maximum deux décimales.')
                return redirect('supplier_list')
            if total <= 0:
                messages.error(request, 'Le total de la facture doit être supérieur à zéro.')
                return redirect('supplier_list')
            if total != subtotal + vat:
                messages.error(request, 'Le total doit correspondre au sous-total augmenté de la TVA.')
                return redirect('supplier_list')

            issue_date_value = request.POST.get('issue_date', '')
            try:
                issue_date = date.fromisoformat(issue_date_value) if issue_date_value else timezone.localdate()
            except ValueError:
                messages.error(request, 'Saisissez une date de facture valide.')
                return redirect('supplier_list')

            status = request.POST.get('status', PurchaseInvoice.STATUS_OPEN)
            if status not in (PurchaseInvoice.STATUS_OPEN, PurchaseInvoice.STATUS_LATE):
                messages.error(request, 'Le statut d’une nouvelle facture doit être ouverte ou en retard.')
                return redirect('supplier_list')

            try:
                receipt = _validate_receipt(request.FILES.get('receipt'))
            except ValidationError as exc:
                messages.error(request, exc.messages[0])
                return redirect('supplier_list')

            PurchaseInvoice.objects.create(
                supplier=supplier,
                invoice_number=invoice_number,
                issue_date=issue_date,
                subtotal=subtotal,
                vat=vat,
                total=total,
                status=status,
                receipt=receipt,
            )
            messages.success(request, f'Facture {invoice_number} enregistrée.')
            return redirect('supplier_list')

        if action == 'pay_invoice':
            invoice_id = request.POST.get('invoice_id')
            payment_method = request.POST.get('payment_method')
            if payment_method not in dict(PurchaseInvoice.PAYMENT_METHOD_CHOICES):
                messages.error(request, 'Sélectionnez un mode de règlement valide.')
                return redirect('supplier_list')

            session = None
            if payment_method == PurchaseInvoice.PAYMENT_CASH:
                session = CashSession.objects.filter(
                    status=CashSession.STATUS_OPEN,
                    opened_by=request.user,
                ).order_by('-opened_at').first()
                if not session:
                    messages.error(
                        request,
                        'Ouvrez une session de caisse pour enregistrer un paiement fournisseur en espèces.',
                    )
                    return redirect('supplier_list')

            with transaction.atomic():
                invoice = get_object_or_404(
                    PurchaseInvoice.objects.select_for_update().select_related('supplier'),
                    id=invoice_id,
                )
                if invoice.status == PurchaseInvoice.STATUS_PAID:
                    messages.error(request, 'Cette facture est déjà réglée.')
                    return redirect('supplier_list')
                if invoice.total <= 0:
                    messages.error(request, 'Le montant de la facture doit être supérieur à zéro.')
                    return redirect('supplier_list')

                invoice.status = PurchaseInvoice.STATUS_PAID
                invoice.paid_date = timezone.localdate()
                invoice.payment_method = payment_method
                invoice.payment_reference = (request.POST.get('payment_reference') or '').strip()
                invoice.paid_by = request.user
                invoice.cash_session = session
                invoice.save(update_fields=[
                    'status',
                    'paid_date',
                    'payment_method',
                    'payment_reference',
                    'paid_by',
                    'cash_session',
                ])
                if session:
                    session.refresh_from_db()
                    session.recalculate_expected_total()
                    session.save(update_fields=['expected_total'])

            messages.success(request, f'Facture {invoice.invoice_number} marquée comme payée.')
            return redirect('supplier_list')

        if action == 'toggle_invoice_late':
            invoice_id = request.POST.get('invoice_id')
            with transaction.atomic():
                invoice = get_object_or_404(
                    PurchaseInvoice.objects.select_for_update(),
                    id=invoice_id,
                )
                if invoice.status == PurchaseInvoice.STATUS_PAID:
                    messages.error(request, 'Une facture réglée ne peut pas changer de statut.')
                    return redirect('supplier_list')
                if invoice.status == PurchaseInvoice.STATUS_OPEN:
                    invoice.status = PurchaseInvoice.STATUS_LATE
                elif invoice.status == PurchaseInvoice.STATUS_LATE:
                    invoice.status = PurchaseInvoice.STATUS_OPEN
                else:
                    messages.error(request, 'Le statut actuel de cette facture ne peut pas être modifié.')
                    return redirect('supplier_list')
                invoice.save(update_fields=['status'])

            messages.success(
                request,
                f'Facture {invoice.invoice_number} marquée « {invoice.get_status_display().lower()} ».',
            )
            return redirect('supplier_list')

        if action == 'record_purchase':
            supplier_id = request.POST.get('supplier_id')
            payment_method = request.POST.get('payment_method')
            if not supplier_id:
                messages.error(request, 'Sélectionnez le magasin ou fournisseur.')
                return redirect('supplier_list')
            if payment_method not in dict(PurchaseInvoice.PAYMENT_METHOD_CHOICES):
                messages.error(request, 'Sélectionnez un mode de paiement valide.')
                return redirect('supplier_list')

            line_data = []
            product_ids = request.POST.getlist('product_ids')
            quantities = request.POST.getlist('quantities')
            unit_costs = request.POST.getlist('unit_costs')
            if not product_ids or not (len(product_ids) == len(quantities) == len(unit_costs)):
                messages.error(request, 'Ajoutez au moins un article avec une quantité et un prix valides.')
                return redirect('supplier_list')

            try:
                for product_id, raw_quantity, raw_unit_cost in zip(product_ids, quantities, unit_costs):
                    if not product_id:
                        continue
                    quantity = Decimal(raw_quantity)
                    unit_cost = Decimal(raw_unit_cost)
                    if not quantity.is_finite() or quantity <= 0:
                        raise ValueError('Chaque quantité doit être supérieure à zéro.')
                    if not unit_cost.is_finite() or unit_cost < 0:
                        raise ValueError('Le prix unitaire ne peut pas être négatif.')
                    product = Product.objects.get(id=product_id, active=True)
                    line_total = (quantity * unit_cost).quantize(Decimal('0.01'))
                    line_data.append((product, quantity, unit_cost, line_total))
            except (InvalidOperation, TypeError, ValueError, Product.DoesNotExist):
                messages.error(request, 'Vérifiez les produits, quantités et prix saisis.')
                return redirect('supplier_list')

            if not line_data:
                messages.error(request, 'Ajoutez au moins un article au ticket.')
                return redirect('supplier_list')

            total = sum((line[3] for line in line_data), Decimal('0.00'))
            if total <= 0:
                messages.error(request, 'Le total du ticket doit être supérieur à zéro.')
                return redirect('supplier_list')

            try:
                issue_date = date.fromisoformat(request.POST.get('issue_date', ''))
            except ValueError:
                messages.error(request, 'Saisissez une date d’achat valide.')
                return redirect('supplier_list')

            try:
                receipt = _validate_receipt(request.FILES.get('receipt'))
            except ValidationError as exc:
                messages.error(request, exc.messages[0])
                return redirect('supplier_list')

            session = None
            if payment_method == PurchaseInvoice.PAYMENT_CASH:
                session = CashSession.objects.filter(
                    status=CashSession.STATUS_OPEN,
                    opened_by=request.user,
                ).order_by('-opened_at').first()
                if not session:
                    messages.error(
                        request,
                        'Ouvrez une session de caisse pour enregistrer un achat payé en espèces.',
                    )
                    return redirect('supplier_list')

            supplier = get_object_or_404(Supplier, id=supplier_id)
            invoice_number = (request.POST.get('invoice_number') or '').strip()
            if not invoice_number:
                invoice_number = f'TICKET-{timezone.localdate():%Y%m%d}-{timezone.now():%H%M%S%f}'

            try:
                with transaction.atomic():
                    if PurchaseInvoice.objects.filter(invoice_number=invoice_number).exists():
                        raise ValueError(f'Le ticket {invoice_number} est déjà enregistré.')
                    invoice = PurchaseInvoice.objects.create(
                        supplier=supplier,
                        invoice_number=invoice_number,
                        issue_date=issue_date,
                        subtotal=total,
                        vat=Decimal('0.00'),
                        total=total,
                        status=PurchaseInvoice.STATUS_PAID,
                        paid_date=timezone.localdate(),
                        payment_method=payment_method,
                        payment_reference=(request.POST.get('payment_reference') or '').strip(),
                        paid_by=request.user,
                        cash_session=session,
                        receipt=receipt,
                    )

                    for product, quantity, unit_cost, line_total in line_data:
                        product = Product.objects.select_for_update().get(pk=product.pk)
                        product.stock_quantity += quantity
                        product.purchase_price = unit_cost
                        product.save(update_fields=['stock_quantity', 'purchase_price'])

                        PurchaseInvoiceItem.objects.create(
                            invoice=invoice,
                            product=product,
                            quantity=quantity,
                            unit_cost=unit_cost,
                            line_total=line_total,
                        )
                        StockMovement.objects.create(
                            product=product,
                            quantity=quantity,
                            movement_type=StockMovement.MOVEMENT_DELIVERY,
                            user=request.user,
                            notes=f'Achat {invoice.invoice_number} - {supplier.name}',
                            reference=invoice.invoice_number,
                        )

                    if session:
                        session.refresh_from_db()
                        session.recalculate_expected_total()
                        session.save(update_fields=['expected_total'])
            except (ValueError, Product.DoesNotExist) as exc:
                messages.error(request, str(exc))
                return redirect('supplier_list')

            messages.success(request, f'Achat {invoice.invoice_number} enregistré, total : {total:.2f} €.')
            return redirect('supplier_list')

        if action == 'receive_delivery':
            supplier_id = request.POST.get('supplier_id')
            product_id = request.POST.get('product_id')
            if not supplier_id or not product_id:
                messages.error(request, 'Sélectionnez un fournisseur et un produit.')
                return redirect('supplier_list')

            try:
                quantity = Decimal(request.POST.get('quantity', ''))
                unit_cost = Decimal(request.POST.get('unit_cost', '0'))
            except (InvalidOperation, TypeError, ValueError):
                messages.error(request, 'Saisissez une quantité et un coût valides.')
                return redirect('supplier_list')
            if not quantity.is_finite() or quantity <= 0:
                messages.error(request, 'La quantité reçue doit être supérieure à 0.')
                return redirect('supplier_list')
            if not unit_cost.is_finite() or unit_cost < 0:
                messages.error(request, 'Le coût unitaire ne peut pas être négatif.')
                return redirect('supplier_list')
            if (
                quantity > Decimal('9999999.999')
                or quantity != quantity.quantize(Decimal('0.001'))
                or unit_cost > Decimal('99999999.99')
                or unit_cost != unit_cost.quantize(Decimal('0.01'))
            ):
                messages.error(request, 'Vérifiez le format de la quantité et du coût unitaire.')
                return redirect('supplier_list')

            supplier = get_object_or_404(Supplier, id=supplier_id)
            invoice_number = (request.POST.get('invoice_number') or '').strip()
            if not invoice_number:
                invoice_number = f'LIV-{uuid4().hex[:16].upper()}'
            issue_date_value = request.POST.get('issue_date', '')
            try:
                issue_date = date.fromisoformat(issue_date_value) if issue_date_value else timezone.localdate()
            except ValueError:
                messages.error(request, 'Saisissez une date de facture valide.')
                return redirect('supplier_list')

            try:
                receipt = _validate_receipt(request.FILES.get('receipt'))
            except ValidationError as exc:
                messages.error(request, exc.messages[0])
                return redirect('supplier_list')

            delivery_total = (quantity * unit_cost).quantize(Decimal('0.01'))
            with transaction.atomic():
                product = get_object_or_404(Product.objects.select_for_update(), id=product_id)
                invoice = (
                    PurchaseInvoice.objects.select_for_update()
                    .filter(invoice_number=invoice_number)
                    .first()
                )
                if invoice and invoice.supplier_id != supplier.id:
                    messages.error(request, 'Cette référence de facture est déjà associée à un autre fournisseur.')
                    return redirect('supplier_list')
                if invoice and invoice.status != PurchaseInvoice.STATUS_OPEN:
                    messages.error(request, 'Cette facture n’est plus ouverte et ne peut pas recevoir de nouvelle livraison.')
                    return redirect('supplier_list')

                if not invoice:
                    invoice = PurchaseInvoice.objects.create(
                        supplier=supplier,
                        invoice_number=invoice_number,
                        issue_date=issue_date,
                        subtotal=delivery_total,
                        vat=Decimal('0.00'),
                        total=delivery_total,
                        status=PurchaseInvoice.STATUS_OPEN,
                        receipt=receipt,
                    )
                else:
                    invoice.subtotal += delivery_total
                    invoice.total += delivery_total
                    update_fields = ['subtotal', 'total']
                    if receipt:
                        invoice.receipt = receipt
                        update_fields.append('receipt')
                    invoice.save(update_fields=update_fields)

                PurchaseInvoiceItem.objects.create(
                    invoice=invoice,
                    product=product,
                    quantity=quantity,
                    unit_cost=unit_cost,
                    line_total=delivery_total,
                )

                if unit_cost > 0:
                    product.purchase_price = unit_cost
                product.stock_quantity = product.stock_quantity + quantity
                product.save(update_fields=['purchase_price', 'stock_quantity'])

                StockMovement.objects.create(
                    product=product,
                    quantity=quantity,
                    movement_type=StockMovement.MOVEMENT_DELIVERY,
                    user=request.user,
                    notes=f'Livraison {supplier.name} - {invoice_number}',
                    reference=invoice_number,
                )

            messages.success(
                request,
                f'Réception enregistrée pour {product.name} sous la référence {invoice_number}.',
            )
            return redirect('supplier_list')

    suppliers = Supplier.objects.all().order_by('name')
    all_invoices = PurchaseInvoice.objects.select_related('supplier').all()
    all_invoices = all_invoices.prefetch_related('items__product')
    invoice_search = (request.GET.get('invoice_search') or '').strip()
    invoice_status = request.GET.get('invoice_status', '')
    invoice_start_value = (request.GET.get('invoice_start') or '').strip()
    invoice_end_value = (request.GET.get('invoice_end') or '').strip()
    invoice_start = None
    invoice_end = None
    invalid_date_filter = False
    if invoice_start_value:
        try:
            invoice_start = date.fromisoformat(invoice_start_value)
        except ValueError:
            invalid_date_filter = True
    if invoice_end_value:
        try:
            invoice_end = date.fromisoformat(invoice_end_value)
        except ValueError:
            invalid_date_filter = True
    if invalid_date_filter:
        messages.error(request, 'Les dates de recherche doivent être des dates valides.')
        invoice_start = None
        invoice_end = None
    elif invoice_start and invoice_end and invoice_start > invoice_end:
        messages.error(request, 'La date de début doit précéder ou être égale à la date de fin.')
        invoice_start = None
        invoice_end = None

    if invoice_search:
        all_invoices = all_invoices.filter(
            Q(invoice_number__icontains=invoice_search)
            | Q(supplier__name__icontains=invoice_search)
        )
    if invoice_status in dict(PurchaseInvoice.STATUS_CHOICES):
        all_invoices = all_invoices.filter(status=invoice_status)
    if invoice_start:
        all_invoices = all_invoices.filter(issue_date__gte=invoice_start)
    if invoice_end:
        all_invoices = all_invoices.filter(issue_date__lte=invoice_end)
    all_invoices = all_invoices.order_by('-issue_date', '-id')

    if request.GET.get('export') == 'csv':
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = 'attachment; filename="factures-fournisseurs.csv"'
        response.write('\ufeff')
        writer = csv.writer(response, delimiter=';')
        writer.writerow([
            'Date',
            'Numéro',
            'Fournisseur',
            'Sous-total (€)',
            'TVA (€)',
            'Total (€)',
            'Statut',
            'Mode de règlement',
            'Référence de règlement',
        ])
        for invoice in all_invoices:
            writer.writerow([
                invoice.issue_date.strftime('%d/%m/%Y'),
                _safe_csv_cell(invoice.invoice_number),
                _safe_csv_cell(invoice.supplier.name),
                f'{invoice.subtotal:.2f}'.replace('.', ','),
                f'{invoice.vat:.2f}'.replace('.', ','),
                f'{invoice.total:.2f}'.replace('.', ','),
                invoice.get_status_display(),
                invoice.get_payment_method_display(),
                _safe_csv_cell(invoice.payment_reference),
            ])
        return response

    invoices = Paginator(all_invoices, 25).get_page(request.GET.get('page'))

    invoice_totals = PurchaseInvoice.objects.all()
    open_session = CashSession.objects.filter(
        status=CashSession.STATUS_OPEN,
        opened_by=request.user,
    ).order_by('-opened_at').first()
    products = Product.objects.filter(active=True).order_by('name')

    unpaid_invoices = invoice_totals.exclude(status=PurchaseInvoice.STATUS_PAID)
    open_invoices_total = unpaid_invoices.aggregate(total=Sum('total'))['total'] or Decimal('0.00')
    filter_params = request.GET.copy()
    filter_params.pop('page', None)
    return render(
        request,
        'suppliers/supplier_list.html',
        {
            'suppliers': suppliers,
            'invoices': invoices,
            'invoice_search': invoice_search,
            'invoice_status': invoice_status,
            'invoice_start': invoice_start_value,
            'invoice_end': invoice_end_value,
            'invoice_status_choices': PurchaseInvoice.STATUS_CHOICES,
            'invoice_filter_query': filter_params.urlencode(),
            'open_session': open_session,
            'today': timezone.localdate(),
            'products': products,
            'supplier_count': suppliers.count(),
            'open_invoices_count': unpaid_invoices.count(),
            'open_invoices_total': open_invoices_total,
        },
    )


@role_required(FINANCE_ROLES)
def supplier_edit(request, supplier_id):
    supplier = get_object_or_404(Supplier, id=supplier_id)
    if request.method == 'POST':
        form = SupplierForm(request.POST, instance=supplier)
        if form.is_valid():
            saved_supplier = form.save()
            messages.success(request, f'Fournisseur « {saved_supplier.name} » modifié.')
            return redirect('supplier_list')
    else:
        form = SupplierForm(instance=supplier)

    return render(
        request,
        'suppliers/supplier_form.html',
        {'form': form, 'supplier': supplier},
    )


@role_required(FINANCE_ROLES)
def supplier_invoice_receipt(request, invoice_id):
    invoice = get_object_or_404(PurchaseInvoice, id=invoice_id)
    if not invoice.receipt:
        raise Http404('Aucun justificatif n’est associé à cette facture.')

    try:
        receipt_file = invoice.receipt.open('rb')
    except FileNotFoundError as exc:
        raise Http404('Le fichier justificatif est introuvable.') from exc

    response = FileResponse(
        receipt_file,
        as_attachment=True,
        filename=invoice.receipt.name.rsplit('/', 1)[-1],
        content_type='application/octet-stream',
    )
    response['X-Content-Type-Options'] = 'nosniff'
    return response
