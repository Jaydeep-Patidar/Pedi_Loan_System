from django import forms
from .models import WithdrawalRequest


class WithdrawalRequestForm(forms.ModelForm):
    """Form for members to request withdrawal."""

    class Meta:
        model = WithdrawalRequest
        fields = ['remarks']
        widgets = {
            'remarks': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Optional: Add any remarks or reason for withdrawal'
            }),
        }


class WithdrawalApproveNotesForm(forms.Form):
    """Form for admin to approve a pending withdrawal request."""

    notes = forms.CharField(
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Optional approval notes for settlement processing',
        }),
        required=False,
        label='Approval Notes',
    )


class WithdrawalApprovalForm(forms.Form):
    """Form for admin to record withdrawal settlement payment details."""

    PAYMENT_METHOD_CHOICES = (
        ('Cash', 'Cash'),
        ('Bank Transfer', 'Bank Transfer'),
        ('Cheque', 'Cheque'),
    )

    payment_method = forms.ChoiceField(
        choices=PAYMENT_METHOD_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select'}),
        label='Payment Method'
    )
    transaction_reference = forms.CharField(
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'e.g., Cheque number, Bank Ref ID, UPI ref'
        }),
        label='Transaction Reference'
    )
    notes = forms.CharField(
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Additional notes'
        }),
        required=False
    )


class WithdrawalRejectionForm(forms.Form):
    """Form for admin to reject a pending withdrawal request."""

    reason = forms.CharField(
        required=True,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Provide a clear reason for rejecting this withdrawal request',
        }),
        label='Rejection Reason',
    )
