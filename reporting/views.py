from decimal import Decimal

from django.db.models import Avg, Sum
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from accounts.permissions import FINANCE_ROLES, role_required
from register.models import CashSession
from sales.models import Sale
from suppliers.models import PurchaseInvoice

try:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import (
        Paragraph,
        Spacer,
        Table,
        TableStyle,
    )
    REPORTLAB_AVAILABLE = True
except ImportError:
    REPORTLAB_AVAILABLE = False


def _report_data(today):
    """Calcule les données communes du rapport de caisse pour une date donnée."""
    sales = Sale.objects.filter(
        sale_date__date=today,
        status=Sale.STATUS_VALIDATED,
    )

    cash_total = sales.filter(payment_method=Sale.PAYMENT_CASH).aggregate(total=Sum('total'))['total'] or Decimal('0.00')
    card_total = sales.filter(payment_method=Sale.PAYMENT_CARD).aggregate(total=Sum('total'))['total'] or Decimal('0.00')
    debt_total = sales.filter(payment_method=Sale.PAYMENT_DEBT).aggregate(total=Sum('total'))['total'] or Decimal('0.00')
    gift_card_total = sales.filter(payment_method=Sale.PAYMENT_GIFT_CARD).aggregate(total=Sum('total'))['total'] or Decimal('0.00')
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

    total_encaissé = cash_total + card_total + debt_total + gift_card_total

    return {
        'sales': sales,
        'cash_total': cash_total,
        'card_total': card_total,
        'debt_total': debt_total,
        'gift_card_total': gift_card_total,
        'total_encaissé': total_encaissé,
        'sales_count': sales_count,
        'average_ticket': average_ticket,
        'purchases_count': purchases_today.count(),
        'purchases_total': purchases_total,
        'cash_supplier_payments': cash_supplier_payments,
        'open_sessions': open_sessions,
        'closed_sessions': closed_sessions,
        'session_differences': session_differences,
        'recent_sessions': recent_sessions,
    }


@role_required(FINANCE_ROLES)
def report_overview(request):
    today = timezone.localdate()
    data = _report_data(today)

    return render(
        request,
        'reporting/report_overview.html',
        {
            'sales_count': data['sales_count'],
            'cash_total': data['cash_total'],
            'card_total': data['card_total'],
            'debt_total': data['debt_total'],
            'average_ticket': data['average_ticket'],
            'purchases_count': data['purchases_count'],
            'purchases_total': data['purchases_total'],
            'cash_supplier_payments': data['cash_supplier_payments'],
            'open_sessions': data['open_sessions'],
            'closed_sessions': data['closed_sessions'],
            'session_differences': data['session_differences'],
            'recent_sessions': data['recent_sessions'],
        },
    )


