# UI Widgets - Données de Base (`ui/widgets/master_data`)

Ce dossier regroupe les interfaces de gestion des référentiels de données du laboratoire et de l'ERP commercial.

## Fichiers et Rôles

- `master_data_tabs.py` : Onglet principal organisant les sous-onglets de données de base avec construction/chargement paresseux (`_LazyMasterDataTab`) des onglets non actifs et sans double chargement.
- `products_tab.py` : Gestion du catalogue des produits et réactifs avec chargement asynchrone (`ui.async_loader`), recherche débouncée, `retranslate_ui` pur sans requête DB, colonnes essentielles (`Nom du Produit`, `Réf`, `Famille`, `Marque`, `Seuil Min`, `Alertes`, `Code-Barres`) et barre d'outils adaptative `FlowLayout`.
- `suppliers_tab.py` : Gestion des fournisseurs et contacts avec chargement asynchrone et filtrage local en mémoire.
- `manufacturers_tab.py` : Gestion des marques (`Marque`) avec chargement asynchrone et filtrage local en mémoire.
- `product_families_tab.py` : Gestion des familles de produits avec chargement asynchrone, filtrage local en mémoire et `retranslate_ui` pur.
- `transporters_tab.py` : Gestion des transporteurs et livreurs avec chargement asynchrone et filtrage local en mémoire.
- `decharge_types_tab.py` : Gestion des types de décharges (`DechargeTypesTab`) avec chargement asynchrone et filtrage local en mémoire.
- `dialogs/` : Sous-package modulaire des boîtes de dialogue CRUD (`__init__.py`, `_base.py`, `_catalog_entities.py`, `_commercial.py`, `_product.py`, `_warehouse.py`).
