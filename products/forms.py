from django import forms

from .models import Product


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = [
            'category',
            'name',
            'description',
            'size_or_content',
            'photo',
            'selling_price',
            'purchase_price',
            'unit',
            'stock_quantity',
            'alert_threshold',
            'barcode',
            'active',
        ]
        widgets = {
            'description': forms.Textarea(attrs={'rows': 3}),
            'photo': forms.ClearableFileInput(attrs={'accept': 'image/*'}),
        }

    def clean_selling_price(self):
        value = self.cleaned_data['selling_price']
        if value < 0:
            raise forms.ValidationError('Le prix de vente ne peut pas être négatif.')
        return value

    def clean_purchase_price(self):
        value = self.cleaned_data['purchase_price']
        if value < 0:
            raise forms.ValidationError("Le prix d'achat ne peut pas être négatif.")
        return value

    def clean_stock_quantity(self):
        value = self.cleaned_data['stock_quantity']
        if value < 0:
            raise forms.ValidationError('Le stock ne peut pas être négatif.')
        return value

    def clean_alert_threshold(self):
        value = self.cleaned_data['alert_threshold']
        if value < 0:
            raise forms.ValidationError("Le seuil d'alerte ne peut pas être négatif.")
        return value
