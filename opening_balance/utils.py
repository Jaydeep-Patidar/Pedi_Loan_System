"""Reusable accounting helpers for opening balance and system fund calculations."""
from decimal import Decimal

from django.db.models import Sum

from core.models import Loan, LoanPayment, Payment


def quantize_money(value):
    return Decimal(value or 0).quantize(Decimal('0.01'))


def sum_software_pedi_contributions():
    return quantize_money(Payment.aggregate_paid_totals()['contribution'])


def sum_software_pedi_fines():
    return quantize_money(Payment.aggregate_paid_totals()['fine'])


def sum_loan_repayments_collected():
    total = Decimal('0.00')
    for lp in LoanPayment.objects.only('amount', 'base_amount_paid', 'penalty_paid', 'total_paid'):
        total += lp.get_base_collected()
    return quantize_money(total)


def sum_loan_interest_earnings():
    """Realized loan profit (interest portion) from principal repaid above loan amount."""
    total = Decimal('0.00')
    for loan in Loan.objects.only('amount', 'paid_amount'):
        profit = (loan.paid_amount or Decimal('0.00')) - (loan.amount or Decimal('0.00'))
        if profit > 0:
            total += profit
    return quantize_money(total)


def sum_active_loan_principal_distributed():
    """Cash deployed as active loan principal (not locked reserve)."""
    return quantize_money(
        Loan.objects.filter(status='Active').aggregate(total=Sum('amount'))['total']
    )


def sum_completed_withdrawals():
    from withdrawals.models import Withdrawal

    return quantize_money(
        Withdrawal.objects.filter(status='Completed').aggregate(
            total=Sum('withdrawal_amount'),
        )['total']
    )


def sum_member_software_contributions(member):
    total = Decimal('0.00')
    for payment in member.payments.filter(status='Paid', is_cancelled=False).only(
        'amount', 'base_amount_paid',
    ):
        total += payment.get_contribution_collected()
    return quantize_money(total)


def sum_member_software_withdrawals(member):
    from withdrawals.models import Withdrawal

    return quantize_money(
        Withdrawal.objects.filter(member=member, status='Completed').aggregate(
            total=Sum('withdrawal_amount'),
        )['total']
    )
