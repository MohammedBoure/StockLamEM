# Module `ui/widgets/treasury/`

Espace dédié à l'entrée **Trésorerie** de la barre de navigation latérale (`Page 19 : Trésorerie`, `nav_treasury`), centralisant les soldes par mode de paiement (`Cash`, `BaridiMob`, `TPE`, `CCP`) et le suivi séparé de chaque compte CCP / terminal TPE (`Treasury_Accounts`), l'historique complet des flux financiers issus de `Bureaux -> Caisse` / `Versement` / `Paiement Livraison` / `Décharges`, et les opérations manuelles d'entrée (`Entrée`), de sortie (`Sortie`) et de transfert interne (`Transfert`).

## Fichiers
- `__init__.py` : Exporte `TreasuryTab`, `TreasuryAccountsDialog`, `TreasuryOperationDialog`, `TreasuryTransferDialog`, `TreasuryMovementDetailsDialog`, et `_resolve_treasury_manager`.
- `treasury_tab/` : Package modulaire de la vue principale `TreasuryTab` (`_tab.py`, `_delegates.py`, `_ui_builder.py`, `_filters_and_layout.py`, `_rendering.py`, `_actions.py`, `README.md`) avec cartes de solde en temps réel, bandeau compact cliquable par compte CCP / TPE (affiché uniquement lorsque > 1 compte existe), onglet `1. Journal & Opérations` (filtres par période, sens, mode/compte, recherche, solde courant par compte, export CSV, annulation des opérations manuelles) et onglet `2. Synthèse` détaillant chaque compte individuellement.
- `treasury_dialogs.py` : Fenêtres modales `TreasuryOperationDialog` (`+ Entrée` / `- Sortie` avec sélecteur contextuel CCP/TPE et aperçu du solde en direct), `TreasuryTransferDialog` (transfert interne entre tout compte actif) et `TreasuryMovementDetailsDialog` (détails en lecture seule).
- `treasury_accounts_dialog.py` : Boîte de dialogue modale `TreasuryAccountsDialog` permettant d'ajouter, renommer, référencer et gérer plusieurs comptes CCP et terminaux TPE.
- `README.md` : Documentation de ce répertoire.
