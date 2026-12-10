from decimal import Decimal

from django.db import migrations, models
import django.core.validators


def consolidate_member_net_balance(apps, schema_editor):
    """Convert legacy fields into a single net opening_contribution_balance."""
    MemberOpeningBalance = apps.get_model('opening_balance', 'MemberOpeningBalance')
    for record in MemberOpeningBalance.objects.all():
        gross = record.opening_contribution_amount or Decimal('0.00')
        withdrawn = record.opening_withdrawn_amount or Decimal('0.00')
        net = gross - withdrawn
        if net < 0:
            net = Decimal('0.00')
        record.opening_contribution_balance = net.quantize(Decimal('0.01'))
        record.save(update_fields=['opening_contribution_balance'])


class Migration(migrations.Migration):

    dependencies = [
        ('opening_balance', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='memberopeningbalance',
            name='opening_contribution_balance',
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal('0.00'),
                help_text='Final adjusted net balance before software (not lifetime contribution)',
                max_digits=12,
                validators=[django.core.validators.MinValueValidator(Decimal('0.00'))],
            ),
        ),
        migrations.RunPython(consolidate_member_net_balance, migrations.RunPython.noop),
        migrations.RemoveField(model_name='memberopeningbalance', name='opening_contribution_amount'),
        migrations.RemoveField(model_name='memberopeningbalance', name='opening_fine_paid'),
        migrations.RemoveField(model_name='memberopeningbalance', name='opening_loan_due'),
        migrations.RemoveField(model_name='memberopeningbalance', name='opening_loan_paid'),
        migrations.RemoveField(model_name='memberopeningbalance', name='opening_withdrawn_amount'),
        migrations.RemoveField(model_name='memberopeningbalance', name='opening_date'),
    ]
