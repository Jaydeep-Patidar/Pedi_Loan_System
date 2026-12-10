from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from core.models import Loan, Member, Payment, Pedi
from withdrawals.models import Withdrawal
from withdrawals.services import calculate_withdrawal_amount

from .models import SystemOpeningBalance
from .services import (
    calculate_system_available_balance,
    create_system_opening_balance,
    get_member_opening_contribution_balance,
    get_system_reserve,
    save_member_opening_balance,
)


class OpeningBalanceTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_user(username='admin', password='pass')
        self.member_user = User.objects.create_user(username='member1', password='pass')
        self.member = Member.objects.create(
            user=self.member_user,
            email='m@test.com',
            phone='9999999999',
            role='member',
        )
        Member.objects.create(
            user=self.admin_user,
            email='a@test.com',
            phone='8888888888',
            role='admin',
        )
        self.pedi = Pedi.objects.create(
            name='Test Pedi',
            duration_months=12,
            monthly_amount=Decimal('200.00'),
            start_date=date(2025, 1, 1),
        )
        self.client.force_login(self.admin_user)

    def test_only_one_active_system_opening(self):
        create_system_opening_balance(
            user=self.admin_user,
            amount=Decimal('10000.00'),
            opening_date=date(2024, 1, 1),
        )
        create_system_opening_balance(
            user=self.admin_user,
            amount=Decimal('50000.00'),
            opening_date=date(2024, 6, 1),
        )
        self.assertEqual(SystemOpeningBalance.objects.filter(is_active=True).count(), 1)
        self.assertEqual(SystemOpeningBalance.objects.filter(is_active=True).first().amount, Decimal('50000.00'))

    def test_system_reserve(self):
        create_system_opening_balance(
            user=self.admin_user,
            amount=Decimal('50000.00'),
            opening_date=date(2024, 1, 1),
        )
        save_member_opening_balance(
            member=self.member,
            user=self.admin_user,
            data={'opening_contribution_balance': Decimal('15000.00')},
        )
        self.assertEqual(get_system_reserve(), Decimal('35000.00'))

    def test_withdrawal_formula_example(self):
        """15000 opening + 5000 software - 3000 withdrawn = 17000."""
        save_member_opening_balance(
            member=self.member,
            user=self.admin_user,
            data={'opening_contribution_balance': Decimal('15000.00')},
        )
        for month in range(1, 6):
            Payment.objects.create(
                member=self.member,
                pedi=self.pedi,
                month=month,
                year=2025,
                amount=Decimal('1000.00'),
                status='Paid',
                base_amount_paid=Decimal('1000.00'),
                total_paid=Decimal('1000.00'),
            )
        Withdrawal.objects.create(
            member=self.member,
            total_paid_amount=Decimal('3000.00'),
            total_penalties_paid=Decimal('0.00'),
            withdrawal_amount=Decimal('3000.00'),
            status='Completed',
        )
        calc = calculate_withdrawal_amount(self.member)
        self.assertEqual(calc['withdrawable_amount'], Decimal('17000.00'))
        self.assertEqual(get_member_opening_contribution_balance(self.member), Decimal('15000.00'))

    def test_available_balance_active_cash_pool(self):
        create_system_opening_balance(
            user=self.admin_user,
            amount=Decimal('50000.00'),
            opening_date=date(2024, 1, 1),
        )
        Loan.objects.create(
            member=self.member,
            amount=Decimal('10000.00'),
            interest_rate=Decimal('10.00'),
            total_payable=Decimal('11000.00'),
            paid_amount=Decimal('0.00'),
            remaining_due=Decimal('11000.00'),
            due_date=date(2026, 12, 31),
            status='Active',
        )
        available_after_loan = calculate_system_available_balance()
        self.assertEqual(available_after_loan, Decimal('40000.00'))

    def test_member_one_opening_record(self):
        save_member_opening_balance(
            member=self.member,
            user=self.admin_user,
            data={'opening_contribution_balance': Decimal('100.00')},
        )
        save_member_opening_balance(
            member=self.member,
            user=self.admin_user,
            data={'opening_contribution_balance': Decimal('200.00')},
        )
        self.assertEqual(
            self.member.opening_balance.opening_contribution_balance,
            Decimal('200.00'),
        )

    def test_admin_dashboard_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse('opening_dashboard'))
        self.assertEqual(response.status_code, 302)

    def test_add_member_opening_balance_via_staff_screen(self):
        url = reverse('create_member_opening_balance')
        response = self.client.post(url, data={
            'member': self.member.pk,
            'opening_contribution_balance': '15000.00',
            'opening_notes': 'net balance',
        })
        if response.status_code != 302:
            form = response.context.get('form') if hasattr(response, 'context') and response.context else None
            details = ''
            if form is not None:
                details = f'errors={form.errors} non_field={form.non_field_errors()}'
            self.fail(f'Expected redirect, got {response.status_code}. {details}')
        from .models import MemberOpeningBalance
        self.assertTrue(MemberOpeningBalance.objects.filter(member=self.member).exists())
        self.assertEqual(
            MemberOpeningBalance.objects.get(member=self.member).opening_contribution_balance,
            Decimal('15000.00'),
        )
