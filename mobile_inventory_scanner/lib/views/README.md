# Mobile Inventory Scanner Views (`lib/views`)

Ce sous-dossier regroupe les différentes vues de l'application mobile compagne Flutter.

## Fichiers et Rôles

- **`auth_dialog.dart`** : Boîte de dialogue de connexion sécurisée et feuille modale de gestion multi-comptes / multi-appareils avec persistance locale des sessions et déconnexion.
- **`order_sessions_view.dart`** : Interface de gestion des sessions `Commandes` (sélection rapide par barre horizontale, création en un clic, scan caméra et recherche catalogue pour ajouter ou ajuster les articles du panier).
- **`remote_scanner_view.dart`** : Interface de pont de scan distant transmettant les codes-barres directement vers le curseur de l'application bureau StockLam avec attribution utilisateur.
- **`scanner_camera_widget.dart`** : Composant de prévisualisation et de capture de code-barres via `mobile_scanner` avec gestion du basculement caméra avant/arrière et reprise après erreur.
