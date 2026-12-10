# Implementation Plan — Pedi Loan Management System Modernization

## Guiding Principles
- Preserve 100% of existing features, URLs, financial formulas, permissions, and SQLite data.
- Keep changes modular, incremental, and verified by automated tests after each phase.
- Do not introduce unnecessary frontend frameworks; build a cohesive, responsive Bootstrap 5.3 + custom SaaS design system in Django templates and static CSS.

---

## Phase 1: Backup & Foundation (Steps 1–3)
1. **Git Safety Branch**: Create branch `feature/modernize-production` from current working state (or commit baseline audit docs cleanly) so all changes are reversible.
2. **Environment & Dependencies**:
   - Install `whitenoise` in `venv` and update `requirements.txt` cleanly (removing unused packages or keeping runtime dependencies accurate, adding `whitenoise`, `gunicorn`, `psycopg2-binary` documentation/support).
   - Fix `STATICFILES_DIRS` in `pedi_loan_system/settings.py` to point to `BASE_DIR / 'statics'` (and `BASE_DIR.parent / 'statics'` if present).
   - Update `.gitignore` with `!.env.example` and create `.env.example`.
3. **Database Migrations**:
   - Generate and verify `core/migrations/0009_*.py` for the `Meta.indexes` and `Meta.constraints` added to `Payment`, `Transaction`, and `LoanTransaction`.
   - Run `python manage.py makemigrations --check --dry-run` and `python manage.py test` to confirm clean baseline (all 23 existing tests passing).

---

## Phase 2: Backend Bug Fixes, Financial Hardening & Security
1. **Razorpay Gateway & Webhook**:
   - Wire `POST /webhooks/razorpay/` (`razorpay_webhook`) in `core/views.py` and `core/urls.py`, verifying `X-Razorpay-Signature` with `RAZORPAY_WEBHOOK_SECRET` using `hmac.compare_digest` (constant-time).
   - Handle `payment.captured` / `order.paid` via `settle_captured_order` (validating order, payment id, amount in paise, idempotency) and `payment.failed` via `mark_gateway_order_failed`.
   - Refactor `payment_success` and `loan_payment_online_success` to use `user_may_confirm_member_record` and `settle_captured_order` so browser callbacks and webhooks share one atomic, idempotent settlement path.
   - Guard `make_payment` against `is_cancelled=True` and add clean error handling for Razorpay order creation failures.
2. **Health Check**:
   - Wire `GET /health/` (`health_check`) checking DB connectivity (`SELECT 1`) and returning HTTP 200 JSON (503 on DB error).
3. **Form, View & CSRF Hardening**:
   - Fix `withdrawals/forms.py` & `withdrawals/views.py`: add `WithdrawalRejectionForm` and `WithdrawalProcessForm` (or split approval notes vs payment processing) and pass `form` to `reject_withdrawal` and `process_withdrawal_payment`.
   - Fix `MemberForm` duplicate `username`/`email` validation and sync `Member.email`.
   - Fix `apply_loan` input parsing (`InvalidOperation`), `approve_loan_application` atomicity & input parsing, `admin_loan_settings` validate-before-deactivate atomicity, `assign_members` atomic validation.
   - Convert `reject_member_exit_request` and `reject_loan_application` triggers in templates to `POST` forms with CSRF tokens (while preserving view safety).
   - Fix `withdrawal_receipt` superuser check.
4. **JWT & Auth Hardening**:
   - Enforce `member_profile.is_active` in `token_refresh` and `JWTAuthentication`.
   - Invalidate tokens issued prior to a user's password change (e.g., `pwd_ts` claim or session/password hash check) without breaking existing `/api/token/` and `/api/token/refresh/` JSON contracts.
   - Add DRF `DEFAULT_THROTTLE_CLASSES` / `DEFAULT_THROTTLE_RATES` for API endpoints.
5. **Query Optimization**:
   - Add `select_related` / `prefetch_related` in `admin_dashboard`, `export_*_excel`, `member_list`, `loan_list`, `pedi_payment_history`, `withdrawal_*` views.

---

