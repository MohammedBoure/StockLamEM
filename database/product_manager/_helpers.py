# database/product_manager/_helpers.py
"""Shared SQL fragments, barcode candidate generation, and index migration helper."""

import logging
import secrets

_SINGLE_PRIMARY_REF_SQL = "NULLIF(TRIM(p.Manuf_Cat_No), '') AS Primary_Ref"
_SINGLE_ALL_REFS_SQL = "NULLIF(TRIM(p.Manuf_Cat_No), '') AS All_Refs"
_RANDOM = secrets.SystemRandom()
_NON_UNIQUE_BARCODE_INDEX_CHECKED = False

def generate_random_barcode_candidate(length: int = 6) -> str:
    """Return a short, random-looking numeric barcode candidate of `length` digits."""
    low = 10 ** (length - 1)
    high = (10 ** length) - 1
    return str(_RANDOM.randint(low, high))

def ensure_non_unique_barcode_location_index(cursor) -> None:
    """Drop the legacy unique constraint on Inventory_Batches(Internal_Barcode, Location_ID) if present."""
    global _NON_UNIQUE_BARCODE_INDEX_CHECKED
    if _NON_UNIQUE_BARCODE_INDEX_CHECKED:
        return
    try:
        cursor.execute(
            "SHOW INDEX FROM Inventory_Batches WHERE Key_name = 'idx_barcode_location' AND Non_unique = 0"
        )
        rows = cursor.fetchall()
        if rows:
            cursor.execute("ALTER TABLE Inventory_Batches DROP INDEX idx_barcode_location")
            cursor.execute(
                "CREATE INDEX idx_barcode_location ON Inventory_Batches(Internal_Barcode, Location_ID)"
            )
    except Exception as exc:
        logging.debug(f"Could not relax idx_barcode_location index: {exc}")
    finally:
        _NON_UNIQUE_BARCODE_INDEX_CHECKED = True

