# database/product_manager/__init__.py
"""Product master catalog manager package (CRUD, split pairs, and linked companions)."""

from ..system_logger import log_methods
from ._companions import ProductCompanionsMixin
from ._crud import ProductCrudMixin
from ._helpers import (
    _NON_UNIQUE_BARCODE_INDEX_CHECKED,
    _RANDOM,
    _SINGLE_ALL_REFS_SQL,
    _SINGLE_PRIMARY_REF_SQL,
    ensure_non_unique_barcode_location_index,
    generate_random_barcode_candidate,
)
from ._split_pairs import ProductSplitPairsMixin


@log_methods()
class ProductManager(
    ProductCrudMixin,
    ProductSplitPairsMixin,
    ProductCompanionsMixin,
):
    """
    Gestion des opérations sur la table des produits (Products_Master).
    Mise à jour : Protection désactivée pour permettre la correction des unités.
    Integration : Ajout du champ Is_Billable et Réf unique directe par produit (Manuf_Cat_No).
    """


__all__ = [
    "ProductManager",
    "generate_random_barcode_candidate",
    "ensure_non_unique_barcode_location_index",
    "_SINGLE_PRIMARY_REF_SQL",
    "_SINGLE_ALL_REFS_SQL",
]
