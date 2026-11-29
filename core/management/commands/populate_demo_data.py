from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from accounts.models import CustomUser
from products.models import Category, Product
from inventory.models import StockMovement
from members.models import Member
from events.models import Event
from suppliers.models import Supplier, PurchaseInvoice
from accounting.models import FinancialEntry


class Command(BaseCommand):
    help = "Populate the bar database with demo data"

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('Les données de démonstration sont interdites lorsque DEBUG est désactivé.')

        user, created = CustomUser.objects.get_or_create(
            username='admin',
            defaults={
                'email': 'admin@bar.local',
                'role': CustomUser.ADMINISTRATOR,
                'first_name': 'Admin',
                'last_name': 'Bar',
                'is_staff': True,
                'is_superuser': True,
            },
        )
        if created:
            user.set_unusable_password()
            user.save(update_fields=['password'])

        beer, _ = Category.objects.get_or_create(name='Bières', slug='bieres')
        soft, _ = Category.objects.get_or_create(name='Softs', slug='softs')
        food, _ = Category.objects.get_or_create(name='Snacks', slug='snacks')

        Product.objects.get_or_create(
            name='Bière Blonde',
            defaults={
                'category': beer,
                'description': 'Pils locale',
                'selling_price': 4.50,
                'purchase_price': 2.20,
                'unit': 'bouteille',
                'stock_quantity': 30,
                'alert_threshold': 10,
            },
        )
        Product.objects.get_or_create(
            name='Eau minérale',
            defaults={
                'category': soft,
                'description': 'Eau plate 50 cl',
                'selling_price': 2.50,
                'purchase_price': 1.00,
                'unit': 'unite',
                'stock_quantity': 45,
                'alert_threshold': 12,
            },
        )
        Product.objects.get_or_create(
            name='Chips',
            defaults={
                'category': food,
                'description': 'Snack salé',
                'selling_price': 3.00,
                'purchase_price': 1.20,
                'unit': 'unite',
                'stock_quantity': 20,
                'alert_threshold': 5,
            },
        )

        member, _ = Member.objects.get_or_create(
            member_number='A-001',
            defaults={'first_name': 'Alice', 'last_name': 'Martin', 'phone': '0612345678', 'credit_limit': 50},
        )

        Event.objects.get_or_create(
            name='Soirée associative',
            defaults={'description': 'Concert local', 'start_date': timezone.now(), 'end_date': timezone.now(), 'responsible': 'Michel'}
        )

        supplier, _ = Supplier.objects.get_or_create(name='Fournisseur local', defaults={'email': 'fournisseur@bar.local'})
        PurchaseInvoice.objects.get_or_create(
            invoice_number='FAC-2025-001',
            defaults={'supplier': supplier, 'issue_date': timezone.now().date(), 'subtotal': 120, 'vat': 20, 'total': 140, 'status': 'open'}
        )

        StockMovement.objects.get_or_create(
            product=Product.objects.first(),
            quantity=10,
            movement_type='in',
            user=user,
            notes='Stock initial',
        )
        FinancialEntry.objects.get_or_create(
            description='Vente du jour',
            entry_date=timezone.now().date(),
            amount=120,
            category='revenue',
            source='cash',
        )
        self.stdout.write(self.style.SUCCESS('Données de démonstration créées.'))
