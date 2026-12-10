from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from core.decorators import admin_required
from core.models import Member
from core.utils import apply_search, paginate_queryset

from .forms import (
    MemberOpeningBalanceEditForm,
    MemberOpeningBalanceForm,
    OpeningBalanceImportForm,
    SystemOpeningBalanceForm,
)
from .models import MemberOpeningBalance, OpeningBalanceAuditLog, SystemOpeningBalance
from . import services as opening_services


def _db_user(user):
    """Return a concrete User instance (not lazy proxy)."""
    User = get_user_model()
    return User.objects.get(pk=user.pk)


@login_required
@admin_required
def opening_dashboard(request):
    summary = opening_services.get_admin_fund_dashboard()
    breakdown = summary['breakdown']
    recent_audit = OpeningBalanceAuditLog.objects.select_related(
        'performed_by', 'member__user'
    )[:10]
    member_count_with_opening = MemberOpeningBalance.objects.filter(is_active=True).count()

    context = {
        'summary': summary,
        'breakdown': breakdown,
        'recent_audit': recent_audit,
        'member_count_with_opening': member_count_with_opening,
    }
    return render(request, 'opening_balance/opening_dashboard.html', context)


@login_required
@admin_required
def system_opening_balance_list(request):
    records = SystemOpeningBalance.objects.select_related('created_by', 'updated_by')
    records, search_term = apply_search(
        request, records, ['description'], search_param='q'
    )
    page_obj = paginate_queryset(request, records.order_by('-opening_date', '-created_at'))
    active = SystemOpeningBalance.objects.filter(is_active=True).first()

    return render(request, 'opening_balance/opening_balance_list.html', {
        'records': page_obj,
        'page_obj': page_obj,
        'search_term': search_term,
        'active_record': active,
    })


@login_required
@admin_required
def create_system_opening_balance(request):
    active = SystemOpeningBalance.objects.filter(is_active=True).first()
    if request.method == 'POST':
        form = SystemOpeningBalanceForm(request.POST)
        if form.is_valid():
            try:
                opening_services.create_system_opening_balance(
                    user=_db_user(request.user),
                    amount=form.cleaned_data['amount'],
                    opening_date=form.cleaned_data['opening_date'],
                    description=form.cleaned_data.get('description', ''),
                )
                messages.success(request, 'System opening balance saved successfully.')
                return redirect('opening_balance_list')
            except ValueError as exc:
                messages.error(request, str(exc))
    else:
        initial = {}
        if active:
            initial = {
                'amount': active.amount,
                'opening_date': active.opening_date,
                'description': active.description,
            }
        form = SystemOpeningBalanceForm(initial=initial)

    return render(request, 'opening_balance/create_opening_balance.html', {
        'form': form,
        'active_record': active,
        'is_edit': False,
    })


@login_required
@admin_required
def edit_system_opening_balance(request, pk):
    record = get_object_or_404(SystemOpeningBalance, pk=pk, is_active=True)
    if request.method == 'POST':
        form = SystemOpeningBalanceForm(request.POST, instance=record)
        if form.is_valid():
            opening_services.update_system_opening_balance(
                record,
                user=_db_user(request.user),
                amount=form.cleaned_data['amount'],
                opening_date=form.cleaned_data['opening_date'],
                description=form.cleaned_data.get('description', ''),
            )
            messages.success(request, 'System opening balance updated.')
            return redirect('opening_balance_list')
    else:
        form = SystemOpeningBalanceForm(instance=record)

    return render(request, 'opening_balance/create_opening_balance.html', {
        'form': form,
        'active_record': record,
        'is_edit': True,
    })


@login_required
@admin_required
def member_opening_balance_list(request):
    records = MemberOpeningBalance.objects.filter(is_active=True).select_related(
        'member__user', 'created_by', 'updated_by'
    )
    records, search_term = apply_search(request, records, [
        'member__user__first_name',
        'member__user__last_name',
        'member__user__username',
        'opening_notes',
    ], search_param='q')
    page_obj = paginate_queryset(
        request,
        records.order_by('member__user__first_name'),
        default_per_page=20,
    )
    members_without = Member.objects.filter(
        role='member', is_active=True, opening_balance__isnull=True
    ).select_related('user')[:5]

    return render(request, 'opening_balance/member_opening_balance_list.html', {
        'records': page_obj,
        'page_obj': page_obj,
        'search_term': search_term,
        'members_without': members_without,
    })


