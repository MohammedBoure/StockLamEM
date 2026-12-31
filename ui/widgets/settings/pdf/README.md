# UI Widgets - Paramètres PDF (`ui/widgets/settings/pdf`)

Gestion des paramètres avancés, tampons d'entreprise et disposition visuelle des documents PDF.

## Fichiers et Rôles

- `__init__.py` : Expose les composants de configuration PDF.
- `pdf_document_service/` : Package modulaire du service centralisé d'exportation PDF (`_config.py`, `_fonts_bidi.py`, `_layout.py`) prenant en charge `A4`/`A5`, `fr`/`ar` (RTL), polices TTF Unicode, configurations par type de bon (`PDF_DOC_TYPE_SPECS`), en-têtes pleine largeur avec code-barres Code128, cartes d'information et styles de tableaux harmonisés.
- `pdf_config_tab.py` : Onglet épuré de configuration des documents PDF chargeant bannière, cachets et identité magasin de manière asynchrone au premier affichage (`ui.async_loader`), avec onglet **Identité & En-tête** (`A4`/`A5`, `fr`/`ar`, bannière, cachet) et onglet **Types de Bons** (`PC`, `PL`, `CR`, `VER`, `BS`, `BRG`, `SAV`) avec aperçu en direct (`PdfPreviewWidget`).
- `pdf_config_dialog.py` : Dialogue modal de configuration des documents PDF avec barre d'actions scopée (`#pdfTopBar` / `#pdfActionBar`) et traduction dynamique (`retranslate_ui`).
- `pdf_stamp.py` : Gestion des tampons/signatures partagés (`SignatureFooter`) avec mise en miroir RTL, redimensionnement proportionnel `A4`/`A5` et polices TTF arabes/françaises.
