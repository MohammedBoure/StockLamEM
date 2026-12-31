# Module `ui/widgets/decharges/`

Espace dédié à l'entrée **Décharges** de la barre de navigation latérale (`Page 20`, `nav_decharges`), permettant d'enregistrer les sorties financières (décharges) par type (configuré dans `Données de Base → Types de Décharges`) et par source (`Cash`, `BaridiMob`, `TPE`, `CCP`) avec synchronisation automatique dans le journal de **Trésorerie** (`Treasury_Movements`).

## Fichiers
- `__init__.py` : Exporte `DechargesTab` et `DechargeCreateDialog`.
- `decharges_tab.py` : Vue principale `DechargesTab` (en-tête compact `QHBoxLayout` avec `lbl_title`/`lbl_subtitle` extensibles, grille KPI adaptative 4x1 / 2x2, barre de filtres `QHBoxLayout` avec `txt_search` extensible par date/type/source/compte/recherche, tableau des décharges `#DechargesTable` avec bouton d'annulation `#BtnDechargeCancelRow` non rogné) et dialogue `DechargeCreateDialog` avec sélecteur contextuel CCP/TPE et zone défilante `QScrollArea` pour s'adapter aux petits écrans.
- `README.md` : Documentation de ce répertoire.
