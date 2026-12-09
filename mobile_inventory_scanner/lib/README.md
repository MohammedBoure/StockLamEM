# Mobile Inventory Scanner - Lib (`lib`)

Code source Flutter pour l'application mobile compagne MODERNSTOCK / StockLam.

## Fichiers et Structure

- **`main.dart`** : Point d'entrée de l'application, gestion de la barre de navigation inférieure (`Commandes`, `Pont PC`), écoute UDP, sélection du poste serveur et gestion multi-comptes.
- **`api_client.dart`** : Client HTTP communiquant avec l'API StockLam (santé, authentification, sessions `Commandes`, suppression de session, création/assignation de clients et pont scanner bureau).
- **`jijel_locations.dart`** : Sélecteur hiérarchique optionnel en 2 étapes (Commune → Quartier) pour les 28 communes de la wilaya de Jijel (FR/AR) avec option de saisie manuelle libre (`JijelLocationField`).
- **`models.dart`** : Modèles de données typés (`DesktopDevice`, `ScanEntry`, `AuthUser`, `SavedAccount`, `OrderSession`, `OrderSessionItem`, `OrderClient`, `OrderCatalogProduct`).
- **`views/`** : Dossier des vues graphiques et composants modulaires (`auth_dialog.dart`, `order_sessions_view.dart`, `remote_scanner_view.dart`, `scanner_camera_widget.dart`).
