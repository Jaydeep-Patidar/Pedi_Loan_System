from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from core.models import Member


class SystemOpeningBalance(models.Model):
    """Total committee cash on hand when software usage started."""

    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text='Starting cash position (may include contributions, fines, interest, reserve)',
    )
    opening_date = models.DateField(default=timezone.now)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='system_opening_balances_created',
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='system_opening_balances_updated',
        null=True,
        blank=True,
    )
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-opening_date', '-created_at']
        verbose_name = 'System Opening Balance'
        verbose_name_plural = 'System Opening Balances'

    def __str__(self):
        status = 'Active' if self.is_active else 'Archived'
        return f'System Opening ₹{self.amount} ({self.opening_date}) [{status}]'

    def clean(self):
        super().clean()
        if self.is_active:
            qs = SystemOpeningBalance.objects.filter(is_active=True)
            if self.pk:
                qs = qs.exclude(pk=self.pk)
            if qs.exists():
                raise ValidationError(
                    'Only one active system opening balance is allowed. '
                    'Archive the current active record first.'
                )

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class MemberOpeningBalance(models.Model):
    """Member net pedi balance at software cutover (already adjusted for manual withdrawals)."""

    member = models.OneToOneField(
        Member,
        on_delete=models.PROTECT,
        related_name='opening_balance',
    )
    opening_contribution_balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00'))],
        help_text='Final adjusted net balance before software (not lifetime contribution)',
    )
    opening_notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='member_opening_balances_created',
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='member_opening_balances_updated',
        null=True,
        blank=True,
    )
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['member__user__first_name', 'member__user__last_name']
        verbose_name = 'Member Opening Balance'
        verbose_name_plural = 'Member Opening Balances'

    def __str__(self):
        return f'{self.member} — net balance ₹{self.opening_contribution_balance}'


class OpeningBalanceAuditLog(models.Model):
    """Immutable audit trail — records are never deleted."""

    ACTION_CREATED = 'created'
    ACTION_UPDATED = 'updated'
    ACTION_DEACTIVATED = 'deactivated'
    ACTION_IMPORTED = 'imported'
    ACTION_CHOICES = [
        (ACTION_CREATED, 'Created'),
        (ACTION_UPDATED, 'Updated'),
        (ACTION_DEACTIVATED, 'Deactivated'),
        (ACTION_IMPORTED, 'Imported'),
    ]

    RECORD_SYSTEM = 'system'
    RECORD_MEMBER = 'member'
    RECORD_TYPE_CHOICES = [
        (RECORD_SYSTEM, 'System Opening Balance'),
        (RECORD_MEMBER, 'Member Opening Balance'),
    ]

    record_type = models.CharField(max_length=20, choices=RECORD_TYPE_CHOICES)
    record_id = models.PositiveIntegerField()
    member = models.ForeignKey(
        Member,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='opening_balance_audit_logs',
    )
    action = models.CharField(max_length=20, choices=ACTION_CHOICES)
    old_values = models.JSONField(default=dict, blank=True)
    new_values = models.JSONField(default=dict, blank=True)
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='opening_balance_audits',
    )
    performed_at = models.DateTimeField(auto_now_add=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-performed_at']
        verbose_name = 'Opening Balance Audit Log'
        verbose_name_plural = 'Opening Balance Audit Logs'

    def __str__(self):
        return f'{self.record_type} #{self.record_id} — {self.action} @ {self.performed_at:%Y-%m-%d %H:%M}'
