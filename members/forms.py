from django import forms

from .models import Member, MemberPayment


class MemberForm(forms.ModelForm):
    class Meta:
        model = Member
        fields = ['first_name', 'last_name', 'phone', 'email', 'credit_limit']
        labels = {
            'first_name': 'Prénom',
            'last_name': 'Nom',
            'phone': 'Téléphone',
            'email': 'Adresse e-mail',
            'credit_limit': 'Plafond d’ardoise (€)',
        }


class MemberPaymentForm(forms.Form):
    amount = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=0.01,
        label='Montant réglé (€)',
    )
    payment_method = forms.ChoiceField(
        choices=MemberPayment.PAYMENT_CHOICES,
        label='Mode de règlement',
    )
    notes = forms.CharField(
        max_length=200,
        required=False,
        label='Note',
    )
