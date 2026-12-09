# Mobile Inventory Scanner - Lib (`lib`)

Code source Flutter pour l'application mobile compagne MODERNSTOCK / StockLam.

## Fichiers et Structure

- **`main.dart`** : Point d'entrée de l'application, gestion de la barre de navigation inférieure (`Commandes`, `Pont PC`), écoute UDP, sélection du poste serveur et gestion multi-comptes.
- **`api_client.dart`** : Client HTTP communiquant avec l'API StockLam (santé, authentification, sessions `Commandes` et pont scanner bureau).
- **`models.dart`** : Modèles de données typés (`DesktopDevice`, `ScanEntry`, `AuthUser`, `SavedAccount`, `OrderSession`, `OrderSessionItem`, `OrderClient`, `OrderCatalogProduct`).
- **`views/`** : Dossier des vues graphiques et composants modulaires (`auth_dialog.dart`, `order_sessions_view.dart`, `remote_scanner_view.dart`, `scanner_camera_widget.dart`).
