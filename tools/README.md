# Utilitaires et Outils Système (`tools`)

Ce répertoire contient des scripts utilitaires pour la maintenance, l'audit de stock, les corrections de cohérence de données et le lancement du serveur API externe.

## Fichiers et Rôles

- **`audit_reception_stock.py`** : Script d'audit et de vérification de cohérence entre réceptions et lots d'inventaire.
- **`export_bad_lot_products.py`** : Exportation des produits présentant des anomalies de numéros de lot.
- **`inventory_mobile_api.py`** : Point d'entrée CLI pour démarrer le serveur API externe en mode autonome (`--host`, `--port`).
- **`migrate_wholesale_retail_schema.py`** : Script d'exécution de migration de schéma idempotent pour la prise en charge du commerce de gros et détail (Locations, Batches, Invoices, Clients).
- **`mobile_barcode_bridge.py`** : Pont de communication entre les scans distants (via API) et les champs de saisie actifs de l'interface graphique PyQt.
- **`mobile_order_session_bridge.py`** : Pont thread-safe (`BlockingQueuedConnection`) permettant aux clients mobiles via l'API HTTP de lister, créer, mettre à jour et supprimer des sessions `Bureaux -> Commandes` sans bloquer le poste serveur, avec chargement silencieux automatique de `Bureaux -> Commandes` en arrière-plan (`ensure_order_desk_loaded`) même si l'utilisateur consulte un autre écran.
- **`release_builder.py`** : Empaqueteur de versions pour l'auto-mise à jour LAN (crée le ZIP vérifié `exe + _internal/`, écrit `latest.json`, enregistre dans `App_Releases` et notifie les postes clients via UDP).
- **`repair_legacy_reception_splits.py`** : Script de réparation pour les historiques de réceptions fractionnées.
- **`repair_reception_stock_consistency.py`** : Script de correction de la cohérence comptable et physique des réceptions.
- **`start_inventory_mobile_api.ps1`** : Script PowerShell pour le lancement automatisé du serveur API avec gestion de l'environnement virtuel.
- **`mcp_control/`** : Serveur MCP embarqué de contrôle et de vision pour l'interface PySide6 (`__init__.py`, `config.py`, `mcp_server.py`, `qt_bridge.py`, `stdio_bridge.py`).
