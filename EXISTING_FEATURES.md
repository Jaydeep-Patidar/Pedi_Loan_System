# Existing Features — Pedi Loan Management System

Comprehensive, source-verified inventory of the Pedi Loan Management System (`d:\Deepak\pedi_loan_system\pedi_loan_system`). Every technology, module, page, role, model, workflow, and integration below is verified directly against the codebase.

---

## 1. Verified Technology Stack

| Component | Verified in Source | Notes |
| --- | --- | --- |
| **Language** | Python 3.13 (in `venv`) | Django 4.2 compatible |
| **Web Framework** | Django 4.2.7 | `requirements.txt` |
| **API Framework** | Django REST Framework 3.14.0 | Used for `/api/token/` and `/api/token/refresh/` (`@api_view`) |
| **Authentication** | Django Session Auth + Custom HS256 JWT (`core/authentication.py`) | Not `djangorestframework-simplejwt`; custom HMAC-SHA256 JWT |
| **Database** | SQLite (`db.sqlite3`) default; PostgreSQL env toggle in `settings.py` | `psycopg2-binary` not yet in `requirements.txt` |
| **Payment Gateway** | Razorpay Python SDK 1.4.2 + Checkout.js | Server-side order creation and signature verification |
| **Excel Export / Import** | `openpyxl` 3.1.2 + Python `csv` | Exports members, payments, loans, import template; imports CSV/XLSX |
| **PDF Support** | Browser print-to-PDF CSS (`@media print` in `withdrawal_receipt.html`) | No Python PDF generation library installed |
| **CORS** | `django-cors-headers` 4.3.1 | Configured via `CORS_ALLOWED_ORIGINS` env var |
| **Static Files** | Django `staticfiles` (`statics/css/app.css`, `staticfiles/`) | `WhiteNoiseMiddleware` referenced in `settings.py`, package missing from `venv`/`requirements.txt` |
| **Frontend** | Server-rendered Django Templates + Bootstrap 5.1.3 + Font Awesome 6.0.0 + Chart.js | Loaded via CDN in `base.html` and `admin_dashboard.html` |
| **Email** | `django.core.mail.backends.console.EmailBackend` | Used for password reset links |

---

## 2. Django Apps & Modules

| App / Module | Responsibility |
| --- | --- |
| `pedi_loan_system/` | Root `settings.py`, root `urls.py`, `wsgi.py`, `asgi.py` |
| `core/` | Authentication, custom JWT, login throttling, member CRUD, pedi management, member-pedi assignment & exits, monthly payment schedules & collection, loan issuance/repayment/applications/settings, Razorpay checkout & settlement (`utils_gateway.py`, `utils_payment.py`, `utils_loan_payment.py`), notices, Excel exports, `seed_data` management command |
| `withdrawals/` | Withdrawal eligibility checks (`eligibility.py`), settlement calculation (`services.py`), member withdrawal requests, admin approval/rejection/payment processing, printable settlement receipt |
| `opening_balance/` | System-wide opening cash balance, per-member cutover net balance, live available fund pool accounting (`services.py`, `utils.py`), CSV/XLSX bulk import, immutable JSON audit log (`OpeningBalanceAuditLog`) |

Django Admin (`/admin/`) registers `Member`, `Pedi`, `MemberPedi`, `Payment`, `Loan`, `LoanPayment`, `LoanTransaction`, `Transaction`, `LoanApplicationSettings`, `LoanApplication`, `Notice`, `WithdrawalRequest`, `Withdrawal`, `SystemOpeningBalance`, `MemberOpeningBalance`, and `OpeningBalanceAuditLog`.

---

## 3. User Roles & Permissions

Roles are stored on `Member.role` (`admin` / `member`) paired with `auth.User` via `OneToOneField` (`related_name='member_profile'`).

| Role | Enforcement Mechanism | Access Scope |
| --- | --- | --- |
| **Admin** | `@admin_required` (`Member.role == 'admin'` or `user.is_superuser`) | Full staff dashboard, member CRUD & activation, pedi management, monthly collections, loans, loan applications & settings, withdrawals, opening balances, Excel exports, notices |
| **Member** | `@member_required` (`Member.role == 'member'` and `Member.is_active == True`) | Member dashboard, own pedi payments & Razorpay checkout, own payment history, exit requests, own loans & online repayment, loan application (within active window), withdrawal requests & receipts, active notices |
| **Django Superuser** | Treated as admin by `@admin_required` even without a `Member` profile | `/dashboard/` auto-creates an admin `Member` profile if absent |
| **Inactive Member** | Blocked at `login_view`, `token_obtain_pair`, `dashboard`, and `@member_required` | Redirected to logout/login or rejected with HTTP 403 on JWT |

