import calendar
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.models import CustomUser
from inventory.models import StockMovement
from members.models import Member, MemberContribution, MemberLedgerEntry, Visitor, VisitorVisit
from products.models import Category, Product
from sales.models import Sale, SaleItem
from .models import CashSession

VISITOR_DAILY_FEE = Decimal('1.00')
ANNUAL_MEMBERSHIP_FEE = Decimal('10.00')
MAX_CASH_AMOUNT = Decimal('99999999.99')
MAX_PRODUCT_QUANTITY = Decimal('9999999.999')


def _cart(request):
    cart = request.session.get('pos_cart', {})
    if not isinstance(cart, dict):
        cart = {}
    request.session['pos_cart'] = cart
    return cart


def _parse_decimal(value, default='0'):
    try:
        return Decimal(str(value or default))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(str(default))


def _parse_cash_amount(value):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    try:
        if (
            not amount.is_finite()
            or amount < 0
            or amount > MAX_CASH_AMOUNT
            or amount != amount.quantize(Decimal('0.01'))
        ):
            return None
    except InvalidOperation:
        return None
    return amount


def _parse_product_quantity(value, allow_zero=False):
    try:
        quantity = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    minimum = Decimal('0') if allow_zero else Decimal('0.001')
    try:
        if (
            not quantity.is_finite()
            or quantity < minimum
            or quantity > MAX_PRODUCT_QUANTITY
            or quantity != quantity.quantize(Decimal('0.001'))
        ):
            return None
    except InvalidOperation:
        return None
    return quantity


def _visitor_name_key(first_name, last_name):
    return ' '.join(f'{first_name} {last_name}'.split()).casefold()


def _one_year_from(day):
    year = day.year + 1
    return day.replace(year=year, day=min(day.day, calendar.monthrange(year, day.month)[1]))


