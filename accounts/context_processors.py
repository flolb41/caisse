from .permissions import FINANCE_ROLES, MANAGEMENT_ROLES, has_role


def application_permissions(request):
    if not request.user.is_authenticated:
        return {}

    can_manage = has_role(request.user, MANAGEMENT_ROLES)
    can_manage_finances = has_role(request.user, FINANCE_ROLES)
    application_navigation = [
        ('dashboard', 'Tableau de bord'),
        ('pos_home', 'Caisse'),
        ('product_list', 'Produits'),
        ('stock_overview', 'Stocks'),
        ('member_list', 'Adhérents'),
        ('sale_list', 'Ventes'),
        ('event_list', 'Événements'),
    ]
    if can_manage_finances:
        application_navigation.extend(
            [
                ('supplier_list', 'Fournisseurs'),
                ('financial_overview', 'Comptabilité'),
                ('report_overview', 'Rapports'),
            ]
        )

    return {
        'can_manage_catalog': can_manage,
        'can_manage_stock': can_manage,
        'can_manage_members': can_manage,
        'can_manage_events': can_manage,
        'can_manage_suppliers': can_manage_finances,
        'can_manage_finances': can_manage_finances,
        'can_cancel_sales': can_manage_finances,
        'can_view_finances': can_manage_finances,
        'application_navigation': application_navigation,
    }