> Note: There is no public self-registration page; administrators create member accounts via `/members/create/`.

---

## 4. Complete Page & URL Inventory

### 4.1 Public, Authentication & Account
| URL | Name | View | Functionality |
| --- | --- | --- | --- |
| `/` | — | inline redirect | Redirects to `login` |
| `/login/` | `login` | `core.views.login_view` | Session login with cache-based brute-force lockout (8 failures / 15m lock) and active-member check |
| `/logout/` | `logout` | `core.views.logout_view` | Session logout, redirects to `login` |
| `/password-reset/` | `password_reset_request` | `core.views.password_reset_request` | Sends password reset link via Django email backend |
| `/password-reset/done/` | `password_reset_done` | `core.views.password_reset_done` | Confirmation screen |
| `/password-reset-confirm/<uidb64>/<token>/` | `password_reset_confirm` | `core.views.password_reset_confirm` | Validates token and sets new password |
| `/password-change/` | `password_change` | `core.views.password_change` | Logged-in password change |
| `/dashboard/` | `dashboard` | `core.views.dashboard` | Ensures `Member` profile exists, checks active status, routes to `admin_dashboard` or `member_dashboard` |
| `/admin/` | Django Admin | `admin.site.urls` | Built-in Django admin interface |

### 4.2 Admin Pages (`core`)
| URL | Name | Functionality |
| --- | --- | --- |
| `/admin-dashboard/` | `admin_dashboard` | KPI cards (members, pedi collections, fines, overdue count, loan collection, loan profit/fines, pending exits/withdrawals, opening balance fund summary), monthly Chart.js bar chart, recent payments/withdrawals/members, pending exit & withdrawal tables |
| `/members/` | `member_list` | Search, status filter (`Active`/`Inactive`), sorting, pagination |
| `/members/create/` | `member_create` | Create `User` + `Member` with password complexity rules |
| `/members/<pk>/edit/` | `member_edit` | Edit user & member details, optional password reset, activate button if inactive |
| `/members/<pk>/delete/` | `member_delete` | Soft-deactivates member & user (blocked if active loans or pending pedi dues exist) |
| `/members/<pk>/activate/` | `member_activate` | Reactivates member & user |
| `/pedis/` | `pedi_list` | Search, filter, sort, paginate pedi committees |
| `/pedis/create/` | `pedi_create` | Create pedi with duration, monthly amount, due day, penalty rules |
| `/pedis/<pk>/edit/` | `pedi_edit` | Edit pedi (financial & penalty fields locked once members or payments exist) |
| `/pedis/<pedi_id>/assign/` | `assign_members` | Assign active members to active pedi; generates monthly `Payment` schedule; manage exit requests |
| `/pedis/payment-history/` | `pedi_payment_history_menu` | Select a pedi to view payment ledger |
| `/pedis/<pedi_id>/payment-history/` | `pedi_payment_history` | Searchable, sortable, paginated payment history for a pedi |
| `/pedis/<pedi_id>/members/<member_id>/exit/` | `pedi_member_exit` | Admin exits member from pedi and cancels future pending payments |
| `/pedis/<pedi_id>/members/<member_id>/exit-reject/` | `reject_member_exit_request` | Rejects member's exit request and restores `Active` membership |
| `/payments/` & `/payments/monthly/<pedi_id>/` | `monthly_payments_list` / `monthly_payments` | Filter by Pedi, month, year; preview penalty breakdown; bulk-confirm cash payments atomically |
| `/loans/` | `loan_list` | Search, status filter, sort, paginate loans |
| `/loans/create/` | `loan_create` | Issue loan directly (validates against `calculate_available_balance()`) |
| `/loans/<pk>/edit/` | `loan_edit` | Edit loan (financial fields locked once `LoanPayment` rows exist) |
| `/loans/<loan_id>/admin-pay/` | `admin_loan_pay` | Record cash loan repayment with live EMI + penalty breakdown |
| `/staff/loan-payments/` | `admin_loan_payments` | Searchable, sortable, paginated ledger of all loan repayments |
| `/staff/loan-applications/` | `admin_loan_applications` | Review member loan applications |
| `/staff/loan-application/<pk>/approve/` | `approve_loan_application` | Approve application (checks available fund) and create `Loan` |
| `/staff/loan-application/<pk>/reject/` | `reject_loan_application` | Reject pending application |
| `/staff/loan-settings/` | `admin_loan_settings` | Configure active application window, default rate/duration, and loan penalty rules |
| `/staff/loan-settings/history/` | `admin_loan_settings_history` | Paginated history of past `LoanApplicationSettings` versions |
| `/reports/` | `reports` | Export hub |
| `/export/members/` | `export_members` | Downloads `members.xlsx` |
| `/export/payments/` | `export_payments` | Downloads `payments.xlsx` |
| `/export/loans/` | `export_loans` | Downloads `loans.xlsx` |
| `/notices/` | `notice_list` | Search, filter, sort, paginate notices |
| `/notices/create/` | `notice_create` | Create notice |
| `/notices/<pk>/edit/` | `notice_edit` | Edit notice |
| `/notices/<pk>/delete/` | `notice_delete` | Delete notice (with confirmation page) |

