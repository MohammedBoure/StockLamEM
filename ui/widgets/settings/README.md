# UI Widgets - Paramètres (`ui/widgets/settings`)

Configuration générale, éditeurs visuels d'étiquettes/tickets et journaux d'audit.

## Fichiers et Rôles

- `settings_tab.py` : Onglet principal des paramètres orchestrant les sous-onglets avec construction paresseuse des sous-onglets cachés (`_LazyTabHost` et construction différée des onglets DB/Imprimante/Système/PDF), énumération asynchrone `win32print.EnumPrinters` via `ui.async_loader`, et carte dédiée aux préférences d'impression PDF (`#PdfDocPrefsCard` : format papier `A4`/`A5` et langue des documents `fr`/`ar`).
- `lab_info_tab.py` : Onglet dédié aux informations administratives et d'identification du laboratoire (Nom, Adresse, NIF, RC).
- `auto_backup_tab.py` : Onglet dédié aux sauvegardes automatiques en arrière-plan (vérification asynchrone des dossiers) et aux opérations de sauvegarde/restauration manuelles.
- `local_settings.py` : Persistance locale des préférences utilisateurs.
- `system_logs_tab.py` : Consultation des journaux d'audit système avec chargement asynchrone différé des filtres et des journaux au premier affichage (`ui.async_loader`).
- `receipt_config.py` : Paramètres d'impression des tickets de caisse.
- `receipt_visual_editor.py` : Éditeur visuel interactif de mise en page des tickets avec chargement asynchrone différé des modèles et rendu d'aperçu en arrière-plan (`ui.async_loader`).
- `barcode_visual_editor.py` : Éditeur visuel interactif pour les étiquettes code-barres avec chargement asynchrone différé des modèles et rendu d'aperçu en arrière-plan (`ui.async_loader`).
- `updates_tab.py` : Onglet simplifié de mise à jour automatique LAN (`UpdatesTab`) avec chargement asynchrone différé sans doublon `App_Releases` et minuterie active uniquement lorsque l'onglet est visible.
- `release_publish_dialog.py` : Dialogue visuel d'assemblage, publication et suivi de déploiement LAN en direct d'une release (`ReleasePublishDialog`).
- `pdf/` : Sous-package canonique de configuration PDF (`pdf_document_service.py`, `pdf_config_tab.py`, `pdf_config_dialog.py`, `pdf_visual_editor.py`, `pdf_stamp.py`).
