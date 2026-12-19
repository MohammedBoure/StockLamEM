# Module `ui/widgets/versement/`

Espace dédié à l'entrée **Versement** de la barre de navigation latérale (`Page 17 : Versement`, `nav_versement`), ainsi qu'aux composants réutilisables de suivi et modification directe des paiements par bon.

## Fichiers
- `__init__.py` : Exporte `VersementTab`, `BonPaymentsWorkspaceWidget`, `BonPaymentAddDialog`, et `BonPaymentsManageDialog`.
- `versement_tab.py` : Vue principale `VersementTab` configurant `BonPaymentsWorkspaceWidget` pour les bons de type `BON_VERSEMENT`.
- `bon_payments_workspace.py` : Espace générique réutilisable `BonPaymentsWorkspaceWidget` affichant les indicateurs clés (montants isolés LTR pour le rendu arabe), la recherche/filtres par statut et le tableau structuré de tous les bons avec actions directes par ligne (`+ Versement`, `Modifier`, `Produits`).
- `bon_payments_dialogs.py` : Fenêtres modales `BonPaymentAddDialog` (ajout rapide d'une tranche avec choix visuel du mode de paiement, sélecteur contextuel CCP/TPE et bouton `Tout Solder`) et `BonPaymentsManageDialog` (liste des versements d'un bon avec affichage du compte/terminal exact, résumé et édition inline fluides via `FlowLayout`, colonne Actions `185px`, isolation BiDi `format_money_ltr` et adaptation aux petits écrans `fit_dialog_to_screen`).
- `bon_products_edit_dialog.py` : Fenêtre modale complète `BonProductsEditDialog` permettant de modifier manuellement les produits d'un bon de versement avec barre de recherche non rognée (`#BonCatalogSearch`), cellules `48px` intégrant sans coupure les `QSpinBox`/`QDoubleSpinBox` (surcharges ciblées `#BonLinesTable`), bouton corbeille `#BtnBonLineDelete`, en-tête `FlowLayout`, `fit_dialog_to_screen` et isolation LTR des montants (`format_money_ltr`).
- `bon_revision_dialogs.py` : Fenêtres modales `RevisionBarcodePromptDialog` (vérification du 2ᵉ code-barres à 6 chiffres à la Sortie Magasin pour les bons modifiés) et `BonStageSnapshotDialog` (inspection complète de l'état des produits et détails du bon à chaque étape de l'historique).
- `README.md` : Documentation de ce répertoire.
