# UI Widgets - Boîte de Dialogue de Réception (`ui/widgets/procurement/reception_dialog`)

Composants dédiés à la saisie et validation des réceptions de commandes (Bons de Réception).

## Fichiers et Rôles

- `__init__.py` : Expose `ReceptionDialog`.
- `reception_dialog.py` : Classe principale de la boîte de dialogue de réception.
- `reception_dialog_ui.py` : Mixin construisant l'interface graphique épurée (sélecteur de fournisseur `cb_supplier` en mode BL Direct sans BC, Produit avec affichage et filtrage par `Réf`, Qté, Emplacement, Prix U d'achat, Prix Vente Base `inp_sell_price`, Remise par article, `Remise Bon` globale `%`/`DZD` avec barre d'entrée adaptative `FlowLayout`; champs Lot, Date Exp. et TVA masqués) et le tableau des articles reçus incluant la colonne `Prix Vente`.
- `reception_dialog_logic.py` : Mixin contenant la logique métier, la génération de codes-barres internes scindés par Bon de Réception (`BR<BR_ID>-<NNN>` dans `generate_internal_barcode`), le pré-remplissage et la validation du prix de vente de base (`Selling_Price_HT`), le calcul des remises par ligne (`%` et `DZD`) et de la remise globale sur le bon (`Bon_Discount_Value` / `Bon_Discount_Type`), le calcul sans TVA (0% par défaut), l'auto-génération transparente du `Lot_Number` (lot optionnel) sans date d'expiration requise, et la validation des données de réception (Produit, Emplacement, Qté > 0, Prix d'achat > 0, Prix de vente > 0).
- `auto_select_widgets.py` : Widgets d'entrée avec sélection automatique du texte au focus.
