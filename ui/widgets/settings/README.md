# UI Widgets - Paramètres (`ui/widgets/settings`)

Configuration générale, éditeurs visuels d'étiquettes/tickets et journaux d'audit.

## Fichiers et Rôles

- `settings_tab.py` : Onglet principal des paramètres de l'application orchestrant les sous-onglets de configuration ainsi que la carte dédiée aux préférences d'impression PDF (`#PdfDocPrefsCard` : format papier `A4`/`A5` et langue des documents `fr`/`ar` indépendante de la langue de l'interface).
- `lab_info_tab.py` : Onglet dédié aux informations administratives et d'identification du laboratoire (Nom, Adresse, NIF, RC).
- `auto_backup_tab.py` : Onglet dédié aux sauvegardes automatiques en arrière-plan et aux opérations de sauvegarde/restauration manuelles.
- `local_settings.py` : Persistance locale des préférences utilisateurs.
- `system_logs_tab.py` : Consultation des journaux d'audit système.
- `receipt_config.py` : Paramètres d'impression des tickets de caisse.
- `receipt_visual_editor.py` : Éditeur visuel interactif de mise en page des tickets.
- `barcode_visual_editor.py` : Éditeur visuel interactif pour les étiquettes code-barres.
- `updates_tab.py` : Onglet simplifié de mise à jour automatique LAN (`UpdatesTab`) affichant le statut/vérification côté poste client et la gestion des versions/terminaux côté serveur.
- `release_publish_dialog.py` : Dialogue visuel d'assemblage, publication et suivi de déploiement LAN en direct d'une release (`ReleasePublishDialog`).
- `pdf/` : Sous-package canonique de configuration PDF (`pdf_document_service.py`, `pdf_config_tab.py`, `pdf_config_dialog.py`, `pdf_visual_editor.py`, `pdf_stamp.py`).
