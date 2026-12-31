# UI Widgets - Réclamations (`ui/widgets/reclamation`)

Gestion des anomalies, non-conformités et réclamations fournisseurs.

## Fichiers et Rôles

- `__init__.py` : Expose `ReclamationTab` et `ReclamationDialog`.
- `reclamation_tab.py` : Onglet principal listant les réclamations et filtrant par période avec chargement asynchrone (`ui.async_loader`) à l'affichage et retraduction pure en mémoire.
- `reclamation_dialog.py` : Boîte de dialogue de saisie et résolution d'anomalie.