### 4.3 Admin Pages (`withdrawals` & `opening_balance`)
| URL | Name | Functionality |
| --- | --- | --- |
| `/staff/withdrawal/requests/` | `withdrawal_requests_admin_list` | Filter/search withdrawal requests with status counts & live eligibility snapshot |
| `/staff/withdrawal/<pk>/` | `withdrawal_admin_detail` | Detailed eligibility, calculation breakdown, and actions |
| `/staff/withdrawal/<pk>/approve/` | `approve_withdrawal` | Approves pending request and creates pending `Withdrawal` settlement |
| `/staff/withdrawal/<pk>/reject/` | `reject_withdrawal` | Rejects pending withdrawal request with reason |
| `/staff/withdrawal/transactions/` | `withdrawal_admin_list` | List all withdrawal settlement transactions |
| `/staff/withdrawal/<pk>/process/` | `process_withdrawal_payment` | Marks settlement `Completed`, deactivates member/user, exits memberships, cancels future pedi payments |
| `/staff/opening-balance/` | `opening_dashboard` | Fund position breakdown, reserve calculation, recent audit log |
| `/staff/opening-balance/system/` | `opening_balance_list` | List system opening balances |
| `/staff/opening-balance/system/create/` | `create_system_opening_balance` | Set active system opening cash (archives previous active row) |
| `/staff/opening-balance/system/<pk>/edit/` | `edit_system_opening_balance` | Edit active system opening balance |
| `/staff/opening-balance/members/` | `member_opening_balance_list` | List member cutover balances |
| `/staff/opening-balance/members/create/` | `create_member_opening_balance` | Create/update member opening balance |
| `/staff/opening-balance/members/<pk>/edit/` | `member_opening_edit` | Edit member opening balance |
| `/staff/opening-balance/import/` | `import_opening_balances` | Bulk import member opening balances from `.csv` or `.xlsx` |
| `/staff/opening-balance/import/template/` | `opening_balance_import_template` | Download `member_opening_balance_template.xlsx` |
| `/staff/opening-balance/history/` | `opening_history` | Searchable, filterable immutable audit log |

### 4.4 Member Pages
| URL | Name | Functionality |
| --- | --- | --- |
| `/member-dashboard/` | `member_dashboard` | Personal KPIs (total paid, withdrawable balance, loan due, active loans, opening balance summary if present), loan applications table, active loans, recent payments |
| `/member/payments/` | `member_payments` | Accordion by Pedi showing current/past installments (never future months), penalty breakdown, Pay Now button, and Exit Request button |
| `/member/payment-history/` | `payment_history` | Paid pedi installments with base/penalty/total & transaction IDs |
| `/member/make-payment/<payment_id>/` | `make_payment` | Payment breakdown screen & Razorpay order creation |
| `/member/payment-success/` | `payment_success` | POST callback verifying Razorpay signature and completing payment |
| `/member/loans/` | `member_loans` | Member's loans with remaining due, overdue days, accrued penalty, and Pay Online action |
| `/loan/<loan_id>/pay-online/` | `loan_pay_online` | Custom EMI portion entry + automatic outstanding penalty preview + Razorpay checkout |
| `/loan/payment/online-success/` | `loan_payment_online_success` | POST callback verifying Razorpay signature and recording `LoanPayment` |
| `/member/loan-payments/` | `loan_payment_history` | Member's loan repayment ledger |
| `/apply-loan/` | `apply_loan` | Submit loan application within active `LoanApplicationSettings` window (blocked if active loan or pending application exists) |
| `/member/pedis/<pedi_id>/exit-request/` | `member_pedi_exit_request` | Request/update exit from an active pedi membership |
| `/member/withdrawal/request/` | `request_withdrawal` | Eligibility checklist, withdrawable breakdown, submit final settlement request |
| `/member/withdrawal/requests/` | `withdrawal_requests_list` | Member's withdrawal request history |
| `/member/withdrawal/<pk>/` | `withdrawal_detail` | Member's request detail & receipt link |
| `/withdrawal/<pk>/receipt/` | `withdrawal_receipt` | Print-ready final settlement receipt (accessible to owning member, processor, or admin) |
| `/member/notices/` | `member_notices` | Active notices |

