"""Opening balance migration and live system fund accounting."""
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .models import (
    MemberOpeningBalance,
    OpeningBalanceAuditLog,
    SystemOpeningBalance,
)
from .utils import (
    quantize_money,
    sum_active_loan_principal_distributed,
    sum_completed_withdrawals,
    sum_loan_interest_earnings,
    sum_loan_repayments_collected,
    sum_member_software_contributions,
    sum_member_software_withdrawals,
    sum_software_pedi_contributions,
    sum_software_pedi_fines,
)


def _snapshot_system(record):
    return {
        'amount': str(record.amount),
        'opening_date': str(record.opening_date),
        'description': record.description,
        'is_active': record.is_active,
    }


def _snapshot_member(record):
    return {
        'opening_contribution_balance': str(record.opening_contribution_balance),
        'opening_notes': record.opening_notes,
        'is_active': record.is_active,
    }


def _write_audit(*, record_type, record_id, action, user, old_values=None, new_values=None, member=None, notes=''):
    OpeningBalanceAuditLog.objects.create(
        record_type=record_type,
        record_id=record_id,
        member=member,
        action=action,
        old_values=old_values or {},
        new_values=new_values or {},
        performed_by=user,
        notes=notes,
    )


def get_active_system_opening_balance():
    return SystemOpeningBalance.objects.filter(is_active=True).order_by('-opening_date').first()


def get_member_opening_balance(member):
    try:
        return member.opening_balance
    except MemberOpeningBalance.DoesNotExist:
        return None


def get_member_opening_contribution_balance(member):
    """Current net opening balance for a member (0 if not migrated)."""
    record = get_member_opening_balance(member)
    if not record or not record.is_active:
        return Decimal('0.00')
    return record.opening_contribution_balance


def get_system_opening_amount():
    record = get_active_system_opening_balance()
    return quantize_money(record.amount if record else 0)


def get_total_member_opening_balances():
    from django.db.models import Sum

    total = MemberOpeningBalance.objects.filter(is_active=True).aggregate(
        total=Sum('opening_contribution_balance'),
    )['total']
    return quantize_money(total)


def get_system_reserve():
    """Organization reserve / profit — not withdrawable by members."""
    reserve = get_system_opening_amount() - get_total_member_opening_balances()
    return max(reserve, Decimal('0.00'))


def calculate_member_withdrawable_amount(member):
    """Opening net balance + all software contributions − all completed withdrawals.

    Contribution-only (no fines, penalties, or system reserve).
    """
    opening = get_member_opening_contribution_balance(member)
    software_contrib = sum_member_software_contributions(member)
    software_withdrawn = sum_member_software_withdrawals(member)

    withdrawable = (opening + software_contrib - software_withdrawn).quantize(Decimal('0.01'))
    return max(withdrawable, Decimal('0.00'))


def get_member_withdrawal_breakdown(member):
    """Detailed breakdown for withdrawal UI and member dashboard."""
    opening = get_member_opening_contribution_balance(member)
    software_contrib = sum_member_software_contributions(member)
    software_withdrawn = sum_member_software_withdrawals(member)
    withdrawable = calculate_member_withdrawable_amount(member)

    return {
        'opening_contribution_balance': opening,
        'software_contribution_balance': software_contrib,
        'software_withdrawals_taken': software_withdrawn,
        'withdrawable_amount': withdrawable,
        'has_opening_record': get_member_opening_balance(member) is not None,
    }


# Always include full opening balance (behaves like normal contribution balance).
def get_opening_balance_for_withdrawal(member, since_dt=None):
    return get_member_opening_contribution_balance(member)


get_opening_contribution_for_withdrawal = get_opening_balance_for_withdrawal


