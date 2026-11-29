from django.test import TestCase, override_settings
from django.urls import reverse

from .models import CustomUser
from sales.models import Sale


class RoleAccessTests(TestCase):
    @override_settings(
        ANDROID_STANDALONE=True,
        ANDROID_INITIAL_SETUP_TOKEN='test-setup-token',
    )
    def test_initial_setup_creates_the_first_administrator_only_once(self):
        response = self.client.post(
            f"{reverse('initial_setup')}?token=test-setup-token",
            {
                'username': 'local-admin',
                'email': 'admin@example.org',
                'password1': 'very-safe-local-password-42',
                'password2': 'very-safe-local-password-42',
                'setup_token': 'test-setup-token',
            },
        )

        self.assertRedirects(response, reverse('dashboard'))
        admin_user = CustomUser.objects.get(username='local-admin')
        self.assertTrue(admin_user.is_superuser)
        self.assertEqual(admin_user.role, CustomUser.ADMINISTRATOR)
        self.assertTrue(response.wsgi_request.user.is_authenticated)
        self.assertRedirects(
            self.client.get(reverse('initial_setup'), {'token': 'test-setup-token'}),
            reverse('login'),
        )

    def test_initial_setup_is_disabled_outside_standalone_mode(self):
        response = self.client.get(reverse('initial_setup'))
        self.assertEqual(response.status_code, 404)

    @override_settings(
        ANDROID_STANDALONE=True,
        ANDROID_INITIAL_SETUP_TOKEN='test-setup-token',
    )
    def test_initial_setup_form_renders_before_first_account_exists(self):
        response = self.client.get(reverse('initial_setup'), {'token': 'test-setup-token'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Première configuration')
        self.assertContains(response, 'name="setup_token"')

    def test_staff_admin_can_manage_user_roles(self):
        admin_user = CustomUser.objects.create_superuser(
            username='role-admin',
            email='role-admin@example.org',
            password='safe-test-password',
        )
        self.client.force_login(admin_user)

        add_response = self.client.get(reverse('admin:accounts_customuser_add'))
        self.assertEqual(add_response.status_code, 200)
        self.assertContains(add_response, 'name="role"')

        volunteer = CustomUser.objects.create_user(
            username='editable-volunteer',
            password='safe-test-password',
            role=CustomUser.VOLUNTEER,
        )
        edit_response = self.client.get(
            reverse('admin:accounts_customuser_change', args=[volunteer.pk])
        )
        self.assertEqual(edit_response.status_code, 200)
        self.assertContains(edit_response, 'name="role"')

    def test_every_role_can_access_core_operational_read_pages(self):
        page_names = (
            'dashboard',
            'pos_home',
            'product_list',
            'stock_overview',
            'member_list',
            'sale_list',
            'event_list',
        )

        for role, _label in CustomUser.ROLE_CHOICES:
            user = CustomUser.objects.create_user(
                username=f'user-{role}',
                password='safe-test-password',
                role=role,
            )
            self.client.force_login(user)
            for page_name in page_names:
                with self.subTest(role=role, page=page_name):
                    response = self.client.get(reverse(page_name))
                    self.assertEqual(response.status_code, 200)

    def test_volunteer_cannot_access_financial_pages_or_edit_catalog(self):
        volunteer = CustomUser.objects.create_user(
            username='user-volunteer',
            password='safe-test-password',
            role=CustomUser.VOLUNTEER,
        )
        self.client.force_login(volunteer)

        for page_name in ('supplier_list', 'financial_overview', 'report_overview', 'product_add'):
            with self.subTest(page=page_name):
                self.assertEqual(self.client.get(reverse(page_name)).status_code, 403)
        dashboard = self.client.get(reverse('dashboard'))
        self.assertNotContains(dashboard, 'Comptabilité')
        self.assertNotContains(dashboard, 'Factures fournisseurs impayées')

    def test_volunteer_cannot_submit_management_changes(self):
        volunteer = CustomUser.objects.create_user(
            username='volunteer-writes',
            password='safe-test-password',
            role=CustomUser.VOLUNTEER,
        )
        self.client.force_login(volunteer)

        for page_name in ('product_list', 'category_list', 'stock_overview', 'member_list', 'event_list'):
            with self.subTest(page=page_name):
                response = self.client.post(reverse(page_name), {})
                self.assertEqual(response.status_code, 403)
        sale = Sale.objects.create(cashier=volunteer, total='5.00')
        response = self.client.post(
            reverse('cancel_sale', args=[sale.pk]),
            {'cancel_reason': 'Test de permission'},
        )
        self.assertEqual(response.status_code, 403)
        sale.refresh_from_db()
        self.assertEqual(sale.status, Sale.STATUS_VALIDATED)

    def test_treasurer_can_view_finances_but_cannot_manage_catalog(self):
        treasurer = CustomUser.objects.create_user(
            username='user-treasurer',
            password='safe-test-password',
            role=CustomUser.TREASURER,
        )
        self.client.force_login(treasurer)

        for page_name in ('supplier_list', 'financial_overview', 'report_overview'):
            with self.subTest(page=page_name):
                self.assertEqual(self.client.get(reverse(page_name)).status_code, 200)
        self.assertEqual(self.client.get(reverse('product_add')).status_code, 403)
        self.assertEqual(self.client.post(reverse('stock_overview'), {}).status_code, 403)
        sale = Sale.objects.create(cashier=treasurer, total='5.00')
        response = self.client.post(
            reverse('cancel_sale', args=[sale.pk]),
            {'cancel_reason': 'Erreur de caisse'},
        )
        self.assertEqual(response.status_code, 302)
        sale.refresh_from_db()
        self.assertEqual(sale.status, Sale.STATUS_CANCELLED)

    def test_responsible_can_access_management_pages(self):
        responsible = CustomUser.objects.create_user(
            username='user-responsible',
            password='safe-test-password',
            role=CustomUser.RESPONSIBLE,
        )
        self.client.force_login(responsible)

        for page_name in ('product_add', 'category_list', 'financial_overview', 'supplier_list'):
            with self.subTest(page=page_name):
                self.assertEqual(self.client.get(reverse(page_name)).status_code, 200)
