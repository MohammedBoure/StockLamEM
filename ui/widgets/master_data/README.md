# UI Widgets - Données de Base (`ui/widgets/master_data`)

Ce dossier regroupe les interfaces de gestion des référentiels de données du laboratoire et de l'ERP commercial.

## Fichiers et Rôles

- `master_data_tabs.py` : Onglet principal organisant les sous-onglets de données de base.
- `products_tab.py` : Gestion du catalogue des produits et réactifs, affichant les colonnes essentielles (`Nom du Produit`, `Réf`, `Famille`, `Marque`, `Seuil Min`, `Alertes`) avec barre d'outils adaptative `FlowLayout` et redimensionnement lisible sur petits écrans.
- `suppliers_tab.py` : Gestion des fournisseurs et contacts.
- `manufacturers_tab.py` : Gestion des marques (`Marque`).
- `product_families_tab.py` : Gestion des familles de produits.
- `transporters_tab.py` : Gestion des transporteurs et livreurs.
- `decharge_types_tab.py` : Gestion des types de décharges (`DechargeTypesTab`) utilisés par l'espace `Décharges`.
- `dialogs/` : Sous-package modulaire des boîtes de dialogue CRUD (`__init__.py`, `_base.py`, `_catalog_entities.py`, `_commercial.py`, `_product.py`, `_warehouse.py`).
