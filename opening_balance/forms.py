from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q

from core.models import Member

from .models import MemberOpeningBalance, SystemOpeningBalance


class SystemOpeningBalanceForm(forms.ModelForm):
    class Meta:
        model = SystemOpeningBalance
        fields = ['amount', 'opening_date', 'description']
        widgets = {
            'amount': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'opening_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'e.g. Total cash on hand at software start (contributions, fines, reserve)',
            }),
        }

    def clean_amount(self):
        amount = self.cleaned_data['amount']
        if amount is None or amount < Decimal('0.00'):
            raise ValidationError('Amount must be zero or positive.')
        return amount


class MemberOpeningBalanceForm(forms.ModelForm):
    class Meta:
        model = MemberOpeningBalance
        fields = ['member', 'opening_contribution_balance', 'opening_notes']
        widgets = {
            'member': forms.Select(attrs={'class': 'form-select'}),
            'opening_contribution_balance': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0',
                'placeholder': 'Final net balance (after manual withdrawals)',
            }),
            'opening_notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }
        labels = {
            'opening_contribution_balance': 'Final adjusted net balance (₹)',
        }
        help_texts = {
            'opening_contribution_balance': (
                'Already adjusted: contributions minus manual withdrawals. '
                'Not lifetime contribution.'
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['member'].queryset = Member.objects.filter(
            Q(opening_balance__isnull=True) | Q(opening_balance__is_active=False),
            role='member',
            is_active=True,
        ).select_related('user').order_by('user__first_name')

    def clean_member(self):
        member = self.cleaned_data['member']
        return member


class MemberOpeningBalanceEditForm(forms.ModelForm):
    class Meta:
        model = MemberOpeningBalance
        fields = ['opening_contribution_balance', 'opening_notes']
        widgets = MemberOpeningBalanceForm.Meta.widgets
        labels = MemberOpeningBalanceForm.Meta.labels
        help_texts = MemberOpeningBalanceForm.Meta.help_texts


class OpeningBalanceImportForm(forms.Form):
    file = forms.FileField(
        label='Excel or CSV file',
        help_text='Columns: username, opening_contribution_balance, opening_notes',
        widget=forms.FileInput(attrs={'class': 'form-control', 'accept': '.csv,.xlsx,.xls'}),
    )
