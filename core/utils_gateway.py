"""Apply a captured Razorpay order after the caller has checked the signature."""

import logging
from decimal import Decimal

from django.db import transaction

from core.models import LoanTransaction, Transaction
from core.utils_loan_payment import complete_loan_payment
from core.utils_payment import complete_payment, rupees_to_paise

logger = logging.getLogger(__name__)


class GatewayError(ValueError):
    """A capture that must not be recorded."""


def mark_gateway_order_failed(order_id):
    if not order_id:
        return
    with transaction.atomic():
        txn = Transaction.objects.select_for_update().filter(razorpay_order_id=order_id).first()
        if txn is not None:
            if txn.status == 'Created':
                txn.status = 'Failed'
                txn.save(update_fields=['status'])
            return
        loan_txn = (
            LoanTransaction.objects.select_for_update()
            .filter(razorpay_order_id=order_id)
            .first()
        )
        if loan_txn is not None and loan_txn.status == 'Created':
            loan_txn.status = 'Failed'
            loan_txn.save(update_fields=['status'])


def settle_captured_order(order_id, payment_id, amount_paise=None, signature=None):
    """Record a captured order once.

    ``amount_paise`` is the amount Razorpay reports. When it is provided it must
    match the amount stored when the order was created. Browser callbacks omit
    it and rely on the checkout signature plus the server-side order row.
    """
    if not order_id or not payment_id:
        raise GatewayError('Missing order or payment id.')

    with transaction.atomic():
        txn = Transaction.objects.select_for_update().filter(razorpay_order_id=order_id).first()
        if txn is not None:
            return _settle_pedi(txn, payment_id, amount_paise, signature)
        loan_txn = (
            LoanTransaction.objects.select_for_update()
            .filter(razorpay_order_id=order_id)
            .first()
        )
        if loan_txn is not None:
            return _settle_loan(loan_txn, payment_id, amount_paise, signature)
    raise GatewayError('Unknown order.')


def _paise_matches(stored_amount, amount_paise):
    if amount_paise is None:
        return True
    try:
        reported = int(amount_paise)
    except (TypeError, ValueError):
        return False
    return rupees_to_paise(stored_amount) == reported


def _settle_pedi(txn, payment_id, amount_paise, signature):
    payment = txn.payment
    if txn.status == 'Success' and payment is not None and payment.status == 'Paid':
        if txn.razorpay_payment_id and txn.razorpay_payment_id != payment_id:
            raise GatewayError('Duplicate payment.')
        return payment
    if not _paise_matches(txn.amount, amount_paise):
        raise GatewayError('Amount mismatch.')
    if Transaction.objects.filter(razorpay_payment_id=payment_id).exclude(pk=txn.pk).exists():
        raise GatewayError('Duplicate payment.')
    if payment is None:
        raise GatewayError('Payment record missing.')

    expected_total = (payment.amount + payment.calculate_penalty()).quantize(Decimal('0.01'))
    if payment.status != 'Paid' and txn.amount != expected_total:
        raise GatewayError('Paid amount does not match expected payable total.')

    txn.razorpay_payment_id = payment_id
    if signature:
        txn.razorpay_signature = signature
    txn.status = 'Success'
    txn.save(update_fields=['razorpay_payment_id', 'razorpay_signature', 'status'])

    if payment.status != 'Paid':
        payment = complete_payment(
            payment,
            payment_method='Online',
            transaction_id=payment_id,
            razorpay_order_id=txn.razorpay_order_id,
            razorpay_payment_id=payment_id,
        )
    return payment


def _settle_loan(loan_txn, payment_id, amount_paise, signature):
    if loan_txn.status == 'Success':
        if loan_txn.razorpay_payment_id and loan_txn.razorpay_payment_id != payment_id:
            raise GatewayError('Duplicate payment.')
        return loan_txn.loan.payments.filter(transaction_id=payment_id).first()
    if not _paise_matches(loan_txn.amount, amount_paise):
        raise GatewayError('Amount mismatch.')
    if (
        LoanTransaction.objects.filter(razorpay_payment_id=payment_id)
        .exclude(pk=loan_txn.pk)
        .exists()
    ):
        raise GatewayError('Duplicate payment.')

    base_amount = loan_txn.base_amount or Decimal('0.00')
    expected = (base_amount + (loan_txn.penalty_amount or Decimal('0.00'))).quantize(Decimal('0.01'))
    if loan_txn.amount != expected:
        raise GatewayError('Transaction amount does not match expected payable total.')

    loan_txn.razorpay_payment_id = payment_id
    if signature:
        loan_txn.razorpay_signature = signature
    loan_txn.status = 'Success'
    loan_txn.save(update_fields=['razorpay_payment_id', 'razorpay_signature', 'status'])

    payment, error = complete_loan_payment(
        loan_txn.loan,
        base_amount,
        payment_method='Online',
        transaction_id=payment_id,
    )
    if error:
        raise GatewayError(error)
    return payment
