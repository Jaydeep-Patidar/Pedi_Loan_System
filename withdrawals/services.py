from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from core.models import Member, MemberPedi, Payment, Loan
from .eligibility import (
    OPEN_WITHDRAWAL_STATUSES,
    get_member_withdrawal_eligibility,
    has_pending_exit_request,
)
from .models import Withdrawal, WithdrawalRequest


def _sum_penalties_collected(payments_qs):
    total = Decimal('0.00')
    for payment in payments_qs.iterator():
        total += payment.penalty_paid or Decimal('0.00')
    return total.quantize(Decimal('0.01'))


def _sum_unpaid_penalties(member, today=None):
    today = today or timezone.now().date()
    total = Decimal('0.00')
    pending = Payment.objects.filter(
        member=member,
        status='Pending',
        is_cancelled=False,
    )
    for payment in pending.iterator():
        if payment.is_future_payment(today=today):
            continue
        total += payment.calculate_penalty(today=today)
    return total.quantize(Decimal('0.01'))


def _all_paid_contributions(member):
    total = Decimal('0.00')
    for payment in member.payments.filter(status='Paid', is_cancelled=False).only(
        'amount', 'base_amount_paid',
    ):
        total += payment.get_contribution_collected()
    return total.quantize(Decimal('0.01'))


def _all_completed_withdrawals(member):
    total = Withdrawal.objects.filter(member=member, status='Completed').aggregate(
        total=Sum('withdrawal_amount'),
    )['total']
    return Decimal(total or 0).quantize(Decimal('0.01'))


def calculate_withdrawal_amount(member, today=None):
    """Pedi settlement withdrawal: opening net + software contributions − software withdrawals.

    Contribution-only (fines/penalties are not added or subtracted from withdrawable pool).
    """
    today = today or timezone.now().date()

    try:
        from opening_balance.services import get_member_withdrawal_breakdown
        breakdown = get_member_withdrawal_breakdown(member)
        opening = breakdown['opening_contribution_balance']
        software_contrib = breakdown['software_contribution_balance']
        software_withdrawn = breakdown['software_withdrawals_taken']
        withdrawable_amount = breakdown['withdrawable_amount']
    except ImportError:
        opening = Decimal('0.00')
        software_contrib = _all_paid_contributions(member)
        software_withdrawn = _all_completed_withdrawals(member)
        withdrawable_amount = max(
            (software_contrib - software_withdrawn).quantize(Decimal('0.01')),
            Decimal('0.00'),
        )

    paid_qs = member.payments.filter(status='Paid', is_cancelled=False)
    penalties_collected = _sum_penalties_collected(paid_qs)
    unpaid_penalties = _sum_unpaid_penalties(member, today=today)
    total_contribution_pool = (opening + software_contrib).quantize(Decimal('0.01'))

    return {
        'opening_contribution_balance': opening,
        'software_contribution_balance': software_contrib,
        'software_withdrawals_taken': software_withdrawn,
        'opening_balance_included': opening,
        'opening_contribution_included': opening,
        'total_contribution_paid': total_contribution_pool,
        'penalties_already_paid': penalties_collected,
        'unpaid_penalties_due': unpaid_penalties,
        'withdrawable_amount': withdrawable_amount,
        'all_time_contribution': total_contribution_pool,
        'all_time_penalties_paid': penalties_collected,
        'since_last_withdrawal': software_withdrawn > 0,
        'total_pedi_paid': total_contribution_pool,
        'total_pedi_penalties': unpaid_penalties,
        'total_penalties': unpaid_penalties,
        'total_paid': total_contribution_pool,
        'total_loan_paid': Decimal('0.00'),
        'total_loan_penalties': Decimal('0.00'),
    }


def get_member_withdrawal_snapshot(member):
    """Admin/member dashboard: eligibility + amounts + status summaries."""
    eligibility = get_member_withdrawal_eligibility(member)
    calc = calculate_withdrawal_amount(member)
    active_loans = Loan.objects.filter(member=member, status='Active').count()
    return {
        'eligibility': eligibility,
        'calculation': calc,
        'can_withdraw': eligibility['can_withdraw'] and calc['withdrawable_amount'] > 0,
        'errors': list(eligibility['errors']),
        'loan_status': eligibility['loan']['loan_status_summary'],
        'pedi_status': eligibility['pedi_memberships']['pedi_status_summary'],
        'active_loan_count': eligibility['loan']['active_loan_count'],
        'pending_pedi_count': eligibility['pedi_payments']['pending_payment_count'],
        'withdrawable_amount': calc['withdrawable_amount'],
        'total_contribution': calc['all_time_contribution'],
        'total_penalties_paid': calc['all_time_penalties_paid'],
    }


