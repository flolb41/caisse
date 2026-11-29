from django.contrib.auth.forms import UserCreationForm

from .models import CustomUser


class FirstRunSetupForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = CustomUser
        fields = ('username', 'email')

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = CustomUser.ADMINISTRATOR
        user.is_staff = True
        user.is_superuser = True
        if commit:
            user.save()
        return user