---

## 5. API Endpoints

| Method | URL | Auth | Behavior |
| --- | --- | --- | --- |
| `POST` | `/api/token/` | `AllowAny` | Validates `username` & `password` (with login throttling and active member check); returns `{ "access": ..., "refresh": ... }` |
| `POST` | `/api/token/refresh/` | `AllowAny` | Validates refresh JWT (`token_type == 'refresh'`) and active user; returns `{ "access": ... }` |

- `JWTAuthentication` (`core/authentication.py`) accepts `Authorization: Bearer <access>`.
- Access token lifetime: 3600s (1 hour). Refresh token lifetime: 86400s (24 hours).
- Signed with HS256 using `settings.SECRET_KEY`.

---

## 6. Database Models & Relationships

### `core`
- **`Member`**: `OneToOneField(User, related_name='member_profile')`, `email`, `phone`, `address`, `role` (`admin`/`member`), `joined_date`, `is_active`.
- **`Pedi`**: `name`, `duration_months`, `monthly_amount`, `monthly_due_day` (1–28), `start_date`, `end_date` (auto-computed via `relativedelta`), `is_active`, `pedi_status` (`Active`/`Completed`/`Closed`), penalty config (`penalty_enabled`, `grace_days`, `enable_late_fee_per_day`, `late_fee_per_day`, `enable_fixed_penalty`, `fixed_penalty_amount`, `enable_percentage_penalty`, `percentage_penalty_rate`). Locks financial fields after memberships or payments exist.
- **`MemberPedi`**: `ForeignKey(Member)`, `ForeignKey(Pedi)`, `unique_together=('member', 'pedi')`, membership/exit timestamps and reasons, `status` (`Active`, `Exit Requested`, `Completed`, `Defaulted`, `Exited`).
- **`Payment`**: `ForeignKey(Member)`, `ForeignKey(Pedi)`, `unique_together=('member', 'pedi', 'month', 'year')`, `amount`, `status` (`Pending`/`Paid`/`Overdue`), `due_date`, `payment_date`, `payment_completed_at`, `grace_days_used`, `payment_method` (`Cash`/`Online`), `transaction_id`, `razorpay_order_id`, `razorpay_payment_id`, frozen amounts (`base_amount_paid`, `penalty_paid`, `total_paid`), per-payment penalty rule snapshot, `is_cancelled`.
- **`Loan`**: `ForeignKey(Member)`, `amount`, `interest_rate`, `total_payable` (`amount + amount * interest_rate / 100` flat interest), `paid_amount`, `remaining_due`, `issued_date`, `due_date`, penalty config fields, `overdue_days` (stored column + method on instance), `penalty_amount`, `penalty_status`, `status` (`Active`/`Closed`). Locks `amount`, `interest_rate`, `total_payable` after `LoanPayment` exists.
- **`LoanPayment`**: `ForeignKey(Loan)`, `amount`, `base_amount_paid`, `penalty_paid`, `total_paid`, `grace_days_used`, `payment_completed_at`, `payment_date`, `transaction_id`, `payment_method` (`Online`/`Cash`). `save()` updates parent `Loan` inside `select_for_update()`.
- **`Transaction`** & **`LoanTransaction`**: Razorpay order tracking (`razorpay_order_id`, `razorpay_payment_id`, `razorpay_signature`, `amount`, `status`: `Created`/`Success`/`Failed`; `LoanTransaction` also stores `base_amount` and `penalty_amount`).
- **`LoanApplicationSettings`**: Application window (`start_date`, `end_date`), `default_interest_rate`, `default_loan_duration_months`, penalty defaults, `is_active` (only one active row).
- **`LoanApplication`**: `ForeignKey(Member)`, `OneToOneField(Loan, null=True)`, `requested_amount`, `purpose`, `status` (`Pending`/`Approved`/`Closed`/`Rejected`), remarks, approved rate/due date.
- **`Notice`**: `title`, `content`, `is_active`, `author` (`ForeignKey(User)`), timestamps.