def can_member_withdraw(member, exclude_request_id=None):
    """Check if member can request withdrawal."""
    eligibility = get_member_withdrawal_eligibility(member, exclude_request_id=exclude_request_id)
    errors = list(eligibility['errors'])

    calc = calculate_withdrawal_amount(member)
    pool = calc['opening_contribution_balance'] + calc['software_contribution_balance']
    if pool <= 0:
        errors.append('Cannot withdraw: No contribution balance available.')

    if eligibility['can_withdraw'] and calc['withdrawable_amount'] <= 0:
        errors.append('Cannot withdraw: Your withdrawable amount is zero.')

    return len(errors) == 0, errors


def has_pending_withdrawal(member):
    return WithdrawalRequest.objects.filter(member=member, status='Pending').exists()


def has_open_withdrawal_request(member):
    return WithdrawalRequest.objects.filter(
        member=member,
        status__in=OPEN_WITHDRAWAL_STATUSES,
    ).exists()


@transaction.atomic
def create_withdrawal_request(member, remarks=''):
    member = Member.objects.select_for_update().get(pk=member.pk)

    can_withdraw, errors = can_member_withdraw(member)
    if not can_withdraw:
        return None, errors

    if has_open_withdrawal_request(member):
        return None, ['Withdrawal request already submitted.']

    calc = calculate_withdrawal_amount(member)
    if calc['withdrawable_amount'] <= 0:
        return None, ['Cannot create withdrawal request: withdrawable amount is zero.']

    wr = WithdrawalRequest.objects.create(
        member=member,
        requested_amount=calc['withdrawable_amount'],
        calculated_amount=calc['withdrawable_amount'],
        remarks=remarks,
        status='Pending',
    )

    return wr, []


@transaction.atomic
def approve_withdrawal_request(withdrawal_request, approved_by, notes=''):
    wr = WithdrawalRequest.objects.select_for_update().get(pk=withdrawal_request.pk)

    if wr.status != 'Pending':
        return None, 'Request is not pending.'

    can_withdraw, errors = can_member_withdraw(wr.member, exclude_request_id=wr.pk)
    if not can_withdraw:
        return None, ' '.join(errors[:3])

    calc = calculate_withdrawal_amount(wr.member)
    if calc['withdrawable_amount'] <= 0:
        return None, 'Cannot approve: withdrawable amount is currently zero.'

    withdrawal = Withdrawal.objects.create(
        member=wr.member,
        withdrawal_request=wr,
        total_paid_amount=calc['withdrawable_amount'],
        total_penalties_paid=Decimal('0.00'),
        withdrawal_amount=calc['withdrawable_amount'],
        status='Pending',
        processed_by=approved_by,
        notes=notes,
        reason='Withdrawal approved by admin',
    )

    wr.status = 'Approved'
    wr.calculated_amount = calc['withdrawable_amount']
    wr.save(update_fields=['status', 'calculated_amount', 'updated_at'])

    return withdrawal, None


@transaction.atomic
def process_withdrawal_payment(withdrawal, payment_method='Cash', transaction_reference='', notes=''):
    locked = Withdrawal.objects.select_for_update().get(pk=withdrawal.pk)

    if locked.status != 'Pending':
        return False, 'Withdrawal is not in pending status.'

    locked.payment_method = payment_method
    locked.transaction_reference = transaction_reference
    if notes:
        locked.notes = notes
    locked.mark_completed()

    if locked.withdrawal_request_id:
        wr = WithdrawalRequest.objects.select_for_update().get(pk=locked.withdrawal_request_id)
        wr.status = 'Withdrawn'
        wr.save(update_fields=['status', 'updated_at'])

    return True, 'Withdrawal processed successfully.'


def reject_withdrawal_request(withdrawal_request, reason=''):
    if withdrawal_request.status != 'Pending':
        return False, 'Request is not pending.'

    withdrawal_request.status = 'Rejected'
    withdrawal_request.remarks = reason
    withdrawal_request.save(update_fields=['status', 'remarks', 'updated_at'])

    return True, 'Withdrawal request rejected.'


def get_admin_request_metrics():
    return {
        'pending_exit_count': MemberPedi.objects.filter(status='Exit Requested').count(),
        'pending_withdrawal_count': WithdrawalRequest.objects.filter(status='Pending').count(),
        'under_review_withdrawal_count': WithdrawalRequest.objects.filter(status='Approved').count(),
        'approved_withdrawal_count': WithdrawalRequest.objects.filter(status='Approved').count(),
        'rejected_withdrawal_count': WithdrawalRequest.objects.filter(status='Rejected').count(),
        'withdrawn_count': WithdrawalRequest.objects.filter(status='Withdrawn').count(),
    }
