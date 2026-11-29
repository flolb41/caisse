from django.test import TestCase
from django.urls import reverse

from accounts.models import CustomUser
from members.models import Member, MemberLedgerEntry, MemberPayment, Visitor, VisitorVisit
from register.models import CashSession


class MemberManagementTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username='members-admin',
            password='secret123',
            role=CustomUser.RESPONSIBLE,
        )
        self.client.force_login(self.user)

    def test_member_page_renders_members_and_recent_visitors(self):
        member = Member.objects.create(
            member_number='A-100',
            first_name='Alice',
            last_name='Martin',
        )
        visitor = Visitor.objects.create(first_name='Camille', last_name='Dupont')
        VisitorVisit.objects.create(visitor=visitor)

        response = self.client.get(reverse('member_list'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, member.member_number)
        self.assertContains(response, 'Camille Dupont')
        self.assertContains(response, 'Créer une fiche adhérent')

    def test_member_and_visitor_lists_are_paginated_and_keep_search_filter(self):
        Member.objects.bulk_create([
            Member(
                member_number=f'A-{index:03d}',
                first_name='Alice',
                last_name=f'Martin {index:02d}',
            )
            for index in range(27)
        ])
        for index in range(27):
            Visitor.objects.create(
                first_name='Camille',
                last_name=f'Dupont {index:02d}',
            )

        response = self.client.get(
            reverse('member_list'),
            {'q': 'Martin', 'members_page': '2', 'visitors_page': '2'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['members'].paginator.count, 27)
        self.assertEqual(response.context['members'].number, 2)
        self.assertEqual(len(response.context['members']), 2)
        self.assertEqual(response.context['visitors'].paginator.count, 0)
        self.assertContains(response, 'q=Martin')

        response = self.client.get(
            reverse('member_list'),
            {'visitors_page': '2'},
        )

        self.assertEqual(response.context['visitors'].paginator.count, 27)
        self.assertEqual(response.context['visitors'].number, 2)
        self.assertEqual(len(response.context['visitors']), 2)

    def test_member_can_be_created_from_management_page(self):
        response = self.client.post(
            reverse('member_list'),
            {
                'first_name': 'Élodie',
                'last_name': 'Durand',
                'phone': '0612345678',
                'email': 'elodie@example.test',
                'credit_limit': '30.00',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        member = Member.objects.get(first_name='Élodie', last_name='Durand')
        self.assertTrue(member.member_number.startswith('ADH-'))
        self.assertContains(response, member.member_number)

    def test_member_contact_details_can_be_updated(self):
        member = Member.objects.create(
            member_number='A-101',
            first_name='Jean',
            last_name='Petit',
        )

        response = self.client.post(
            reverse('member_edit', args=[member.id]),
            {
                'first_name': 'Jean',
                'last_name': 'Petit',
                'phone': '0600000000',
                'email': 'jean@example.test',
                'credit_limit': '20.00',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        member.refresh_from_db()
        self.assertEqual(member.phone, '0600000000')
        self.assertEqual(member.email, 'jean@example.test')

    def test_cash_payment_reduces_balance_records_ledger_and_updates_cash_session(self):
        member = Member.objects.create(
            member_number='A-102',
            first_name='Maya',
            last_name='Roux',
            current_balance='25.00',
        )
        session = CashSession.objects.create(opened_by=self.user, opened_cash='50.00')

        response = self.client.post(
            reverse('member_payment', args=[member.id]),
            {'amount': '10.00', 'payment_method': MemberPayment.PAYMENT_CASH, 'notes': 'Règlement partiel'},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        member.refresh_from_db()
        session.refresh_from_db()
        payment = MemberPayment.objects.get(member=member)
        self.assertEqual(member.current_balance, 15)
        self.assertEqual(payment.amount, 10)
        self.assertEqual(payment.session_id, session.id)
        self.assertEqual(session.expected_total, 60)
        self.assertTrue(
            MemberLedgerEntry.objects.filter(
                member=member,
                entry_type=MemberLedgerEntry.TYPE_PAYMENT,
                amount='10.00',
            ).exists()
        )

    def test_card_payment_does_not_increase_expected_cash(self):
        member = Member.objects.create(
            member_number='A-103',
            first_name='Noah',
            last_name='Bernard',
            current_balance='20.00',
        )
        session = CashSession.objects.create(opened_by=self.user, opened_cash='40.00')

        self.client.post(
            reverse('member_payment', args=[member.id]),
            {'amount': '5.00', 'payment_method': MemberPayment.PAYMENT_CARD},
            follow=True,
        )

        session.refresh_from_db()
        member.refresh_from_db()
        self.assertEqual(member.current_balance, 15)
        self.assertEqual(session.expected_total, 40)

    def test_payment_cannot_exceed_balance_or_be_recorded_without_open_session(self):
        member = Member.objects.create(
            member_number='A-104',
            first_name='Lina',
            last_name='Morel',
            current_balance='5.00',
        )

        self.client.post(
            reverse('member_payment', args=[member.id]),
            {'amount': '6.00', 'payment_method': MemberPayment.PAYMENT_CASH},
        )
        self.assertFalse(MemberPayment.objects.exists())

        CashSession.objects.create(opened_by=self.user, opened_cash='0.00')
        self.client.post(
            reverse('member_payment', args=[member.id]),
            {'amount': '6.00', 'payment_method': MemberPayment.PAYMENT_CASH},
        )
        self.assertFalse(MemberPayment.objects.exists())
        member.refresh_from_db()
        self.assertEqual(member.current_balance, 5)
