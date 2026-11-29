from django import forms

from .models import Supplier


class SupplierForm(forms.ModelForm):
    class Meta:
        model = Supplier
        fields = ['name', 'phone', 'email', 'address', 'notes']
        labels = {
            'name': 'Nom',
            'phone': 'Téléphone',
            'email': 'Email',
            'address': 'Adresse',
            'notes': 'Notes',
        }
        widgets = {
            'address': forms.Textarea(attrs={'rows': 2}),
            'notes': forms.Textarea(attrs={'rows': 2}),
        }

    def clean_name(self):
        name = self.cleaned_data['name'].strip()
        if not name:
            raise forms.ValidationError('Le nom du fournisseur est obligatoire.')
        return name
