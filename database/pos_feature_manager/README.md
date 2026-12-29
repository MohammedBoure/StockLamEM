# POS Feature Manager (`database/pos_feature_manager`)

Layered schema checks and shared payment constants/rounding helpers for POS and sales workflows.

## Files and Purpose

- **`__init__.py`** : Exposes `POSFeatureManager`, `MONEY_QUANTUM`, `PAYMENT_METHODS`, and `money`.
- **`_schema.py`** : Idempotent POS schema initialization run at startup (`POSSchemaMixin`).
- **`_payments.py`** : `PAYMENT_METHODS`, `MONEY_QUANTUM`, and `money` rounding helper (`POSPaymentsMixin`).
