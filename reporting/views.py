from decimal import Decimal

from django.db.models import Avg, Sum
from django.shortcuts import render
from django.utils import timezone

from accounts.permissions import FINANCE_ROLES, role_required
from register.models import CashSession
from sales.models import Sale
from suppliers.models import PurchaseInvoice


@role_required(FINANCE_ROLES)
def report_overview(request):
    today = timezone.localdate()
    sales = Sale.objects.filter(
        sale_date__date=today,
        status=Sale.STATUS_VALIDATED,
    )

    cash_total = sales.filter(payment_method=Sale.PAYMENT_CASH).aggregate(total=Sum('total'))['total'] or Decimal('0.00')
    card_total = sales.filter(payment_method=Sale.PAYMENT_CARD).aggregate(total=Sum('total'))['total'] or Decimal('0.00')
    debt_total = sales.filter(payment_method=Sale.PAYMENT_DEBT).aggregate(total=Sum('total'))['total'] or Decimal('0.00')
    sales_count = sales.count()
    average_ticket = sales.aggregate(avg=Avg('total'))['avg'] or Decimal('0.00')

    purchases_today = PurchaseInvoice.objects.filter(issue_date=today)
    purchases_total = purchases_today.aggregate(total=Sum('total'))['total'] or Decimal('0.00')
    cash_supplier_payments = PurchaseInvoice.objects.filter(
        status=PurchaseInvoice.STATUS_PAID,
        paid_date=today,
        payment_method=PurchaseInvoice.PAYMENT_CASH,
    ).aggregate(total=Sum('total'))['total'] or Decimal('0.00')

    open_sessions = CashSession.objects.filter(status=CashSession.STATUS_OPEN).count()
    closed_sessions = CashSession.objects.filter(status=CashSession.STATUS_CLOSED).count()
    session_differences = CashSession.objects.filter(status=CashSession.STATUS_CLOSED).aggregate(total=Sum('difference'))['total'] or Decimal('0.00')

    recent_sessions = CashSession.objects.select_related('opened_by', 'closed_by').order_by('-opened_at')[:10]

    return render(
        request,
        'reporting/report_overview.html',
        {
            'sales_count': sales_count,
            'cash_total': cash_total,
            'card_total': card_total,
            'debt_total': debt_total,
            'average_ticket': average_ticket,
            'purchases_count': purchases_today.count(),
            'purchases_total': purchases_total,
            'cash_supplier_payments': cash_supplier_payments,
            'open_sessions': open_sessions,
            'closed_sessions': closed_sessions,
            'session_differences': session_differences,
            'recent_sessions': recent_sessions,
        },
    )
