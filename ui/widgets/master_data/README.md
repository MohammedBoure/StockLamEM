# UI Widgets - Données de Base (`ui/widgets/master_data`)

Ce dossier regroupe les interfaces de gestion des référentiels de données du laboratoire et de l'ERP commercial.

## Fichiers et Rôles

- `master_data_tabs.py` : Onglet principal organisant les sous-onglets de données de base.
- `products_tab.py` : Gestion du catalogue des produits et réactifs, affichant les colonnes essentielles (`Nom du Produit`, `Réf`, `Famille`, `Marque`, `Seuil Min`, `Alertes`) avec barre d'outils adaptative `FlowLayout` et redimensionnement lisible sur petits écrans.
- `suppliers_tab.py` : Gestion des fournisseurs et contacts.
- `manufacturers_tab.py` : Gestion des marques (`Marque`).
- `automates_tab.py` : Gestion des automates de laboratoire.
- `locations_tab.py` : Gestion hiérarchique des emplacements de stockage (armoires, frigos, bacs) avec colonnes "Visibilité" (Public / Privé) et "Vente POS" (Oui / Non).
- `location_types_manager.py` : Gestion des types d'emplacements.
- `product_families_tab.py` : Gestion des familles de produits.
- `packaging_units_tab.py` : Gestion des unités de conditionnement et facteurs de conversion.
- `waste_reasons_tab.py` : Gestion des motifs de mise au rebut / perte.
- `external_partners_tab.py` : Gestion des partenaires et sous-traitants externes.
- `caisses_tab.py` : Gestion et contrôle des caisses (Terminaux POS), statut actif/inactif et suivi du nombre de sessions.
- `decharge_types_tab.py` : Gestion des types de décharges (`DechargeTypesTab`) utilisés par l'espace `Décharges`.
- `product_colors_tab.py` : Gestion et référencement des couleurs/finitions des appareils électroménagers (`ProductColorsTab`) :
  - Visualisation des échantillons de couleur avec pastilles chromatiques (`ColorPreviewWidget`), nom, code Hexadécimal et statut.
  - Filtrage en temps réel par désignation ou code hexadécimal.
  - Dialogue modal d'ajout et modification (`ColorDialog`) avec sélecteur graphique interactif `QColorDialog`, validation du format Hex `#RRGGBB` et gestion de l'activation.
- `dialogs.py` : Boîtes de dialogue de saisie et de modification des entités de base :
  - `LocationDialog` : Contrôles de visibilité (Public / Privé) et case à cocher "Autoriser la vente POS" avec règle stricte d'intégrité (vente POS impossible sur emplacement privé).
  - `ClientDialog` : Sélection de la catégorie tarifaire (`Prix_1` à `Prix_4`) et saisie du plafond de crédit (`Credit_Limit`).