@role_required(FINANCE_ROLES)
def report_pdf(request):
    """Export du rapport de caisse au format PDF."""
    if not REPORTLAB_AVAILABLE:
        return HttpResponse(
            "La bibliothèque reportlab n'est pas installée.",
            status=500,
            content_type="text/plain",
        )

    today = timezone.localdate()
    data = _report_data(today)

    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="rapport-caisse-{today.isoformat()}.pdf"'

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'CustomTitle',
        parent=styles['Title'],
        fontSize=16,
        spaceAfter=12,
        alignment=1,
        textColor=colors.HexColor('#1a3a5c'),
    )
    subtitle_style = ParagraphStyle(
        'CustomSubtitle',
        parent=styles['Normal'],
        fontSize=10,
        alignment=1,
        spaceAfter=20,
    )
    h2_style = ParagraphStyle(
        'CustomH2',
        parent=styles['Heading2'],
        fontSize=12,
        spaceBefore=16,
        spaceAfter=8,
        textColor=colors.HexColor('#1a3a5c'),
    )
    cell_style = ParagraphStyle(
        'Cell',
        parent=styles['Normal'],
        fontSize=9,
        leading=11,
    )
    cell_bold = ParagraphStyle(
        'CellBold',
        parent=cell_style,
        fontName='Helvetica-Bold',
    )
    header_cell_style = ParagraphStyle(
        'HeaderCell',
        parent=cell_bold,
        textColor=colors.white,
    )
    footer_style = ParagraphStyle(
        'Footer',
        parent=styles['Normal'],
        fontSize=8,
        textColor=colors.grey,
        alignment=1,
    )

    doc_elements = []
    doc_elements.append(Paragraph('Café Kifon', title_style))
    doc_elements.append(Paragraph(
        f'Rapport de caisse — {today.strftime("%d/%m/%Y")}', subtitle_style
    ))

    # --- Sommaire ---
    doc_elements.append(Paragraph('Sommaire de la journée', h2_style))
    summary_data = [
        [Paragraph('Ventes', cell_bold), Paragraph(str(data['sales_count']), cell_style)],
        [Paragraph('Total encaissé', cell_bold), Paragraph(f'{data["total_encaissé"]:.2f} €', cell_style)],
        [Paragraph('Espèces', cell_bold), Paragraph(f'{data["cash_total"]:.2f} €', cell_style)],
        [Paragraph('Carte bancaire', cell_bold), Paragraph(f'{data["card_total"]:.2f} €', cell_style)],
        [Paragraph('Ardoise', cell_bold), Paragraph(f'{data["debt_total"]:.2f} €', cell_style)],
        [Paragraph('Carte cadeau', cell_bold), Paragraph(f'{data["gift_card_total"]:.2f} €', cell_style)],
        [Paragraph('Ticket moyen', cell_bold), Paragraph(f'{data["average_ticket"]:.2f} €', cell_style)],
        [Paragraph('Achats fournisseurs', cell_bold), Paragraph(f'{data["purchases_total"]:.2f} €', cell_style)],
        [Paragraph('Sessions ouvertes', cell_bold), Paragraph(str(data['open_sessions']), cell_style)],
        [Paragraph('Sessions clôturées', cell_bold), Paragraph(str(data['closed_sessions']), cell_style)],
        [Paragraph('Écart total', cell_bold), Paragraph(f'{data["session_differences"]:.2f} €', cell_style)],
    ]
    summary_table = Table(summary_data, colWidths=[6 * cm, 4 * cm])
    summary_table.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#eef2f7')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))
    doc_elements.append(summary_table)
    doc_elements.append(Spacer(1, 20))

    # --- Sessions récentes ---
    doc_elements.append(Paragraph('Dernières sessions de caisse', h2_style))
    session_data = [
        [
            Paragraph('Ouverte le', header_cell_style),
            Paragraph('Ouverte par', header_cell_style),
            Paragraph('Statut', header_cell_style),
            Paragraph('Fond initial', header_cell_style),
            Paragraph('Théorique', header_cell_style),
            Paragraph('Réel', header_cell_style),
            Paragraph('Écart', header_cell_style),
        ]
    ]
    for session in data['recent_sessions']:
        closed_by = (session.closed_by.get_full_name() or session.closed_by.username) if session.closed_by else '—'
        session_data.append([
            Paragraph(session.opened_at.strftime('%d/%m/%Y %H:%M'), cell_style),
            Paragraph(session.opened_by.get_full_name() or session.opened_by.username, cell_style),
            Paragraph(session.get_status_display(), cell_style),
            Paragraph(f'{session.opened_cash:.2f} €', cell_style),
            Paragraph(f'{session.expected_total:.2f} €', cell_style),
            Paragraph(f'{session.actual_total:.2f} €', cell_style),
            Paragraph(f'{session.difference:.2f} €', cell_style),
        ])
    session_table = Table(session_data, colWidths=[2.6 * cm, 3.2 * cm, 1.8 * cm, 2.2 * cm, 2.2 * cm, 2.2 * cm, 2.2 * cm])
    session_table.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1a3a5c')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f4f6f9')]),
    ]))
    doc_elements.append(session_table)
    doc_elements.append(Spacer(1, 20))

    # --- Pied de page ---
    doc_elements.append(Paragraph(
        f'Généré le {timezone.now().strftime("%d/%m/%Y %H:%M")} — Bar Associatif',
        footer_style,
    ))

    doc = SimpleDocTemplate(
        response,
        pagesize=A4,
        leftMargin=2 * cm,
        rightMargin=2 * cm,
        topMargin=2 * cm,
        bottomMargin=2 * cm,
        title=f'Rapport de caisse - {today.isoformat()}',
        author='Café Kifon',
    )
    doc.build(doc_elements)
    return response