### `withdrawals`
- **`WithdrawalRequest`** (`db_table = 'core_withdrawalrequest'`): `ForeignKey(Member)`, `requested_amount`, `calculated_amount`, `status` (`Pending`/`Approved`/`Rejected`/`Withdrawn`), `remarks`.
- **`Withdrawal`** (`db_table = 'core_withdrawal'`): `ForeignKey(Member)`, `OneToOneField(WithdrawalRequest, null=True)`, `total_paid_amount`, `total_penalties_paid`, `withdrawal_amount`, `payment_method` (`Cash`/`Bank Transfer`/`Cheque`), `transaction_reference`, `status` (`Pending`/`Completed`/`Failed`), `processed_by` (`ForeignKey(User)`), `processed_at`, `notes`, `reason`. `mark_completed()` atomically deactivates member & user, marks memberships `Exited`, and cancels future pending payments.

### `opening_balance`
- **`SystemOpeningBalance`**: `amount`, `opening_date`, `description`, `created_by`, `updated_by`, `is_active` (enforces single active row in `clean()`/`save()`).
- **`MemberOpeningBalance`**: `OneToOneField(Member)`, `opening_contribution_balance`, `opening_notes`, `created_by`, `updated_by`, `is_active`.
- **`OpeningBalanceAuditLog`**: `record_type` (`system`/`member`), `record_id`, `member`, `action` (`created`/`updated`/`deactivated`/`imported`), `old_values` (JSON), `new_values` (JSON), `performed_by`, `performed_at`, `notes`.

---

## 7. Key Business Workflows & Financial Rules

1. **Pedi Installment Penalty**: Penalty applies only when `penalty_enabled=True`, payment is not `Paid`, payment month/year is not in the future, and `today > due_date + grace_days`. Formula sums enabled rules: `days * late_fee_per_day`, `fixed_penalty_amount`, `amount * percentage_penalty_rate / 100`. Paying freezes `base_amount_paid`, `penalty_paid`, `total_paid`, and `grace_days_used`.
2. **Loan Totals & Penalties**: Flat interest (`amount + amount * interest_rate / 100`). Accrued penalty uses `due_date + grace_days` and loan penalty flags; `get_outstanding_penalty()` subtracts `total_penalty_paid()` from accrued penalty. Loan closes only when both `remaining_due <= 0` and `get_outstanding_penalty() <= 0`.
3. **System Available Cash Pool** (`opening_balance.services.calculate_system_available_balance()`):
   `SystemOpening + Software Pedi Contributions + Software Pedi Fines + Loan Base Repayments + Realized Loan Interest − Completed Withdrawals − Active Loan Principal Distributed` (clamped at `>= 0.00`).
4. **Member Withdrawable Amount** (`opening_balance.services.calculate_member_withdrawable_amount()`):
   `Member Opening Net Balance + Software Pedi Contributions − Completed Software Withdrawals` (contribution-only; fines/penalties are neither added nor subtracted from withdrawable pool).
5. **Withdrawal Eligibility**: All loans must be `Closed` (no pending applications, no remaining due, no unpaid loan penalty); all current/past pedi dues must be `Paid`; all pedi memberships must be `Completed`, `Exited`, or `Defaulted`; no open (`Pending`/`Approved`) withdrawal request.
6. **Razorpay Online Payments**: Server creates Razorpay order in paise (`rupees_to_paise`), stores `Transaction`/`LoanTransaction` with `Created` status, renders Checkout.js with `RAZORPAY_KEY_ID`, then verifies HMAC signature via `client.utility.verify_payment_signature()` in POST callback inside `transaction.atomic()` with `select_for_update()`.

---

## 8. Existing Integrations

- **Razorpay Checkout**: `core/views.py` (`make_payment`, `payment_success`, `loan_pay_online`, `loan_payment_online_success`) + `core/utils_gateway.py` (`settle_captured_order`, `mark_gateway_order_failed`). Webhook endpoint is not yet routed.
- **Excel (`openpyxl`) & CSV**: `core/views.py` (`export_members_excel`, `export_payments_excel`, `export_loans_excel`) and `opening_balance/views.py` (`import_opening_balances`, `download_import_template`).
- **Email**: Django console backend for password reset.
