# Bond Caisse Mixin (`database/bond_lifecycle_manager/_caisse`)

Caisse Desk settlement validations, bond-type conversions, supervisor credit authorization, COD settlement, and cancellations.

## Files and Purpose

- **`__init__.py`** : Composes `BondCaisseMixin` and re-exports `next_sequential_code` for patch compatibility.
- **`_conversion.py`** : Bond type conversions and driver route synchronization (`CaisseConversionMixin`).
- **`_cash_versement.py`** : `Bon C` (cash) and `Versement` payment validations (`CaisseCashVersementMixin`).
- **`_credit_cod.py`** : `Bon Crédit` supervisor authorization and `Bon de Livraison` advance/COD settlements (`CaisseCreditCodMixin`).
- **`_cancel.py`** : Order cancellation from Caisse and locked financial reversal helper (`CaisseCancelMixin`).
