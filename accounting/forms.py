from django import forms

from .models import FinancialEntry


class FinancialEntryForm(forms.ModelForm):
    class Meta:
        model = FinancialEntry
        fields = ['entry_date', 'category', 'description', 'amount', 'source']
        labels = {
            'entry_date': 'Date',
            'category': 'Type d’écriture',
            'description': 'Libellé',
            'amount': 'Montant (€)',
            'source': 'Origine / référence',
        }
        widgets = {
            'entry_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def clean_amount(self):
        amount = self.cleaned_data['amount']
        if amount <= 0:
            raise forms.ValidationError('Le montant doit être supérieur à zéro.')
        return amount