@transaction.atomic
def create_system_opening_balance(*, user, amount, opening_date, description=''):
    amount = quantize_money(amount)
    if amount < 0:
        raise ValueError('System opening amount cannot be negative.')

    old_active = get_active_system_opening_balance()
    old_snapshot = _snapshot_system(old_active) if old_active else {}

    if old_active:
        old_active.is_active = False
        old_active.updated_by = user
        old_active.save(update_fields=['is_active', 'updated_by', 'updated_at'])
        _write_audit(
            record_type=OpeningBalanceAuditLog.RECORD_SYSTEM,
            record_id=old_active.pk,
            action=OpeningBalanceAuditLog.ACTION_DEACTIVATED,
            user=user,
            old_values=old_snapshot,
            new_values=_snapshot_system(old_active),
            notes='Superseded by new system opening balance',
        )

    record = SystemOpeningBalance.objects.create(
        amount=amount,
        opening_date=opening_date or timezone.now().date(),
        description=description or '',
        created_by=user,
        updated_by=user,
        is_active=True,
    )
    _write_audit(
        record_type=OpeningBalanceAuditLog.RECORD_SYSTEM,
        record_id=record.pk,
        action=OpeningBalanceAuditLog.ACTION_CREATED,
        user=user,
        old_values=old_snapshot,
        new_values=_snapshot_system(record),
    )
    return record


@transaction.atomic
def update_system_opening_balance(record, *, user, amount=None, opening_date=None, description=None):
    old_snapshot = _snapshot_system(record)
    if amount is not None:
        record.amount = quantize_money(amount)
    if opening_date is not None:
        record.opening_date = opening_date
    if description is not None:
        record.description = description
    record.updated_by = user
    record.save()
    _write_audit(
        record_type=OpeningBalanceAuditLog.RECORD_SYSTEM,
        record_id=record.pk,
        action=OpeningBalanceAuditLog.ACTION_UPDATED,
        user=user,
        old_values=old_snapshot,
        new_values=_snapshot_system(record),
    )
    return record


@transaction.atomic
def save_member_opening_balance(*, member, user, data, notes=''):
    existing = get_member_opening_balance(member)
    old_snapshot = _snapshot_member(existing) if existing else {}

    balance = quantize_money(
        data.get('opening_contribution_balance', data.get('opening_contribution_amount', 0))
    )
    if balance < 0:
        raise ValueError('Opening contribution balance cannot be negative.')

    defaults = {
        'opening_contribution_balance': balance,
        'opening_notes': data.get('opening_notes', '') or '',
        'updated_by': user,
        'is_active': True,
    }

    if existing:
        for field, value in defaults.items():
            setattr(existing, field, value)
        # Safety: if legacy/broken rows exist, fix audit ownership.
        if not getattr(existing, 'created_by_id', None):
            existing.created_by = user
        existing.save()
        record = existing
        action = OpeningBalanceAuditLog.ACTION_UPDATED
    else:
        record = MemberOpeningBalance.objects.create(
            member=member,
            created_by=user,
            **defaults,
        )
        action = OpeningBalanceAuditLog.ACTION_CREATED

    _write_audit(
        record_type=OpeningBalanceAuditLog.RECORD_MEMBER,
        record_id=record.pk,
        action=action,
        user=user,
        member=member,
        old_values=old_snapshot,
        new_values=_snapshot_member(record),
        notes=notes,
    )
    return record


def get_member_financial_summary(member):
    breakdown = get_member_withdrawal_breakdown(member)
    return {
        'opening': get_member_opening_balance(member),
        'opening_contribution_balance': breakdown['opening_contribution_balance'],
        'has_opening_record': breakdown['has_opening_record'],
        'software_contribution': breakdown['software_contribution_balance'],
        'software_withdrawals': breakdown['software_withdrawals_taken'],
        'total_contribution_pool': quantize_money(
            breakdown['opening_contribution_balance'] + breakdown['software_contribution_balance']
        ),
        'withdrawable_amount': breakdown['withdrawable_amount'],
        'withdrawal_breakdown': breakdown,
    }


def aggregate_member_opening_totals():
    from django.db.models import Sum

    qs = MemberOpeningBalance.objects.filter(is_active=True)
    agg = qs.aggregate(total_balance=Sum('opening_contribution_balance'))
    return {
        'member_count': qs.count(),
        'total_member_balances': quantize_money(agg['total_balance']),
    }


def calculate_system_available_balance():
    """Live system cash pool — opening is active fund, not locked reserve.

    System Opening
    + Pedi contributions & fines (software)
    + Loan repayments & interest earnings (software)
    − Completed withdrawals
    − Active loan principal distributed
    """
    available = (
        get_system_opening_amount()
        + sum_software_pedi_contributions()
        + sum_software_pedi_fines()
        + sum_loan_repayments_collected()
        + sum_loan_interest_earnings()
        - sum_completed_withdrawals()
        - sum_active_loan_principal_distributed()
    )
    return max(quantize_money(available), Decimal('0.00'))