## Phase 3: Complete Premium Fintech SaaS UI/UX Redesign
1. **Design System (`statics/css/app.css` & `core/templates/base.html`)**:
   - Upgrade to Bootstrap 5.3 + Inter font + refined fintech color palette (deep slate sidebar, crisp off-white canvas `#f8fafc`, emerald/indigo/amber/rose semantic tokens, tabular numerals `font-variant-numeric: tabular-nums`, elevated cards, subtle transitions).
   - Fix `base.html`: use `nav_role`, map Django `error` message tag to Bootstrap `danger`, remove blocking `beforeunload` overlay on downloads, add responsive mobile offcanvas sidebar + top header with user badge & quick actions.
   - Unify pagination (`includes/pagination_controls.html`) and reusable UI styles across all 3 apps (`core`, `withdrawals`, `opening_balance`).
2. **Page-by-Page Redesign**:
   - **Auth Pages**: `login.html`, `password_reset.html`, `password_reset_done.html`, `password_reset_confirm.html`, `password_change.html` — centered fintech card layout with brand header.
   - **Dashboards**: `admin_dashboard.html` (organized KPI sections: Treasury/Opening Fund, Pedi Collections, Loan Portfolio, Pending Actions, styled Chart.js canvas, clean tables); `member_dashboard.html` (personal summary cards, loan applications, active loans, recent payments).
   - **Admin CRUD & Operations**: `member_list.html`, `member_form.html`, `pedi_list.html`, `pedi_form.html`, `assign_members.html`, `pedi_payment_history_menu.html`, `pedi_payment_history.html`, `monthly_payments.html`, `loan_list.html`, `loan_form.html`, `admin_loan_pay.html`, `admin_loan_payments.html`, `admin_loan_applications.html` (fix missing `<tr>`!), `approve_loan_application.html`, `admin_loan_settings.html`, `admin_loan_settings_history.html`, `reports.html`, `notice_list.html`, `notice_form.html`, `confirm_delete.html`, `member_exit.html`.
   - **Member Pages**: `member_payments.html`, `payment_history.html`, `make_payment.html`, `payment_gateway.html`, `member_loans.html`, `loan_pay_online.html`, `loan_payment_gateway.html`, `loan_payment_history.html`, `apply_loan.html`, `member_notices.html`.
   - **Withdrawals & Opening Balance**: All 10 `withdrawals` templates (including fixing `withdrawal_admin_detail.html` label, `withdrawal_process_payment.html`, `withdrawal_reject_form.html`, `withdrawal_approve_form.html`, `withdrawal_receipt.html`) and all 7 `opening_balance` templates.

---

## Phase 4: Production Deployment Configuration & Documentation
- Separate/configurable production settings via environment variables (`DEBUG`, `SECRET_KEY`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `CORS_ALLOWED_ORIGINS`, `DB_ENGINE`, HTTPS/HSTS/cookies, `EMAIL_BACKEND` SMTP support).
- Add `Procfile` / `gunicorn.conf.py` / `PRODUCTION_SETUP.md` (covering PostgreSQL migration from SQLite via `dumpdata`/`loaddata`, `collectstatic`, Gunicorn, Nginx reverse proxy, backups, monitoring).
- Update `README.md` and `.env.example`.

---

## Phase 5: Comprehensive Testing & Final Verification
- Expand automated tests (`core/tests_security_and_workflows.py` or per-app test modules) covering:
  - Admin & Member auth, login lockout, password change/reset, role isolation, cross-member IDOR denial.
  - JWT obtain, refresh, invalid/expired token, deactivated member, password-change invalidation.
  - Pedi schedule generation, penalty calculation/freezing, monthly bulk cash collection, member exit & future payment cancellation.
  - Loans creation, application window & approval, cash & online payment breakdown/closure.
  - Razorpay checkout callbacks: valid signature, invalid signature, duplicate/idempotent callbacks, mismatched amounts, unauthorized user without `member_profile`.
  - Razorpay webhook: valid signature (`payment.captured`, `order.paid`, `payment.failed`), invalid signature, repeated webhook delivery, amount mismatch.
  - Withdrawals: eligibility, approval, rejection form rendering & submission, payment processing form rendering & submission, member deactivation.
  - Opening balances: system/member creation, CSV/XLSX import, audit log, available balance calculation.
  - Excel exports (`members.xlsx`, `payments.xlsx`, `loans.xlsx`) and `/health/`.
- Run full `python manage.py test` and `python manage.py check --deploy` (with production env simulation) and fix any issues.
