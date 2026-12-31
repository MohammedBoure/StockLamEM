# Module Achats & Approvisionnements (`ui/widgets/procurement`)

Ce dossier contient l ensemble des composants d interface utilisateur pour la gestion des commandes d achat (Bons de commande), des réceptions de marchandises (Bons de réception), des avoirs fournisseurs et des impressions d étiquettes de codes-barres.

## Fichiers et Rôles

- **`procurement_tabs.py`** : Conteneur principal d onglets pour le module Achats (`ProcurementTab`, `PurchaseOrdersTab`) avec hébergement paresseux (`_LazyProcurementTabHost`) de l'onglet Réclamations, chargement unique sans doublons, export PDF bilingue `A4`/`A5` (`FR`/`AR`) et orchestration des sous-onglets.
- **`po_list_view.py`** : Tableau d affichage et de suivi des bons de commande (`PurchaseOrderListView`) avec filtrage par statut/fournisseur, tri numérique et montant estimé TTC calculé dynamiquement depuis le stock.
- **`dialogs/`** : Package modulaire des fenêtres modales de commandes d'achat et d'alertes de stock (`StockAlertDialog`, `PurchaseOrderDialog`, `_po_ui.py`, `_po_dialog.py`).
- **`reception_tab.py`** : Onglet listant les commandes en attente de réception (`ReceptionTab`) pour initier les bons de réception.
- **`reception_history_tab.py`** : Historique et consultation des bons de réception enregistrés (`ReceptionHistoryTab`) avec chargement asynchrone (`ui.async_loader`), requête groupée `IN (...)` pour les filtres de notes/écarts (sans boucle N+1), `retranslate_ui()` sans accès BDD, export PDF bilingue `A4`/`A5` (`FR`/`AR`), création directe d'un BL sans bon de commande (`btn_new_direct_bl` / `create_direct_reception`), tri numérique rigoureux (`NumericTableWidgetItem`) et masquage de la colonne `Total TVA`.
- **`bulk_barcode_selection_dialog.py`** : Dialogue de sélection par lot pour l impression groupée d étiquettes de lots reçus.
- **`location_tree_combo.py`** : Sélecteur arborescent d emplacements de stockage pour l affectation rapide des réceptions.

## Sous-dossiers

- **`reception_dialog/`** : Boîte de dialogue modulaire de réception de marchandises (`ReceptionDialog`, logique financière et d inventaire).

*(Les réclamations fournisseurs sont gérées dans le package canonique `ui/widgets/reclamation/`.)*
