# Production Deployment & PostgreSQL Migration Guide

This document describes how to deploy the **Pedi Loan Management System** safely in production with `DEBUG=False`, HTTPS, WhiteNoise static asset serving, Gunicorn, Razorpay webhooks, and PostgreSQL.

---

## 1. Pre-Deployment Checklist

1. Copy `.env.example` to `.env` on the server (never commit `.env` to Git):
   ```bash
   cp .env.example .env
   ```
2. Set critical production variables in `.env`:
   - `DEBUG=False`
   - `SECRET_KEY=<long-cryptographic-random-string>` (Django raises `ImproperlyConfigured` if the default key is left with `DEBUG=False`)
   - `ALLOWED_HOSTS=yourdomain.com,www.yourdomain.com`
   - `CSRF_TRUSTED_ORIGINS=https://yourdomain.com,https://www.yourdomain.com`
   - `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and `RAZORPAY_WEBHOOK_SECRET` (live keys in production; never expose secrets in templates)
   - `SESSION_COOKIE_SECURE=True`, `CSRF_COOKIE_SECURE=True`, `SECURE_HSTS_SECONDS=31536000`
   - Configure SMTP email credentials (`EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL`) for password reset emails.
3. Install production dependencies (`requirements-prod.txt` includes `gunicorn` and `psycopg2-binary` on top of `requirements.txt`):
   ```bash
   pip install -r requirements-prod.txt
   ```

---

## 2. Safe Migration Plan: SQLite to PostgreSQL

Never delete or overwrite the existing `db.sqlite3` database before verifying PostgreSQL!

1. **Back up the existing SQLite database**:
   ```bash
   cp db.sqlite3 db.sqlite3.pre_pg_backup
   ```
2. **Export existing data cleanly from SQLite** (using natural keys and excluding `contenttypes`/`auth.permission` which `migrate` recreates):
   ```bash
   python manage.py dumpdata --natural-foreign --natural-primary \
       -e contenttypes -e auth.permission -e sessions.session \
       --indent 2 > pedi_backup.json
   ```
3. **Provision PostgreSQL database and user**:
   ```sql
   CREATE USER pedi_loan WITH PASSWORD 'strong_password_here';
   CREATE DATABASE pedi_loan OWNER pedi_loan ENCODING 'UTF8';
   ```
4. **Update `.env` for PostgreSQL**:
   ```dotenv
   DB_ENGINE=postgresql
   DB_NAME=pedi_loan
   DB_USER=pedi_loan
   DB_PASSWORD=strong_password_here
   DB_HOST=127.0.0.1
   DB_PORT=5432
   DB_CONN_MAX_AGE=60
   ```
5. **Run migrations on PostgreSQL and load the backup**:
   ```bash
   python manage.py migrate
   python manage.py loaddata pedi_backup.json
   ```
6. **Verify row counts** against SQLite (`Member`, `Pedi`, `MemberPedi`, `Payment`, `Loan`, `LoanPayment`, `WithdrawalRequest`, `Withdrawal`, `SystemOpeningBalance`, `MemberOpeningBalance`, `OpeningBalanceAuditLog`) and securely archive/delete `pedi_backup.json`.

---

## 3. Static Files & Application Server (Gunicorn)

1. Collect static files into `staticfiles/` for WhiteNoise (`CompressedManifestStaticFilesStorage` is enabled automatically when `DEBUG=False`):
   ```bash
   python manage.py collectstatic --noinput
   ```
2. Validate Django deployment security checks:
   ```bash
   python manage.py check --deploy
   ```
3. Start Gunicorn:
   ```bash
   gunicorn pedi_loan_system.wsgi:application -c gunicorn.conf.py
   ```

---

## 4. Nginx Reverse Proxy & HTTPS

Terminate TLS at Nginx (e.g., Let's Encrypt / Certbot) and proxy to Gunicorn on `127.0.0.1:8000`:

```nginx
server {
    listen 443 ssl http2;
    server_name yourdomain.com;

    # ssl_certificate /etc/letsencrypt/live/yourdomain.com/fullchain.pem;
    # ssl_certificate_key /etc/letsencrypt/live/yourdomain.com/privkey.pem;

    client_max_body_size 10M;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

---

## 5. Razorpay Webhook Setup

In the Razorpay Dashboard → **Settings → Webhooks**:
1. Add Endpoint URL: `https://yourdomain.com/webhooks/razorpay/`
2. Set Secret to the exact value of `RAZORPAY_WEBHOOK_SECRET` in `.env`.
3. Subscribe to events:
   - `payment.captured`
   - `order.paid`
   - `payment.failed`

The webhook verifies `X-Razorpay-Signature` with HMAC-SHA256, checks server-stored order totals in paise, and settles payments idempotently inside `transaction.atomic()`.

---

## 6. Health Checks, Logging & Backup Strategy

- **Health Check**: Point uptime monitors and load balancers at `GET /health/` (returns `200 {"status": "ok", "database": "ok"}`, or `503` if the database is unreachable).
- **Logging**: Structured stdout/stderr logging is configured in `settings.py` (`INFO` root in production, `ERROR` for `django.request`, `INFO` for `core`).
- **Backups**:
  - Run daily automated `pg_dump` backups with retention (e.g., 30 days) and test periodic restores to staging.
  - Keep `OpeningBalanceAuditLog` and payment transaction records immutable.
