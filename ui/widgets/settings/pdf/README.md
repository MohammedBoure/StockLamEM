# UI Widgets - Paramètres PDF (`ui/widgets/settings/pdf`)

Gestion des paramètres avancés, tampons d'entreprise et disposition visuelle des documents PDF.

## Fichiers et Rôles

- `__init__.py` : Expose les composants de configuration PDF.
- `pdf_document_service.py` : Service centralisé d'exportation PDF prenant en charge les formats papier `A4` et `A5`, le bilinguisme indépendant `fr` (LTR) / `ar` (RTL) séparé de la langue de l'interface UI, le rendu des polices TTF Unicode avec mise en forme `arabic_reshaper`/`python-bidi`, les blocs unifiés d'en-tête avec code-barres vectoriel **Code128** (`sanitize_barcode_value`, `make_barcode_block`, `build_document_header`), les cartes d'information (`build_info_card`), les styles de tableaux harmonisés (`make_modern_table_style`), la barre/bannière supérieure + pied de page numéroté (`make_stamp_header_drawer`), et les préférences stockées dans `pdf.json`.
- `pdf_config_tab.py` : Onglet complet de configuration des documents PDF (sélection format papier `A4`/`A5`, langue d'impression `fr`/`ar` indépendante, champs partenaires affichés, couleur thème, aperçu dynamique `A4`/`A5` et gestion du tampon actif).
- `pdf_config_dialog.py` : Dialogue modal de configuration des documents PDF avec barre d'actions scopée (`#pdfTopBar` / `#pdfActionBar`) et traduction dynamique (`retranslate_ui`).
- `pdf_visual_editor.py` : Éditeur visuel interactif adaptatif `A4`/`A5` de positionnement des blocs d'en-tête et signatures.
- `pdf_stamp.py` : Gestion des tampons/signatures partagés (`SignatureFooter`) avec mise en miroir RTL, redimensionnement proportionnel `A4`/`A5` et polices TTF arabes/françaises.
