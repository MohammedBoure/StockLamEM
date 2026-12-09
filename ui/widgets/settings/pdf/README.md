# UI Widgets - Paramètres PDF (`ui/widgets/settings/pdf`)

Gestion des paramètres avancés, tampons d'entreprise et disposition visuelle des documents PDF.

## Fichiers et Rôles

- `__init__.py` : Expose les composants de configuration PDF.
- `pdf_document_service.py` : Service centralisé d'exportation PDF prenant en charge les formats papier `A4` et `A5`, le bilinguisme indépendant `fr` (LTR) / `ar` (RTL) séparé de la langue de l'interface UI, le rendu des polices TTF Unicode avec mise en forme `arabic_reshaper`/`python-bidi`, les métriques réactives et les préférences stockées dans `pdf.json`.
- `pdf_config_tab.py` : Onglet complet de configuration des documents PDF (sélection format papier `A4`/`A5`, langue d'impression `fr`/`ar` indépendante, champs partenaires affichés, couleur thème, aperçu dynamique `A4`/`A5` et gestion du tampon actif).
- `pdf_config_dialog.py` : Dialogue modal de configuration des documents PDF avec barre d'actions scopée (`#pdfTopBar` / `#pdfActionBar`) et traduction dynamique (`retranslate_ui`).
- `pdf_visual_editor.py` : Éditeur visuel interactif adaptatif `A4`/`A5` de positionnement des blocs d'en-tête et signatures.
- `pdf_stamp.py` : Gestion des tampons/signatures partagés (`SignatureFooter`) avec mise en miroir RTL, redimensionnement proportionnel `A4`/`A5` et polices TTF arabes/françaises.
