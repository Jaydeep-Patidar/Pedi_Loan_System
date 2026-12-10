import hashlib
import hmac
import json
import time
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from core.authentication import ACCESS_TOKEN_LIFETIME, base64url_encode, generate_jwt_token
from core.models import (
    Loan,
    LoanApplication,
    LoanApplicationSettings,
    LoanPayment,
    LoanTransaction,
    Member,
    MemberPedi,
    Notice,
    Payment,
    Pedi,
    Transaction,
)
from opening_balance.services import create_system_opening_balance
from withdrawals.models import Withdrawal, WithdrawalRequest


class ComprehensiveWorkflowAndSecurityTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin_user = User.objects.create_user(
            username='admin_user',
            email='admin@example.com',
            password='Password123',
            first_name='Admin',
            last_name='User',
            is_superuser=True,
            is_staff=True,
        )
        self.admin_member = Member.objects.create(
            user=self.admin_user,
            email='admin@example.com',
            phone='9000000001',
            role='admin',
        )

        self.member_user = User.objects.create_user(
            username='member_one',
            email='m1@example.com',
            password='Password123',
            first_name='Member',
            last_name='One',
        )
        self.member = Member.objects.create(
            user=self.member_user,
            email='m1@example.com',
            phone='9000000002',
            role='member',
        )

        self.other_user = User.objects.create_user(
            username='member_two',
            email='m2@example.com',
            password='Password123',
            first_name='Member',
            last_name='Two',
        )
        self.other_member = Member.objects.create(
            user=self.other_user,
            email='m2@example.com',
            phone='9000000003',
            role='member',
        )

        create_system_opening_balance(
            user=self.admin_user,
            amount=Decimal('100000.00'),
            opening_date=date(2025, 1, 1),
        )

        self.pedi = Pedi.objects.create(
            name='Gold Pedi',
            duration_months=6,
            monthly_amount=Decimal('500.00'),
            monthly_due_day=10,
            start_date=date(2025, 1, 1),
            penalty_enabled=True,
            grace_days=5,
            enable_fixed_penalty=True,
            fixed_penalty_amount=Decimal('25.00'),
        )
        self.payment = Payment.objects.create(
            member=self.member,
            pedi=self.pedi,
            month=1,
            year=2025,
            amount=Decimal('500.00'),
            due_date=date(2025, 1, 10),
            status='Pending',
            penalty_enabled=True,
            grace_days=5,
            enable_fixed_penalty=True,
            fixed_penalty_amount=Decimal('25.00'),
        )
        self.loan = Loan.objects.create(
            member=self.member,
            amount=Decimal('2000.00'),
            interest_rate=Decimal('10.00'),
            due_date=timezone.now().date() - timedelta(days=20),
            penalty_enabled=True,
            grace_days=5,
            enable_fixed_penalty=True,
            fixed_penalty_amount=Decimal('50.00'),
            status='Active',
        )

    def test_health_check_endpoint(self):
        res = self.client.get(reverse('health_check'))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['status'], 'ok')

    def test_superuser_without_profile_can_access_admin_dashboard(self):
        bare_su = User.objects.create_superuser(username='bare_su', email='su@example.com', password='Password123')
        self.client.force_login(bare_su)
        res = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(res.status_code, 200)
        res_dash = self.client.get(reverse('dashboard'))
        self.assertRedirects(res_dash, reverse('admin_dashboard'))
        self.assertTrue(Member.objects.filter(user=bare_su, role='admin').exists())

    def test_admin_member_crud_and_duplicate_username_validation(self):
        self.client.force_login(self.admin_user)
        # Duplicate username returns 200 with form error instead of 500
        res = self.client.post(reverse('member_create'), {
            'username': 'member_one',
            'first_name': 'Dup',
            'last_name': 'User',
            'email': 'dup@example.com',
            'phone': '9111111111',
            'address': 'Addr',
            'password': 'Password123',
            'confirm_password': 'Password123',
        })
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'already exists')

        # Valid member creation syncs Member.email
        res_ok = self.client.post(reverse('member_create'), {
            'username': 'member_three',
            'first_name': 'Three',
            'last_name': 'User',
            'email': 'm3@example.com',
            'phone': '9111111112',
            'address': 'Addr 3',
            'password': 'Password123',
            'confirm_password': 'Password123',
        })
        self.assertRedirects(res_ok, reverse('member_list'))
        m3 = Member.objects.get(user__username='member_three')
        self.assertEqual(m3.email, 'm3@example.com')

        # Deactivate & activate new member (no loans/dues)
        res_deact = self.client.post(reverse('member_delete', args=[m3.pk]))
        self.assertRedirects(res_deact, reverse('member_list'))
        m3.refresh_from_db()
        self.assertFalse(m3.is_active)
        res_act = self.client.post(reverse('member_activate', args=[m3.pk]))
        self.assertRedirects(res_act, reverse('member_list'))
        m3.refresh_from_db()
        self.assertTrue(m3.is_active)

    def test_role_isolation_and_cross_member_idor_denied(self):
        # Anonymous redirected to login
        self.assertEqual(self.client.get(reverse('admin_dashboard')).status_code, 302)
        self.assertEqual(self.client.get(reverse('member_dashboard')).status_code, 302)

        # Member cannot access admin endpoints
        self.client.force_login(self.other_user)
        for url_name in ['admin_dashboard', 'member_list', 'export_members', 'opening_dashboard', 'withdrawal_requests_admin_list']:
            res = self.client.get(reverse(url_name))
            self.assertEqual(res.status_code, 302)

        # Cross-member IDOR: other_member cannot access member's payment, loan, or withdrawal
        self.assertEqual(self.client.get(reverse('make_payment', args=[self.payment.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('loan_pay_online', args=[self.loan.pk])).status_code, 404)

        wr = WithdrawalRequest.objects.create(
            member=self.member,
            requested_amount=Decimal('500.00'),
            calculated_amount=Decimal('500.00'),
        )
        wd = Withdrawal.objects.create(
            member=self.member,
            withdrawal_request=wr,
            total_paid_amount=Decimal('500.00'),
            withdrawal_amount=Decimal('500.00'),
            status='Completed',
        )
        self.assertEqual(self.client.get(reverse('withdrawal_detail', args=[wr.pk])).status_code, 404)
        res_rcpt = self.client.get(reverse('withdrawal_receipt', args=[wd.pk]))
        self.assertRedirects(res_rcpt, reverse('dashboard'), fetch_redirect_response=False)

    def test_login_lockout_and_jwt_lifecycle(self):
        # JWT obtain
        res = self.client.post(
            reverse('token_obtain_pair'),
            data=json.dumps({'username': 'member_one', 'password': 'Password123'}),
            content_type='application/json',
        )
        self.assertEqual(res.status_code, 200)
        tokens = res.json()
        self.assertIn('access', tokens)
        self.assertIn('refresh', tokens)

        # JWT refresh works
        res_ref = self.client.post(
            reverse('token_refresh'),
            data=json.dumps({'refresh': tokens['refresh']}),
            content_type='application/json',
        )
        self.assertEqual(res_ref.status_code, 200)
        self.assertIn('access', res_ref.json())

        # Using access token as refresh token is rejected
        res_wrong = self.client.post(
            reverse('token_refresh'),
            data=json.dumps({'refresh': tokens['access']}),
            content_type='application/json',
        )
        self.assertEqual(res_wrong.status_code, 400)

        # Changing password invalidates old refresh token
        self.member_user.set_password('NewPassword123')
        self.member_user.save()
        res_after_pwd = self.client.post(
            reverse('token_refresh'),
            data=json.dumps({'refresh': tokens['refresh']}),
            content_type='application/json',
        )
        self.assertEqual(res_after_pwd.status_code, 403)

        # Deactivated member blocked on JWT obtain and refresh
        self.member.is_active = False
        self.member.save()
        res_deact = self.client.post(
            reverse('token_obtain_pair'),
            data=json.dumps({'username': 'member_one', 'password': 'NewPassword123'}),
            content_type='application/json',
        )
        self.assertEqual(res_deact.status_code, 403)

        # Brute-force login lockout
        for _ in range(8):
            self.client.post(
                reverse('token_obtain_pair'),
                data=json.dumps({'username': 'member_two', 'password': 'WrongPassword'}),
                content_type='application/json',
            )
        res_locked = self.client.post(
            reverse('token_obtain_pair'),
            data=json.dumps({'username': 'member_two', 'password': 'Password123'}),
            content_type='application/json',
        )
        self.assertEqual(res_locked.status_code, 429)

    def test_expired_jwt_rejected(self):
        # Craft an already-expired JWT signed with SECRET_KEY
        from django.conf import settings
        now = int(time.time())
        header = base64url_encode(json.dumps({'alg': 'HS256', 'typ': 'JWT'}).encode())
        payload = base64url_encode(json.dumps({
            'user_id': self.member_user.pk,
            'username': self.member_user.username,
            'token_type': 'refresh',
            'iat': now - 7200,
            'exp': now - 10,
        }).encode())
        sig_bytes = hmac.new(settings.SECRET_KEY.encode(), f'{header}.{payload}'.encode(), hashlib.sha256).digest()
        expired = f'{header}.{payload}.{base64url_encode(sig_bytes)}'
        res = self.client.post(
            reverse('token_refresh'),
            data=json.dumps({'refresh': expired}),
            content_type='application/json',
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn('expired', res.json()['detail'].lower())

    @patch('core.views.client')
    def test_pedi_checkout_callback_security_and_idempotency(self, mock_client):
        expected_total = (self.payment.amount + self.payment.calculate_penalty()).quantize(Decimal('0.01'))
        mock_client.order.create.return_value = {'id': 'order_pedi_1'}
        mock_client.utility.verify_payment_signature.return_value = None

        self.client.force_login(self.member_user)
        res_start = self.client.post(reverse('make_payment', args=[self.payment.pk]))
        self.assertEqual(res_start.status_code, 200)
        txn = Transaction.objects.get(razorpay_order_id='order_pedi_1')
        self.assertEqual(txn.amount, expected_total)

        # User without member_profile cannot confirm another member's order
        bare_user = User.objects.create_user(username='bare_user', password='Password123')
        self.client.force_login(bare_user)
        res_unauth = self.client.post(reverse('payment_success'), {
            'razorpay_order_id': 'order_pedi_1',
            'razorpay_payment_id': 'pay_pedi_1',
            'razorpay_signature': 'sig_ok',
        })
        self.assertEqual(res_unauth.status_code, 302)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'Pending')

        # Invalid signature rejected
        self.client.force_login(self.member_user)
        mock_client.utility.verify_payment_signature.side_effect = Exception('bad sig')
        self.client.post(reverse('payment_success'), {
            'razorpay_order_id': 'order_pedi_1',
            'razorpay_payment_id': 'pay_pedi_1',
            'razorpay_signature': 'sig_bad',
        })
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'Pending')

        # Valid signature settles once, duplicate callback is idempotent
        mock_client.utility.verify_payment_signature.side_effect = None
        self.client.post(reverse('payment_success'), {
            'razorpay_order_id': 'order_pedi_1',
            'razorpay_payment_id': 'pay_pedi_1',
            'razorpay_signature': 'sig_ok',
        })
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'Paid')
        self.assertEqual(self.payment.total_paid, expected_total)

        # Duplicate callback does not raise or alter paid totals
        res_dup = self.client.post(reverse('payment_success'), {
            'razorpay_order_id': 'order_pedi_1',
            'razorpay_payment_id': 'pay_pedi_1',
            'razorpay_signature': 'sig_ok',
        })
        self.assertRedirects(res_dup, reverse('member_payments'))
        self.assertEqual(Transaction.objects.filter(razorpay_order_id='order_pedi_1', status='Success').count(), 1)

    @patch('core.views.client')
    def test_loan_checkout_callback_idempotency_and_amount_tamper_guard(self, mock_client):
        mock_client.order.create.return_value = {'id': 'order_loan_1'}
        mock_client.utility.verify_payment_signature.return_value = None

        self.client.force_login(self.member_user)
        res = self.client.post(reverse('loan_pay_online', args=[self.loan.pk]), {'amount': '500.00'})
        self.assertEqual(res.status_code, 200)
        ltxn = LoanTransaction.objects.get(razorpay_order_id='order_loan_1')
        self.assertEqual(ltxn.amount, Decimal('550.00'))

        # Simulate two callbacks — only one LoanPayment created
        for _ in range(2):
            self.client.post(reverse('loan_payment_online_success'), {
                'razorpay_order_id': 'order_loan_1',
                'razorpay_payment_id': 'pay_loan_1',
                'razorpay_signature': 'sig_ok',
            })
        self.assertEqual(LoanPayment.objects.filter(loan=self.loan, transaction_id='pay_loan_1').count(), 1)
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.paid_amount, Decimal('500.00'))

    @override_settings(RAZORPAY_WEBHOOK_SECRET='whsec_test_secret')
    def test_razorpay_webhook_verification_and_idempotency(self):
        expected_total = (self.payment.amount + self.payment.calculate_penalty()).quantize(Decimal('0.01'))
        Transaction.objects.create(
            member=self.member,
            payment=self.payment,
            razorpay_order_id='order_wh_1',
            amount=expected_total,
            status='Created',
        )

        def sign_body(body_bytes):
            return hmac.new(b'whsec_test_secret', body_bytes, hashlib.sha256).hexdigest()

        # Invalid signature rejected
        bad_payload = json.dumps({'event': 'payment.captured', 'payload': {}}).encode()
        res_bad = self.client.post(
            reverse('razorpay_webhook'),
            data=bad_payload,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE='wrong_sig',
        )
        self.assertEqual(res_bad.status_code, 400)

        # Amount mismatch rejected
        mismatch_payload = json.dumps({
            'event': 'payment.captured',
            'payload': {'payment': {'entity': {'id': 'pay_wh_1', 'order_id': 'order_wh_1', 'amount': 100}}},
        }).encode()
        res_mismatch = self.client.post(
            reverse('razorpay_webhook'),
            data=mismatch_payload,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=sign_body(mismatch_payload),
        )
        self.assertEqual(res_mismatch.status_code, 400)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'Pending')

        # Valid capture settles payment and repeated delivery is idempotent
        valid_payload = json.dumps({
            'event': 'payment.captured',
            'payload': {
                'payment': {
                    'entity': {
                        'id': 'pay_wh_1',
                        'order_id': 'order_wh_1',
                        'amount': int(expected_total * 100),
                    }
                }
            },
        }).encode()
        sig = sign_body(valid_payload)
        res_ok1 = self.client.post(reverse('razorpay_webhook'), data=valid_payload, content_type='application/json', HTTP_X_RAZORPAY_SIGNATURE=sig)
        res_ok2 = self.client.post(reverse('razorpay_webhook'), data=valid_payload, content_type='application/json', HTTP_X_RAZORPAY_SIGNATURE=sig)
        self.assertEqual(res_ok1.status_code, 200)
        self.assertEqual(res_ok2.status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'Paid')

        # payment.failed marks Created order Failed
        LoanTransaction.objects.create(
            loan=self.loan,
            amount=Decimal('500.00'),
            base_amount=Decimal('500.00'),
            penalty_amount=Decimal('0.00'),
            razorpay_order_id='order_wh_fail',
            status='Created',
        )
        fail_payload = json.dumps({
            'event': 'payment.failed',
            'payload': {'payment': {'entity': {'id': 'pay_wh_fail', 'order_id': 'order_wh_fail'}}},
        }).encode()
        res_fail = self.client.post(
            reverse('razorpay_webhook'),
            data=fail_payload,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=sign_body(fail_payload),
        )
        self.assertEqual(res_fail.status_code, 200)
        self.assertEqual(LoanTransaction.objects.get(razorpay_order_id='order_wh_fail').status, 'Failed')

    def test_withdrawal_admin_forms_and_settlement_workflow(self):
        # Clear loan and pedi dues + exit membership
        self.payment.status = 'Paid'
        self.payment.base_amount_paid = Decimal('500.00')
        self.payment.total_paid = Decimal('500.00')
        self.payment.payment_date = timezone.now()
        self.payment.save()
        self.loan.status = 'Closed'
        self.loan.paid_amount = self.loan.total_payable
        self.loan.remaining_due = Decimal('0.00')
        self.loan.save()
        MemberPedi.objects.create(member=self.member, pedi=self.pedi, status='Exited')

        self.client.force_login(self.member_user)
        res_req = self.client.post(reverse('request_withdrawal'), {'remarks': 'Leaving committee'})
        self.assertRedirects(res_req, reverse('withdrawal_requests_list'))
        wr = WithdrawalRequest.objects.get(member=self.member)

        # Admin reject form renders input and works
        self.client.force_login(self.admin_user)
        res_rej_get = self.client.get(reverse('reject_withdrawal', args=[wr.pk]))
        self.assertContains(res_rej_get, 'name="reason"')

        # Admin approve -> process payment form renders payment_method & settles
        res_app = self.client.post(reverse('approve_withdrawal', args=[wr.pk]), {'notes': 'Approved'})
        self.assertRedirects(res_app, reverse('withdrawal_admin_detail', args=[wr.pk]))
        wd = Withdrawal.objects.get(withdrawal_request=wr)

        res_proc_get = self.client.get(reverse('process_withdrawal_payment', args=[wd.pk]))
        self.assertContains(res_proc_get, 'name="payment_method"')
        self.assertContains(res_proc_get, 'name="transaction_reference"')

        res_proc = self.client.post(reverse('process_withdrawal_payment', args=[wd.pk]), {
            'payment_method': 'Bank Transfer',
            'transaction_reference': 'UTR-12345',
            'notes': 'Paid via NEFT',
        })
        self.assertRedirects(res_proc, reverse('withdrawal_receipt', args=[wd.pk]))
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_active)

    def test_loan_application_window_and_atomic_approval(self):
        LoanApplicationSettings.objects.create(
            start_date=timezone.now().date() - timedelta(days=1),
            end_date=timezone.now().date() + timedelta(days=10),
            default_interest_rate=Decimal('12.00'),
            default_loan_duration_months=6,
            is_active=True,
        )
        # other_member has no active loan
        self.client.force_login(self.other_user)
        res_bad = self.client.post(reverse('apply_loan'), {'amount': 'not-a-number'})
        self.assertEqual(res_bad.status_code, 200)
        res_ok = self.client.post(reverse('apply_loan'), {'amount': '5000', 'purpose': 'Medical'})
        self.assertRedirects(res_ok, reverse('member_dashboard'))
        app = LoanApplication.objects.get(member=self.other_member)

        # Admin approves loan application via POST
        self.client.force_login(self.admin_user)
        res_app = self.client.post(reverse('approve_loan_application', args=[app.pk]), {
            'interest_rate': '12.0',
            'due_date': (timezone.now().date() + timedelta(days=90)).strftime('%Y-%m-%d'),
            'remarks': 'OK',
        })
        self.assertRedirects(res_app, reverse('admin_loan_applications'))
        app.refresh_from_db()
        self.assertEqual(app.status, 'Approved')
        self.assertIsNotNone(app.loan)

    def test_excel_exports(self):
        self.client.force_login(self.admin_user)
        for url_name, sheet in [
            ('export_members', 'Members'),
            ('export_payments', 'Payments'),
            ('export_loans', 'Loans'),
        ]:
            res = self.client.get(reverse(url_name))
            self.assertEqual(res.status_code, 200)
            wb = load_workbook(BytesIO(res.content))
            self.assertIn(sheet, wb.sheetnames)

    def test_all_primary_pages_render_without_template_errors(self):
        LoanApplicationSettings.objects.create(
            start_date=timezone.now().date() - timedelta(days=1),
            end_date=timezone.now().date() + timedelta(days=10),
            default_interest_rate=Decimal('10.00'),
            default_loan_duration_months=12,
            is_active=True,
        )
        Notice.objects.create(title='Test Notice', content='Hello', author=self.admin_user, is_active=True)

        # Public
        for name in ['login', 'password_reset_request', 'password_reset_done']:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

        # Admin pages
        self.client.force_login(self.admin_user)
        admin_urls = [
            ('admin_dashboard', []),
            ('member_list', []),
            ('member_create', []),
            ('member_edit', [self.member.pk]),
            ('pedi_list', []),
            ('pedi_create', []),
            ('pedi_edit', [self.pedi.pk]),
            ('assign_members', [self.pedi.pk]),
            ('pedi_payment_history_menu', []),
            ('pedi_payment_history', [self.pedi.pk]),
            ('monthly_payments_list', []),
            ('monthly_payments', [self.pedi.pk]),
            ('loan_list', []),
            ('loan_create', []),
            ('loan_edit', [self.loan.pk]),
            ('admin_loan_pay', [self.loan.pk]),
            ('admin_loan_payments', []),
            ('admin_loan_applications', []),
            ('admin_loan_settings', []),
            ('admin_loan_settings_history', []),
            ('reports', []),
            ('notice_list', []),
            ('notice_create', []),
            ('withdrawal_requests_admin_list', []),
            ('withdrawal_admin_list', []),
            ('opening_dashboard', []),
            ('opening_balance_list', []),
            ('create_system_opening_balance', []),
            ('member_opening_balance_list', []),
            ('create_member_opening_balance', []),
            ('import_opening_balances', []),
            ('opening_history', []),
            ('password_change', []),
        ]
        for name, args in admin_urls:
            res = self.client.get(reverse(name, args=args))
            self.assertEqual(res.status_code, 200, f'Admin page {name} returned {res.status_code}')

        # Member pages
        self.client.force_login(self.other_user)
        member_urls = [
            ('member_dashboard', []),
            ('member_payments', []),
            ('payment_history', []),
            ('member_loans', []),
            ('apply_loan', []),
            ('loan_payment_history', []),
            ('request_withdrawal', []),
            ('withdrawal_requests_list', []),
            ('member_notices', []),
            ('password_change', []),
        ]
        for name, args in member_urls:
            res = self.client.get(reverse(name, args=args))
            self.assertEqual(res.status_code, 200, f'Member page {name} returned {res.status_code}')
