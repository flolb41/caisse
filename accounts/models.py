from django.contrib.auth.models import AbstractUser
from django.db import models


class CustomUser(AbstractUser):
    ADMINISTRATOR = 'administrator'
    RESPONSIBLE = 'responsible'
    VOLUNTEER = 'volunteer'
    TREASURER = 'treasurer'

    ROLE_CHOICES = [
        (ADMINISTRATOR, 'Administrateur'),
        (RESPONSIBLE, 'Responsable'),
        (VOLUNTEER, 'Bénévole'),
        (TREASURER, 'Trésorier'),
    ]

    role = models.CharField(max_length=30, choices=ROLE_CHOICES, default=VOLUNTEER)
    phone = models.CharField(max_length=30, blank=True, default='')
    avatar_color = models.CharField(max_length=7, default='#2a9d8f')

    def __str__(self):
        return self.get_full_name() or self.username