@login_required
def pos_home(request):
    cart = _cart(request)

    if request.method == 'POST':
        action = request.POST.get('action')
        product_id = request.POST.get('product_id')

        if action == 'open_session':
            if CashSession.objects.filter(status=CashSession.STATUS_OPEN, opened_by=request.user).exists():
                messages.error(request, 'Une session de caisse est déjà ouverte.')
            else:
                opening_cash = _parse_cash_amount(request.POST.get('opening_cash', '0'))
                if opening_cash is None:
                    messages.error(
                        request,
                        'Le fond initial doit être positif ou nul, avec deux décimales maximum.',
                    )
                else:
                    CashSession.objects.create(opened_by=request.user, opened_cash=opening_cash)
                    messages.success(request, 'Session de caisse ouverte.')
            return redirect('pos_home')

        if action == 'add_item':
            product = get_object_or_404(Product, id=product_id)
            if not product.active:
                messages.error(request, 'Ce produit est inactif.')
                return redirect('pos_home')
            qty = _parse_product_quantity(request.POST.get('quantity', '1'))
            current_quantity = _parse_product_quantity(
                cart.get(str(product.id), '0'),
                allow_zero=True,
            )
            if qty is None or current_quantity is None or current_quantity + qty > MAX_PRODUCT_QUANTITY:
                messages.error(request, 'La quantité doit être positive et respecter le format prévu (maximum trois décimales).')
                return redirect('pos_home')
            cart[str(product.id)] = str(current_quantity + qty)
            request.session['pos_cart'] = cart
            messages.success(request, f'{product.name} ajouté au panier.')
            return redirect('pos_home')

        if action == 'change_quantity':
            product = get_object_or_404(Product, id=product_id)
            qty = _parse_product_quantity(request.POST.get('quantity', ''), allow_zero=True)
            if qty is None:
                messages.error(request, 'La quantité doit être nulle ou respecter le format prévu (maximum trois décimales).')
                return redirect('pos_home')
            if qty == 0:
                cart.pop(str(product.id), None)
            else:
                cart[str(product.id)] = str(qty)
            request.session['pos_cart'] = cart
            return redirect('pos_home')

        if action == 'remove_item':
            cart.pop(str(product_id), None)
            request.session['pos_cart'] = cart
            return redirect('pos_home')

        if action == 'clear_cart':
            request.session['pos_cart'] = {}
            messages.info(request, 'Panier vidé.')
            return redirect('pos_home')

        if action == 'checkout':
            if not cart:
                messages.error(request, 'Le panier est vide.')
                return redirect('pos_home')

            session = CashSession.objects.filter(status=CashSession.STATUS_OPEN, opened_by=request.user).order_by('-opened_at').first()
            if not session:
                messages.error(request, 'Ouvrez une session de caisse avant de valider une vente.')
                return redirect('pos_home')

            payment_method = request.POST.get('payment_method', Sale.PAYMENT_CASH)
            customer_type = request.POST.get('customer_type', 'visitor')
            member_id = request.POST.get('member_id')
            member = None
            visitor_first_name = (request.POST.get('visitor_first_name') or '').strip()
            visitor_last_name = (request.POST.get('visitor_last_name') or '').strip()
            amount_received = _parse_decimal(request.POST.get('amount_received', '0'))

            if payment_method not in dict(Sale.PAYMENT_CHOICES):
                messages.error(request, 'Sélectionnez un moyen de paiement valide.')
                return redirect('pos_home')
            if payment_method == Sale.PAYMENT_CASH:
                amount_received = _parse_cash_amount(request.POST.get('amount_received', ''))
                if amount_received is None:
                    messages.error(
                        request,
                        'Le montant reçu doit être positif ou nul, avec deux décimales maximum.',
                    )
                    return redirect('pos_home')

            if customer_type == 'member':
                if not member_id:
                    messages.error(request, 'Sélectionnez un adhérent.')
                    return redirect('pos_home')
                member = get_object_or_404(Member, id=member_id, active=True)
            elif customer_type == 'visitor':
                if not visitor_first_name or not visitor_last_name:
                    messages.error(request, 'Saisissez le prénom et le nom du visiteur.')
                    return redirect('pos_home')
            else:
                messages.error(request, 'Sélectionnez un type de client valide.')
                return redirect('pos_home')

            today = timezone.localdate()
            contribution_due = bool(
                member and not member.contribution_valid_until(on_date=today)
            )
            if payment_method == Sale.PAYMENT_DEBT and customer_type != 'member':
                messages.error(request, 'L’ardoise est réservée aux adhérents.')
                return redirect('pos_home')
            if payment_method == Sale.PAYMENT_DEBT and contribution_due:
                messages.error(request, 'La cotisation annuelle doit être réglée avant un paiement en ardoise.')
                return redirect('pos_home')

            product_total = Decimal('0.00')
            sale_lines = []
            for product_id, qty in cart.items():
                product = get_object_or_404(Product, id=product_id)
                if not product.active:
                    messages.error(request, f'Le produit {product.name} est inactif.')
                    return redirect('pos_home')
                qty = _parse_product_quantity(qty)
                if qty is None:
                    messages.error(request, f'La quantité de {product.name} est invalide. Corrigez le panier avant de valider.')
                    return redirect('pos_home')
                line_total = (product.selling_price * qty).quantize(
                    Decimal('0.01'),
                    rounding=ROUND_HALF_UP,
                )
                if line_total > MAX_CASH_AMOUNT:
                    messages.error(request, f'Le montant de la ligne {product.name} dépasse la limite autorisée.')
                    return redirect('pos_home')
                product_total += line_total
                sale_lines.append((product, qty, line_total))

            if not sale_lines:
                messages.error(request, 'Aucun article valide dans le panier.')
                return redirect('pos_home')

            try:
                with transaction.atomic():
                    visitor_visit = None
                    entrance_fee = Decimal('0.00')
                    membership_fee = Decimal('0.00')
                    if member:
                        member = Member.objects.select_for_update().get(pk=member.pk)
                        if not member.contribution_valid_until(on_date=today):
                            membership_fee = ANNUAL_MEMBERSHIP_FEE
                    else:
                        visitor, _ = Visitor.objects.get_or_create(
                            name_key=_visitor_name_key(visitor_first_name, visitor_last_name),
                            defaults={
                                'first_name': visitor_first_name,
                                'last_name': visitor_last_name,
                            },
                        )
                        visitor_visit, _ = VisitorVisit.objects.get_or_create(
                            visitor=visitor,
                            visit_date=today,
                        )
                        visitor_visit = VisitorVisit.objects.select_for_update().get(
                            pk=visitor_visit.pk
                        )
                        if not visitor_visit.entrance_sale_id:
                            entrance_fee = VISITOR_DAILY_FEE

                    total = product_total + entrance_fee + membership_fee
                    if total > MAX_CASH_AMOUNT:
                        messages.error(request, 'Le total de la vente dépasse la limite autorisée.')
                        return redirect('pos_home')
                    if payment_method == Sale.PAYMENT_DEBT and membership_fee:
                        raise ValueError(
                            'La cotisation annuelle doit être réglée avant un paiement en ardoise.'
                        )
                    if payment_method == Sale.PAYMENT_CASH:
                        if amount_received < total:
                            raise ValueError(
                                f'Montant insuffisant : {total:.2f} € sont nécessaires '
                                'avec les frais applicables.'
                            )
                    elif payment_method == Sale.PAYMENT_DEBT:
                        if member.current_balance + product_total > member.credit_limit:
                            raise ValueError(
                                f'La limite d’ardoise de {member.first_name} '
                                f'{member.last_name} est dépassée.'
                            )
                        amount_received = total
                    else:
                        amount_received = total

                    change = max(Decimal('0.00'), amount_received - total)
                    sale = Sale.objects.create(
                        session=session,
                        cashier=request.user,
                        payment_method=payment_method,
                        total=total,
                        entrance_fee=entrance_fee,
                        membership_fee=membership_fee,
                        amount_received=amount_received,
                        change=change,
                        member=member,
                        visitor_visit=visitor_visit,
                    )

                    for product, qty, line_total in sale_lines:
                        if product.stock_quantity < qty:
                            raise ValueError(f'Le stock de {product.name} est insuffisant.')
                        product.stock_quantity = product.stock_quantity - qty
                        product.save(update_fields=['stock_quantity'])

                        SaleItem.objects.create(
                            sale=sale,
                            product=product,
                            quantity=qty,
                            unit_price=product.selling_price,
                            line_total=line_total,
                        )
                        StockMovement.objects.create(
                            product=product,
                            quantity=-qty,
                            movement_type=StockMovement.MOVEMENT_SALE,
                            user=request.user,
                            notes=f'Vente {sale.sale_number}',
                            reference=sale.sale_number,
                        )

                    if membership_fee:
                        MemberContribution.objects.create(
                            member=member,
                            sale=sale,
                            amount=membership_fee,
                            valid_until=_one_year_from(today),
                        )
                    if entrance_fee:
                        visitor_visit.entrance_sale = sale
                        visitor_visit.save(update_fields=['entrance_sale'])

                    if payment_method == Sale.PAYMENT_DEBT:
                        member = sale.member
                        member.current_balance = member.current_balance + total
                        member.save(update_fields=['current_balance'])
                        MemberLedgerEntry.objects.create(
                            member=member,
                            amount=total,
                            entry_type=MemberLedgerEntry.TYPE_DEBIT,
                            description=f'Consommation vente {sale.sale_number}',
                            performed_by=request.user,
                        )

                    session.refresh_from_db()
                    session.recalculate_expected_total()
                    session.save(update_fields=['expected_total'])

            except ValueError as exc:
                messages.error(request, str(exc))
                return redirect('pos_home')

            request.session['pos_cart'] = {}
            messages.success(request, f'Vente enregistrée {sale.sale_number}.')
            return redirect('pos_home')

        if action == 'close_session':
            current_session = CashSession.objects.filter(status=CashSession.STATUS_OPEN, opened_by=request.user).order_by('-opened_at').first()
            if not current_session:
                messages.error(request, 'Aucune session ouverte à clôturer.')
                return redirect('pos_home')

            actual_cash = _parse_cash_amount(request.POST.get('actual_cash', ''))
            if actual_cash is None:
                messages.error(
                    request,
                    'L’encaisse réelle doit être positive ou nulle, avec deux décimales maximum.',
                )
                return redirect('pos_home')
            notes = (request.POST.get('notes') or '').strip()
            if current_session.close_session(request.user, actual_cash, notes):
                messages.success(request, f'Session de caisse clôturée. Écart : {current_session.difference:.2f} €.')
            else:
                messages.info(request, 'Cette session est déjà clôturée.')
            return redirect('pos_home')

    categories = Category.objects.all().order_by('name')
    products = Product.objects.filter(active=True).select_related('category').order_by('category__name', 'name')
    current_session = CashSession.objects.filter(status=CashSession.STATUS_OPEN, opened_by=request.user).order_by('-opened_at').first()
    today = timezone.localdate()
    members = Member.objects.filter(active=True).order_by('last_name', 'first_name')
    member_options = []
    for member in members:
        valid_until = member.contribution_valid_until(on_date=today)
        member_options.append({
            'member': member,
            'valid_until': valid_until,
            'contribution_due': not bool(valid_until),
        })

    cart_items = []
    total = Decimal('0.00')
    for product_id, qty in cart.items():
        product = Product.objects.filter(id=product_id).first()
        if product is None:
            continue
        qty_decimal = _parse_decimal(qty)
        if qty_decimal <= 0:
            continue
        line_total = product.selling_price * qty_decimal
        total += line_total
        cart_items.append({'product': product, 'quantity': qty_decimal, 'line_total': line_total})

    context = {
        'categories': categories,
        'products': products,
        'cart_items': cart_items,
        'cart_total': total,
        'current_session': current_session,
        'member_options': member_options,
        'annual_membership_fee': ANNUAL_MEMBERSHIP_FEE,
        'visitor_estimate': total + VISITOR_DAILY_FEE,
        'sessions': CashSession.objects.select_related('opened_by').order_by('-opened_at')[:8],
    }
    return render(request, 'register/pos_home.html', context)
