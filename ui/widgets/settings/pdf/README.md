# UI Widgets - Paramètres PDF (`ui/widgets/settings/pdf`)

Gestion des paramètres avancés, tampons d'entreprise et disposition visuelle des documents PDF.

## Fichiers et Rôles

- `__init__.py` : Expose les composants de configuration PDF.
- `pdf_document_service.py` : Service centralisé d'exportation PDF prenant en charge les formats papier `A4` et `A5`, le bilinguisme indépendant `fr` (LTR) / `ar` (RTL) séparé de la langue de l'interface UI, le rendu des polices TTF Unicode avec mise en forme `arabic_reshaper`/`python-bidi` (et repli intégré sans dépendance), les configurations indépendantes par type de bon (`PDF_DOC_TYPE_SPECS` / `resolve_doc_type_config` pour `PC`, `PL`, `CR`, `VER`, `BS`, `BRG`, `SAV`), les blocs unifiés d'en-tête pleine largeur avec grand sigle de type et code-barres vectoriel **Code128** sans texte superflu (`make_barcode_block(..., show_caption=False)`), les cartes d'information (`build_info_card`), les styles de tableaux harmonisés (`make_modern_table_style`), la barre/bannière supérieure + pied de page numéroté (`make_stamp_header_drawer`), et les préférences stockées dans `pdf.json`.
- `pdf_config_tab.py` : Onglet épuré de configuration des documents PDF sans champs obsolètes partenaires/BL/RT, avec onglet **Identité & En-tête** (`A4`/`A5`, `fr`/`ar`, bannière, cachet) et onglet **Types de Bons** permettant de programmer séparément chaque type (`PC`, `PL`, `CR`, `VER`, `BS`, `BRG`, `SAV`) avec aperçu en direct (`PdfPreviewWidget`).
- `pdf_config_dialog.py` : Dialogue modal de configuration des documents PDF avec barre d'actions scopée (`#pdfTopBar` / `#pdfActionBar`) et traduction dynamique (`retranslate_ui`).
- `pdf_visual_editor.py` : Éditeur visuel interactif adaptatif `A4`/`A5` de positionnement des blocs d'en-tête et signatures.
- `pdf_stamp.py` : Gestion des tampons/signatures partagés (`SignatureFooter`) avec mise en miroir RTL, redimensionnement proportionnel `A4`/`A5` et polices TTF arabes/françaises.
