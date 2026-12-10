# Project Audit — Bugs, Security Risks & Technical Debt

Detailed audit of `pedi_loan_system` prior to Phase 2–10 remediation. No financial formulas were altered during this audit.

---

## 1. Critical Runtime & Packaging Issues

| # | Severity | Location | Finding |
| --- | --- | --- | --- |
| 1 | **Critical** | `pedi_loan_system/settings.py`, `requirements.txt`, `venv` | `whitenoise.middleware.WhiteNoiseMiddleware` is enabled in `MIDDLEWARE` and `CompressedManifestStaticFilesStorage` in `STORAGES`, but `whitenoise` is **not installed** in `venv` and **missing from `requirements.txt`**. Running any Django HTTP view (and 2 existing `opening_balance` tests) fails with `ModuleNotFoundError: No module named 'whitenoise'`. |
| 2 | **High** | `core/models.py`, `core/migrations/` | Uncommitted `Meta.indexes` and `Meta.constraints` (`uniq_payment_razorpay_payment_id`, `uniq_loan_txn_razorpay_payment`, `uniq_txn_razorpay_payment`, etc.) were added to `core/models.py` without generating a Django migration (`0009_*.py`). |
| 3 | **High** | `pedi_loan_system/settings.py` (line 111) | `_extra_static = BASE_DIR.parent / 'statics'` points outside the Django project root (`d:\Deepak\pedi_loan_system\statics`), whereas the actual `statics/css/app.css` resides at `BASE_DIR / 'statics'`. |
| 4 | **Medium** | `requirements.txt` | Contains dev/unrelated packages (`fabric`, `paramiko`, `Faker`, `bcrypt`, `PyNaCl`) and lacks `whitenoise`, `gunicorn`, and `psycopg2-binary` (or documented optional production extras). |

---

## 2. Confirmed Functional & UI Bugs

| # | Severity | Location | Finding |
| --- | --- | --- | --- |
| 5 | **High** | `withdrawals/views.py` (`process_withdrawal_payment`), `withdrawal_process_payment.html` | Template renders `{{ form.payment_method }}`, `{{ form.transaction_reference }}`, `{{ form.notes }}`, but `process_withdrawal_payment` passes `context = {'withdrawal': withdrawal}` **without `form`**. Payment method and transaction reference inputs do not render at all. |
| 6 | **High** | `withdrawals/views.py` (`reject_withdrawal`), `withdrawal_reject_form.html` | Template renders `{{ form.reason }}`, but `reject_withdrawal` passes `context = {'request_obj': wr}` **without `form`**. The rejection reason textarea does not render. |
| 7 | **Medium** | `withdrawals/views.py` (`approve_withdrawal`), `withdrawal_approve_form.html` | Renders `WithdrawalApprovalForm` (`payment_method`, `transaction_reference`, `notes`), giving admins payment-method/reference fields whose values are silently ignored during approval (they are only recorded later in `process_withdrawal_payment`). |
| 8 | **Medium** | `withdrawals/templates/withdrawals/withdrawal_admin_detail.html` | Breakdown row displays `Unpaid Penalties/Fines Due: - ₹ ...`, implying penalties are deducted from `withdrawable_amount`, whereas `calculate_withdrawal_amount` is contribution-only (`opening + software_contrib - software_withdrawn`). |
| 9 | **Medium** | `core/templates/admin_loan_applications.html` (line 33) | Missing opening `<tr>` tag inside `{% for app in applications %}` loop, breaking HTML table layout. |
| 10 | **Low** | `core/templates/loan_list.html`, `member_loans.html`, `assign_members.html` | Empty-state `colspan` values (`8`, `9`, `4`) do not match header column counts (`10`, `11`, `5`). |
| 11 | **Medium** | `core/templates/base.html` | (a) Reads `user.member_profile.role` directly instead of `nav_role` context processor, risking `RelatedObjectDoesNotExist` for superusers without a profile. (b) Uses `alert-{{ message.tags }}`, so Django `error` messages render as `alert-error` (unstyled in Bootstrap 5 instead of `alert-danger`). (c) Global `beforeunload` handler activates the full-screen loading overlay on file downloads (`/export/*`, template downloads), leaving the spinner stuck. |
| 12 | **Medium** | `core/forms.py` (`MemberForm`) | (a) No duplicate `username` / `email` validation before `User.objects.create_user()` / `user.save()`, causing unhandled `IntegrityError` 500s. (b) `Member.email` is never populated/updated from `cleaned_data['email']` during `MemberForm.save()`. |
| 13 | **Medium** | `core/views.py` (`apply_loan`, `approve_loan_application`, `admin_loan_settings`) | (a) `apply_loan` parses `Decimal(request.POST.get('amount', 0))` without exception handling (500 on invalid input). (b) `approve_loan_application` lacks `transaction.atomic()`, input error handling on rate/date, and duplicate-active-loan guard. (c) `admin_loan_settings` deactivates active settings *before* calling `new_settings.full_clean()`, leaving zero active settings if validation fails. |
| 14 | **Medium** | `core/views.py` (`make_payment`) | Does not filter `is_cancelled=False` when fetching `Payment`, and lacks exception handling around `client.order.create(...)` (unlike `loan_pay_online`). |
| 15 | **Low** | `core/views.py` (`assign_members`) | Calls `Member.objects.get(pk=member_id)` without validation or `transaction.atomic()`. |

