from datetime import datetime
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import CustomUser
from events.models import Event


class EventPageTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            username='event-manager',
            password='secret123',
            role=CustomUser.RESPONSIBLE,
        )
        self.client.force_login(self.user)

    def event_payload(self, **overrides):
        payload = {
            'name': 'Concert associatif',
            'description': 'Concert de quartier',
            'start_date': '2026-12-10T18:00',
            'end_date': '2026-12-10T22:00',
            'responsible': 'Camille',
            'ticket_price': '5.00',
            'active': 'on',
        }
        payload.update(overrides)
        return payload

    def test_event_page_renders_and_creates_event(self):
        response = self.client.get(reverse('event_list'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Agenda des événements')
        self.assertContains(response, 'Nouvel événement')

        response = self.client.post(
            reverse('event_add'),
            self.event_payload(),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        event = Event.objects.get(name='Concert associatif')
        self.assertEqual(event.responsible, 'Camille')
        self.assertEqual(event.ticket_price, Decimal('5.00'))
        self.assertContains(response, 'Événement « Concert associatif » créé.')

    def test_event_form_rejects_end_before_start(self):
        response = self.client.post(
            reverse('event_list'),
            self.event_payload(
                start_date='2026-12-10T22:00',
                end_date='2026-12-10T18:00',
            ),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Event.objects.exists())
        self.assertContains(response, 'La fin de l’événement doit être après son début.')

    def test_event_form_rejects_negative_ticket_price(self):
        response = self.client.post(
            reverse('event_list'),
            self.event_payload(ticket_price='-1.00'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Event.objects.exists())
        self.assertContains(response, 'Le prix du billet ne peut pas être négatif.')

    def test_event_list_searches_filters_and_paginates(self):
        events = [
            Event(
                name=f'Concert {index:02d}',
                description='Musique locale',
                start_date=timezone.make_aware(datetime(2026, 12, 10, 18, 0)),
                end_date=timezone.make_aware(datetime(2026, 12, 10, 20, 0)),
                responsible='Camille',
                active=index < 26,
            )
            for index in range(27)
        ]
        Event.objects.bulk_create(events)

        response = self.client.get(
            reverse('event_list'),
            {'q': 'Concert', 'active': 'inactive', 'page': '2'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['page_obj'].paginator.count, 1)
        self.assertEqual(response.context['page_obj'].number, 1)
        self.assertEqual(len(response.context['events']), 1)
        self.assertEqual(response.context['events'][0].name, 'Concert 26')

        response = self.client.get(reverse('event_list'), {'q': 'Camille', 'page': '2'})
        self.assertEqual(response.context['page_obj'].paginator.count, 27)
        self.assertEqual(response.context['page_obj'].number, 2)
        self.assertEqual(len(response.context['events']), 2)
        self.assertContains(response, 'q=Camille')

    def test_event_can_be_edited(self):
        event = Event.objects.create(
            name='Ancien nom',
            start_date=timezone.make_aware(datetime(2026, 12, 10, 18, 0)),
            end_date=timezone.make_aware(datetime(2026, 12, 10, 20, 0)),
            ticket_price=Decimal('0.00'),
        )

        response = self.client.post(
            reverse('event_edit', args=[event.id]),
            self.event_payload(name='Nouvel événement'),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        event.refresh_from_db()
        self.assertEqual(event.name, 'Nouvel événement')
        self.assertContains(response, 'Événement « Nouvel événement » modifié.')

    def test_event_pages_require_login(self):
        self.client.logout()

        response = self.client.get(reverse('event_list'))

        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response['Location'])