@login_required
@admin_required
def create_member_opening_balance(request):
    member_id = request.GET.get('member_id')
    initial_member = None
    if member_id:
        initial_member = get_object_or_404(Member, pk=member_id, role='member')
        existing = opening_services.get_member_opening_balance(initial_member)
        if existing and request.method == 'GET':
            messages.info(
                request,
                f'{initial_member.user.get_full_name()} already has an opening balance. You can update it here.',
            )

    if request.method == 'POST':
        form = MemberOpeningBalanceForm(request.POST)
        if form.is_valid():
            member = form.cleaned_data['member']
            try:
                opening_services.save_member_opening_balance(
                    member=member,
                    user=_db_user(request.user),
                    data=form.cleaned_data,
                )
                messages.success(request, 'Member opening balance saved.')
                return redirect('member_opening_balance_list')
            except Exception as exc:
                form.add_error(None, f'Could not save opening balance: {exc}')
    else:
        initial = {'member': initial_member} if initial_member else {}
        if initial_member:
            existing = opening_services.get_member_opening_balance(initial_member)
            if existing:
                initial.update({
                    'opening_contribution_balance': existing.opening_contribution_balance,
                    'opening_notes': existing.opening_notes,
                })
        form = MemberOpeningBalanceForm(initial=initial)

    return render(request, 'opening_balance/create_member_opening_balance.html', {
        'form': form,
        'is_edit': False,
    })


@login_required
@admin_required
def edit_member_opening_balance(request, pk):
    record = get_object_or_404(MemberOpeningBalance, pk=pk)
    if request.method == 'POST':
        form = MemberOpeningBalanceEditForm(request.POST, instance=record)
        if form.is_valid():
            opening_services.save_member_opening_balance(
                member=record.member,
                user=_db_user(request.user),
                data=form.cleaned_data,
            )
            messages.success(request, 'Member opening balance updated.')
            return redirect('member_opening_balance_list')
    else:
        form = MemberOpeningBalanceEditForm(instance=record)

    return render(request, 'opening_balance/create_member_opening_balance.html', {
        'form': form,
        'record': record,
        'is_edit': True,
    })


@login_required
@admin_required
def import_opening_balances(request):
    if request.method == 'POST':
        form = OpeningBalanceImportForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                rows = opening_services.parse_import_file(form.cleaned_data['file'])
                if not rows:
                    messages.warning(request, 'No data rows found in file.')
                else:
                    result = opening_services.import_member_opening_rows(rows, user=request.user)
                    msg = f"Import complete: {result['created']} created, {result['updated']} updated."
                    if result['errors']:
                        msg += f" {len(result['errors'])} error(s)."
                        for err in result['errors'][:10]:
                            messages.warning(request, err)
                    messages.success(request, msg)
                    return redirect('member_opening_balance_list')
            except ValueError as exc:
                messages.error(request, str(exc))
            except Exception as exc:
                messages.error(request, f'Import failed: {exc}')
    else:
        form = OpeningBalanceImportForm()

    return render(request, 'opening_balance/import_opening_balances.html', {'form': form})


@login_required
@admin_required
def opening_history(request):
    logs = OpeningBalanceAuditLog.objects.select_related(
        'performed_by', 'member__user'
    )
    record_type = request.GET.get('type', '').strip()
    if record_type in ('system', 'member'):
        logs = logs.filter(record_type=record_type)

    logs, search_term = apply_search(
        request, logs, ['notes', 'performed_by__username'], search_param='q'
    )
    page_obj = paginate_queryset(request, logs, default_per_page=25)

    return render(request, 'opening_balance/opening_history.html', {
        'logs': page_obj,
        'page_obj': page_obj,
        'search_term': search_term,
        'record_type': record_type,
    })


@login_required
@admin_required
def download_import_template(request):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = 'Member Opening Balances'
    ws.append(['username', 'opening_contribution_balance', 'opening_notes'])
    ws.append(['member1', 15000, 'Net balance after manual withdrawals'])

    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = 'attachment; filename=member_opening_balance_template.xlsx'
    wb.save(response)
    return response
