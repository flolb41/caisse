from django import forms
from django.utils.text import slugify

from .models import Category


class CategoryForm(forms.ModelForm):
    slug = forms.CharField(
        required=False,
        label='Identifiant URL',
        max_length=50,
    )

    class Meta:
        model = Category
        fields = ['name', 'slug']
        labels = {
            'name': 'Nom',
            'slug': 'Identifiant URL',
        }

    def clean_slug(self):
        slug = self.cleaned_data.get('slug', '').strip()
        if not slug:
            slug = slugify(self.cleaned_data.get('name', ''))
        if not slug:
            raise forms.ValidationError('Saisissez un nom permettant de générer un identifiant URL.')
        return slug