def get_available_balance_breakdown():
    return {
        'system_opening': get_system_opening_amount(),
        'total_member_opening_balances': get_total_member_opening_balances(),
        'system_reserve': get_system_reserve(),
        'pedi_contribution': sum_software_pedi_contributions(),
        'pedi_fine': sum_software_pedi_fines(),
        'loan_repayments': sum_loan_repayments_collected(),
        'loan_interest_earnings': sum_loan_interest_earnings(),
        'loan_distributions': sum_active_loan_principal_distributed(),
        'withdrawals': sum_completed_withdrawals(),
        'available_balance': calculate_system_available_balance(),
    }


def get_admin_fund_dashboard():
    """Metrics for admin dashboard and opening balance dashboard."""
    breakdown = get_available_balance_breakdown()
    member_totals = aggregate_member_opening_totals()

    return {
        'system_opening': get_active_system_opening_balance(),
        'system_opening_amount': breakdown['system_opening'],
        'total_member_opening_balances': breakdown['total_member_opening_balances'],
        'member_count': member_totals['member_count'],
        'system_reserve': breakdown['system_reserve'],
        'available_balance': breakdown['available_balance'],
        'total_fine_collected': breakdown['pedi_fine'],
        'total_loan_distributed': breakdown['loan_distributions'],
        'total_withdrawals': breakdown['withdrawals'],
        'has_system_opening': get_active_system_opening_balance() is not None,
        'breakdown': breakdown,
        'member_totals': member_totals,
    }


get_admin_opening_summary = get_admin_fund_dashboard


@transaction.atomic
def import_member_opening_rows(rows, *, user):
    from core.models import Member

    created = 0
    updated = 0
    errors = []

    for idx, row in enumerate(rows, start=2):
        username = (row.get('username') or '').strip()
        if not username:
            errors.append(f'Row {idx}: missing username')
            continue
        try:
            member = Member.objects.select_related('user').get(user__username=username)
        except Member.DoesNotExist:
            errors.append(f'Row {idx}: member "{username}" not found')
            continue

        data = {
            'opening_contribution_balance': row.get('opening_contribution_balance', 0),
            'opening_notes': row.get('opening_notes', ''),
        }
        existing = get_member_opening_balance(member)
        save_member_opening_balance(member=member, user=user, data=data, notes=f'Bulk import row {idx}')
        if existing:
            updated += 1
        else:
            created += 1

    return {'created': created, 'updated': updated, 'errors': errors}


def parse_import_file(uploaded_file):
    import csv
    from io import BytesIO, TextIOWrapper

    name = (uploaded_file.name or '').lower()
    rows = []

    if name.endswith('.csv'):
        wrapper = TextIOWrapper(uploaded_file.file, encoding='utf-8-sig')
        reader = csv.DictReader(wrapper)
        for raw in reader:
            rows.append(_normalize_import_row(raw))
        return rows

    if name.endswith('.xlsx') or name.endswith('.xls'):
        from openpyxl import load_workbook

        data = uploaded_file.read()
        wb = load_workbook(filename=BytesIO(data), read_only=True, data_only=True)
        sheet = wb.active
        headers = None
        for i, row in enumerate(sheet.iter_rows(values_only=True)):
            if i == 0:
                headers = [str(h or '').strip().lower().replace(' ', '_') for h in row]
                continue
            if not headers or not any(row):
                continue
            raw = dict(zip(headers, row))
            rows.append(_normalize_import_row(raw))
        return rows

    raise ValueError('Unsupported file type. Upload .csv or .xlsx')


def _normalize_import_row(raw):
    def _get(*keys):
        for key in keys:
            if key in raw and raw[key] not in (None, ''):
                return raw[key]
        return None

    return {
        'username': str(_get('username', 'member_username') or '').strip(),
        'opening_contribution_balance': _get(
            'opening_contribution_balance',
            'opening_contribution_amount',
            'contribution',
            'net_balance',
            'balance',
        ),
        'opening_notes': str(_get('opening_notes', 'notes') or ''),
    }