---

## 3. Security & Financial Integrity Findings

| # | Severity | Location | Finding |
| --- | --- | --- | --- |
| 16 | **High** | `core/views.py`, `core/urls.py` | **No Razorpay Webhook endpoint.** `core/utils_gateway.py` (`settle_captured_order`, `mark_gateway_order_failed`) and `RAZORPAY_WEBHOOK_SECRET` exist, but no webhook view or URL route is wired. If a browser closes or network drops after payment capture, the payment stays `Pending`/`Created`. |
| 17 | **Medium** | `core/views.py` (`loan_payment_online_success`, `payment_success`) | `loan_payment_online_success` checks `if hasattr(request.user, 'member_profile'):` — a logged-in user without a `member_profile` bypasses ownership checks! Neither callback delegates to `settle_captured_order` + `user_may_confirm_member_record`. |
| 18 | **Medium** | `core/views.py` (`reject_member_exit_request`, `reject_loan_application`) | State-mutating actions triggered via `GET` requests (`<a href="...">`) instead of `POST` with CSRF protection. |
| 19 | **Medium** | `core/views.py` (`token_refresh`) & `core/authentication.py` | Refresh endpoint checks `user.is_active` but does not check `member_profile.is_active` for deactivated members, nor does it check if user password changed after token `iat` (allowing stolen tokens to survive password resets). |
| 20 | **Medium** | `pedi_loan_system/settings.py` | No `health_check` endpoint wired in `urls.py` (though `connection`/`JsonResponse` were imported in `core/views.py`). |
| 21 | **Low** | `.gitignore` | `.env.*` ignores `.env.example` unless explicitly negated (`!.env.example`). |
| 22 | **Low** | `core/views.py` (`admin_dashboard`, `export_*`), `core/models.py` | N+1 query loops across `Member.total_paid`, `Loan.refresh_payment_totals()`, and export views (`select_related` / `prefetch_related` missing in several places). |
| 23 | **Low** | `withdrawals/views.py` (`withdrawal_receipt`) | Checks `hasattr(request.user, 'member_profile')` without checking `request.user.is_superuser` directly (works if superuser has profile, fails if superuser accesses directly before visiting `/dashboard/`). |

---

## 4. Verified Sound Areas (To Preserve)

- Monetary columns use `DecimalField` (2 decimal places) and `Decimal` arithmetic (`rupees_to_paise` uses `ROUND_HALF_UP`).
- `complete_payment` and `complete_loan_payment` use `@transaction.atomic` and `select_for_update()`.
- `Payment.calculate_penalty()` and `Loan.get_outstanding_penalty()` freeze penalties at payment completion.
- `Pedi.save()` and `Loan.save()` lock financial fields once downstream memberships/payments exist.
- Member views scope queries by `member=request.user.member_profile` (preventing IDOR).
- Razorpay secrets are read from environment variables and never exposed in templates.
- `OpeningBalanceAuditLog` is append-only.
