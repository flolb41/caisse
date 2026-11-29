from django import forms

from .models import Event


class EventForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = [
            'name',
            'description',
            'start_date',
            'end_date',
            'responsible',
            'ticket_price',
            'active',
        ]
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3}),
            'start_date': forms.DateTimeInput(
                attrs={'type': 'datetime-local'},
                format='%Y-%m-%dT%H:%M',
            ),
            'end_date': forms.DateTimeInput(
                attrs={'type': 'datetime-local'},
                format='%Y-%m-%dT%H:%M',
            ),
            'ticket_price': forms.NumberInput(attrs={'min': '0', 'step': '0.01'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        datetime_format = '%Y-%m-%dT%H:%M'
        self.fields['start_date'].input_formats = [datetime_format]
        self.fields['end_date'].input_formats = [datetime_format]

    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get('start_date')
        end_date = cleaned_data.get('end_date')
        if start_date and end_date and end_date <= start_date:
            self.add_error('end_date', 'La fin de l’événement doit être après son début.')
        return cleaned_data

    def clean_ticket_price(self):
        ticket_price = self.cleaned_data['ticket_price']
        if ticket_price < 0:
            raise forms.ValidationError('Le prix du billet ne peut pas être négatif.')
        return ticket_price
