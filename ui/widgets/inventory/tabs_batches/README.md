# Batches Tab Sub-package (`ui/widgets/inventory/tabs_batches/`)

Modular sub-package responsible for displaying and managing inventory batches (lots).

## Files and Purpose

- **`__init__.py`**: Main package entry point and definition of the `BatchesTab` widget class.
- **`_ui.py`**: Builds the filter panels (responsive `FlowLayout` filter/action rows, unified dropdown arrows, and hidden Automate / Date Expiration filters), search bar, table columns configuration with dedicated `Qté Dispo` column (col 25 positioned visually next to `Stock (Actuel)`), dedicated "Unité" column, "Prix d'Achat" column, hidden `Prix U. HT`, `Date Exp.`, `Automate`, and deprecated `Groupe Vente` (col 23) columns, "Réf" column (col 24), high-contrast horizontal scrollbar styling (`#007572` handle, 18px height), and a responsive enterprise bottom action bar.
- **`_table.py`**: Manages table row rendering (`_fill_row`), `BatchesVerticalHeader` with fixed row-number alignment, cursor feedback, and isolated reclamation indicator, product stock unit display in column 2, available sellable quantity (`Qté Dispo` = `Quantity_Current - Theoretical_Reserved_Qty`) in column 25, lazy loading, infinite scroll, "Réf" cell rendering with `All_Refs` tooltip, and multi-column sorting with prioritized pricing and inventory columns.
- **`_filters.py`**: Handles local and global filter application (families, suppliers, expiry dates, stock status, waste/loss filter, and text search including `Ref_Code` / `Primary_Ref` / `All_Refs`).
- **`_actions.py`**: Handles batch operations (FEFO validation, admin-authenticated direct use `Sortie` and `Ajustement` via `AdminStockAuthDialog`, transfer, unpack & retail unit transfer, sales prices adjustment, price change history audit, reclamation notes).
- **`_export.py`**: Exports filtered batch data to Excel, bilingual `A4`/`A5` PDF (`FR`/`AR` RTL via `pdf_document_service`, including product unit and `Réf`), and prints batch barcode labels matching the prioritized column layout.
- **`_combos.py`**: Populates filter combo boxes (families, manufacturers, automates, and suppliers).
- **`_context_menu.py`**: Context menu for right-click actions on batch rows (barcode history, linked companion product binding, reclamation note edit, sales price adjustment, price change history, reception vouchers, and label printing).
- **`_permissions.py`**: Role-based permissions enforcing visibility of financial and pricing columns (columns 4 through 6 and 19 through 21) while keeping `Prix U. HT` (column 3) permanently hidden, preserving visibility of the "Unité" column, and bottom bar price action button.
- **`linked_companion_dialog.py`**: Dialog (`LinkedCompanionDialog`) enabling users to link/unlink one or more zero-price (0 DA purchase & 0 DA selling) companion products to any inventory item so selling or scanning either product automatically sells and dispatches both together.
- **`quick_add_dialog.py`**: Dialog for fast batch creation and detailed editing directly into stock (`Stock & Magasin`), featuring responsive screen-aware sizing with a `QScrollArea` body, product selection with `Réf` display and case-insensitive `MatchContains` filtering, optional `N° BL` (`BL_Number`) input, hidden `Lot_Number` (auto-generated when left blank), hidden `External_Barcode`, hidden TVA and Expiry Date fields (defaulting to 0% TVA and `Expiry_Date=None`), zero-price companion mode (`0 DA` achat & vente), optional companion product linking, and product/batch data validation.
- **`_.py`**: Legacy reference implementation.
