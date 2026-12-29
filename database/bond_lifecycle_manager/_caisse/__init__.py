# database/bond_lifecycle_manager/_caisse/__init__.py
"""Caisse Desk settlements, credit authorizations, conversions, and cancellations package."""

from ...document_code_generator import next_sequential_code
from ._cancel import CaisseCancelMixin
from ._cash_versement import CaisseCashVersementMixin
from ._conversion import CaisseConversionMixin
from ._credit_cod import CaisseCreditCodMixin


class BondCaisseMixin(
    CaisseConversionMixin,
    CaisseCashVersementMixin,
    CaisseCreditCodMixin,
    CaisseCancelMixin,
):
    """Caisse Desk settlements, credit authorization, and cancellations."""


__all__ = ["BondCaisseMixin", "next_sequential_code"]
