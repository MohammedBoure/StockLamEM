# Dashboard Widgets (`ui/widgets/dashboard`)

Ce dossier regroupe les composants graphiques et les vues modulaires constituant le **Tableau de Bord Intégral** de StockLam.

## Fichiers et Rôles

- **`__init__.py`** : Fichier d'initialisation du module Python pour le package dashboard.
- **`dashboard_view.py`** : Vue principale du tableau de bord (`DashboardTab`), intégrant la barre d'outils globale (`QDateEdit` adaptés RTL/LTR sans rognage), les filtres de dates maîtres, un chargement asynchrone non bloquant (`ui.async_loader.run_async` + `attach_loading_bar`) sans doublons de requêtes, et un rafraîchissement paresseux des onglets masqués (`MonthlyProfitTab`, `AlertsSection`).
- **`monthly_profit_tab.py`** : Onglet **Bénéfices Mensuels & par Période** (`MonthlyProfitTab`) affichant en temps réel le bénéfice net (`Prix de Vente − Prix Moyen d'Achat PMP − Décharges`) par mois sur l'année sélectionnée ou par période personnalisée (`Du / Au`), avec chargement DB asynchrone (`run_async` + `attach_loading_bar`) déclenché uniquement lorsqu'il est affiché/sale, initialisation paresseuse du canvas Matplotlib sur le thread principal, cartes KPI et montants/pourcentages isolés LTR pour un rendu RTL exact, et tableau récapitulatif ajusté sans double défilement.
- **`overview_tab.py`** : Onglet de vue d'ensemble (`OverviewTab`) assemblant les cartes d'indicateurs clés (KPIs) et le graphique des flux financiers.
- **`charts_section/`** : Package modulaire de graphiques comparatifs (`ChartsSection`, `ChartHoverCard`) affichant l'analyse comparative des flux de stock (Entrées/Achats, Sorties/Consommation) avec filtres historiques locaux, granularités temporelles et infobulles riches.
- **`kpi_cards.py`** : Cartes synthétiques des indicateurs de performance (`KPICardsSection`, `KPICard`) affichant la valeur totale du stock, la consommation globale, les unités sorties et les pertes/déchets.
- **`alerts_section.py`** : Section de gestion et d'affichage des alertes de stock critique, seuils d'approvisionnement et péremptions.
