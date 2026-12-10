# Pedi Loan Management System

A production-ready Django 4.2 web application for managing Pedi committees, member contributions, loans, overdue penalties, final settlement withdrawals, opening balance cutovers, and Razorpay online payments.

## Key Features

- **Role-Based Dashboards**: Separate Admin and Member dashboards with real-time KPIs, treasury pool tracking, and monthly Chart.js visualizations.
- **Member & Pedi Management**: Member directory, soft-deactivation/activation, pedi committee cycles, member assignments, automatic monthly installment schedules, and exit request workflows.
- **Loan Management & Applications**: Configurable loan application windows, default interest/duration/penalty policies, approval workflows checked against live available liquidity, direct loan issuance, and partial/full repayments.
- **Penalty Engine**: Configurable per-day, fixed, or percentage overdue penalties with grace days and frozen accounting totals upon payment completion.
- **Razorpay Online Payments + Webhook**: Server-side order creation in paise, checkout signature verification, atomic idempotent settlement, and verified `/webhooks/razorpay/` handler (`payment.captured`, `order.paid`, `payment.failed`).
- **Settlement Withdrawals**: Contribution-only withdrawal eligibility checks, admin review/approval, settlement processing, and printable PDF-ready receipts.
- **Opening Balance Migration**: System cash cutover, per-member net balance tracking, CSV/XLSX bulk import, and immutable audit logging.
- **Excel Reports & JWT API**: Excel exports (`members.xlsx`, `payments.xlsx`, `loans.xlsx`) via `openpyxl`, plus custom HS256 JWT endpoints (`/api/token/`, `/api/token/refresh/`) with login throttling and password-change invalidation.

## Tech Stack

- Python 3 / Django 4.2.7 / Django REST Framework 3.14.0
- SQLite (development) / PostgreSQL (production via environment variables)
- Razorpay Payment Gateway (`razorpay` SDK)
- WhiteNoise static files (`statics/css/app.css`, Bootstrap 5.3, Chart.js)
- `openpyxl` for Excel import/export

## Quick Start (Local Development)

1. **Create & activate virtual environment**:
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   ```
2. **Install dependencies**:
   ```powershell
   pip install -r requirements.txt
   ```
3. **Configure environment variables**:
   ```powershell
   copy .env.example .env
   ```
   Update `.env` with your `SECRET_KEY` and Razorpay test keys.
4. **Apply migrations & create admin user**:
   ```powershell
   python manage.py migrate
   python manage.py createsuperuser
   ```
5. **Run the server**:
   ```powershell
   python manage.py runserver
   ```
   Open `http://127.0.0.1:8000/`.

## Testing & Verification

```powershell
python manage.py test
```

## Documentation

- [EXISTING_FEATURES.md](EXISTING_FEATURES.md) — Complete source-verified inventory of modules, URLs, roles, models, and workflows.
- [PROJECT_AUDIT.md](PROJECT_AUDIT.md) — Security, financial, functional, and UI audit findings.
- [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) — Step-by-step modernization plan.
- [PRODUCTION_SETUP.md](PRODUCTION_SETUP.md) — PostgreSQL migration, Gunicorn/Nginx setup, Razorpay webhook configuration, and backup strategy.

  ## 🎥 Project Demo Videos

Explore the Pedi Loan Management System through these video demonstrations.

### 1. Admin Dashboard Demo
[▶ Watch Admin Dashboard Demo](https://drive.google.com/file/d/1gNK2VTfm2FpYmaVFhqwRUkOULKDbZLm2/view)

Features demonstrated:
- Admin dashboard and KPI cards
- Member and Pedi management
- Loan management and approvals
- Treasury and financial tracking
- Withdrawals and settlements

### 2. Member Dashboard Demo
[▶ Watch Member Dashboard Demo](https://drive.google.com/file/d/1rzj4dSj8mMlU5mzDJXc7YQ7syjc9VhxR/view)

Features demonstrated:
- Member dashboard
- Contribution and installment details
- Loan information
- Payment and account management
