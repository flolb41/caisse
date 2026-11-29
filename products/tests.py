from decimal import Decimal
from io import BytesIO
from tempfile import TemporaryDirectory

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.test import TestCase
from django.urls import reverse

from accounts.models import CustomUser
from inventory.models import StockMovement
from products.models import Category, Product
from PIL import Image


class ProductModelTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username='catalogue',
            password='secret123',
            role=CustomUser.RESPONSIBLE,
        )
        self.category = Category.objects.create(name='Bières', slug='bieres')
        self.client.force_login(self.user)

    def test_product_creation(self):
        product = Product.objects.create(
            category=self.category,
            name='Bière Blonde',
            selling_price=Decimal('4.50'),
            purchase_price=Decimal('2.20'),
            unit='bouteille',
        )
        self.assertEqual(str(product), 'Bière Blonde')

    def test_create_product_with_photo_and_content_size(self):
        image_buffer = BytesIO()
        Image.new('RGB', (1, 1), color='red').save(image_buffer, format='PNG')
        image = SimpleUploadedFile(
            'biere.png',
            image_buffer.getvalue(),
            content_type='image/png',
        )
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            response = self.client.post(
                reverse('product_add'),
                {
                    'category': self.category.id,
                    'name': 'Bière Blonde',
                    'size_or_content': '33 cl',
                    'photo': image,
                    'selling_price': '4.50',
                    'purchase_price': '2.20',
                    'unit': 'bouteille',
                    'stock_quantity': '10',
                    'alert_threshold': '2',
                    'barcode': '',
                    'active': 'on',
                },
                follow=True,
            )

            self.assertEqual(response.status_code, 200)
            product = Product.objects.get(name='Bière Blonde')
            self.assertEqual(product.size_or_content, '33 cl')
            self.assertTrue(product.photo.name.startswith('products/'))

    def test_creating_product_records_initial_stock_movement(self):
        response = self.client.post(
            reverse('product_add'),
            {
                'category': self.category.id,
                'name': 'Limonade',
                'selling_price': '2.50',
                'purchase_price': '1.00',
                'unit': 'bouteille',
                'stock_quantity': '10',
                'alert_threshold': '2',
                'barcode': '',
                'active': 'on',
            },
        )

        self.assertRedirects(response, reverse('product_list'))
        product = Product.objects.get(name='Limonade')
        movement = StockMovement.objects.get(product=product)
        self.assertEqual(movement.quantity, Decimal('10'))
        self.assertEqual(movement.movement_type, StockMovement.MOVEMENT_ADJUSTMENT)
        self.assertEqual(movement.reference, 'product_edit')
        self.assertEqual(movement.user, self.user)

    def test_updating_product_records_signed_stock_movement(self):
        product = Product.objects.create(
            category=self.category,
            name='Limonade',
            selling_price=Decimal('2.50'),
            stock_quantity=Decimal('10'),
        )

        response = self.client.post(
            reverse('product_edit', args=[product.id]),
            {
                'category': self.category.id,
                'name': product.name,
                'selling_price': '2.50',
                'purchase_price': '0.00',
                'unit': 'unite',
                'stock_quantity': '7',
                'alert_threshold': '0',
                'barcode': '',
                'active': 'on',
            },
        )

        self.assertRedirects(response, reverse('product_list'))
        movement = StockMovement.objects.get(product=product)
        self.assertEqual(movement.quantity, Decimal('-3'))
        self.assertEqual(Product.objects.get(id=product.id).stock_quantity, Decimal('7'))

    def test_product_form_rejects_negative_stock_and_prices(self):
        for field, value in (('stock_quantity', '-1'), ('selling_price', '-1.00')):
            with self.subTest(field=field):
                data = {
                    'category': self.category.id,
                    'name': f'Produit {field}',
                    'selling_price': '2.50',
                    'purchase_price': '1.00',
                    'unit': 'unite',
                    'stock_quantity': '1',
                    'alert_threshold': '0',
                    'barcode': '',
                    'active': 'on',
                }
                data[field] = value
                response = self.client.post(reverse('product_add'), data)

                self.assertEqual(response.status_code, 200)
                self.assertFalse(Product.objects.filter(name=data['name']).exists())
                self.assertFalse(StockMovement.objects.exists())

    def test_catalogue_and_pos_show_product_content_size(self):
        Product.objects.create(
            category=self.category,
            name='Bière Blonde',
            size_or_content='33 cl',
            selling_price=Decimal('4.50'),
        )

        catalogue = self.client.get(reverse('product_list'))
        pos = self.client.get(reverse('pos_home'))

        self.assertContains(catalogue, '33 cl')
        self.assertContains(pos, '33 cl')

    def test_accented_product_text_is_rendered_as_utf8(self):
        Product.objects.create(
            category=self.category,
            name='Eau minérale',
            selling_price=Decimal('2.50'),
        )

        response = self.client.get(reverse('product_list'))

        self.assertEqual(response.charset, 'utf-8')
        self.assertContains(response, 'Eau minérale')
        self.assertIn('Eau minérale'.encode('utf-8'), response.content)

    def test_product_list_searches_barcode_and_filters_category_and_status(self):
        matching = Product.objects.create(
            category=self.category,
            name='Bière sans alcool',
            barcode='123456',
            size_or_content='33 cl',
            selling_price=Decimal('3.50'),
            active=True,
        )
        inactive = Product.objects.create(
            category=self.category,
            name='Bière saisonnière',
            barcode='654321',
            selling_price=Decimal('4.00'),
            active=False,
        )
        other_category = Category.objects.create(name='Softs', slug='softs')
        Product.objects.create(
            category=other_category,
            name='Limonade',
            barcode='123000',
            selling_price=Decimal('2.50'),
            active=True,
        )

        response = self.client.get(
            reverse('product_list'),
            {
                'q': '123',
                'category': self.category.id,
                'active': 'active',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['products']), [matching])
        self.assertNotContains(response, inactive.name)

    def test_product_list_searches_product_size(self):
        product = Product.objects.create(
            category=self.category,
            name='Jus pomme',
            size_or_content='1 litre',
            selling_price=Decimal('2.50'),
        )

        response = self.client.get(reverse('product_list'), {'q': 'litre'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['products']), [product])

    def test_product_list_paginates_catalogue(self):
        Product.objects.bulk_create([
            Product(
                category=self.category,
                name=f'Produit {index:02d}',
                selling_price=Decimal('1.00'),
            )
            for index in range(27)
        ])

        first_page = self.client.get(reverse('product_list'))
        second_page = self.client.get(reverse('product_list'), {'page': '2'})

        self.assertEqual(first_page.context['page_obj'].paginator.count, 27)
        self.assertEqual(len(first_page.context['products']), 25)
        self.assertEqual(second_page.context['page_obj'].number, 2)
        self.assertEqual(len(second_page.context['products']), 2)

    def test_category_can_be_created_with_generated_slug_and_edited(self):
        response = self.client.post(
            reverse('category_list'),
            {'name': 'Boissons chaudes', 'slug': ''},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        category = Category.objects.get(name='Boissons chaudes')
        self.assertEqual(category.slug, 'boissons-chaudes')
        self.assertContains(response, 'Boissons chaudes')

        response = self.client.post(
            reverse('category_edit', args=[category.pk]),
            {'name': 'Boissons chaudes et froides', 'slug': 'boissons'},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        category.refresh_from_db()
        self.assertEqual(category.name, 'Boissons chaudes et froides')
        self.assertEqual(category.slug, 'boissons')
        self.assertContains(response, 'Boissons chaudes et froides')

    def test_duplicate_category_slug_is_rejected(self):
        response = self.client.post(
            reverse('category_list'),
            {'name': 'Autre catégorie', 'slug': self.category.slug},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Category.objects.filter(name='Autre catégorie').exists())
        self.assertContains(response, 'slug')
