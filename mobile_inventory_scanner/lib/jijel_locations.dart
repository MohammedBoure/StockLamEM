// mobile_inventory_scanner/lib/jijel_locations.dart

import 'package:flutter/material.dart';

/// Structured map of all 28 official communes of Wilaya de Jijel (18)
/// to their neighborhoods / villages (الأحياء والقرى).
const Map<String, List<String>> kJijelCommunesMap = {
  'Jijel (جيجل)': [
    'Centre Ville (وسط المدينة)',
    'Cité Moussa (حي موسى)',
    'Cité 5 Juillet (حي 5 جويلية)',
    '40 Hectares (40 هكتار)',
    '300 Logements (300 مسكن)',
    '1000 Logements (1000 مسكن)',
    'Ouled Aissa (أولاد عيسى)',
    'El Akabi (العقيبة)',
    'El Kantara (القنطرة)',
    'Rabta (الرابطة)',
    'Ayouf (أيوف)',
    'Tassift (تاسيفت)',
    'Harratene (حراثن)',
    'Mezghitane (مزغيطان)',
    'Beaumarchais / Corniche (الكورنيش)',
    'Camp Chevalier (كامب شوفاليي)',
    'Kissir (كيسير)',
    'El Haddada (الحدادة)',
    'Ouled Bounar (أولاد بوالنار)',
  ],
  'Taher (الطاهير)': [
    'Centre Ville (وسط المدينة)',
    'Bazoul (بازول)',
    'Boukhartoum (بوخرتوم)',
    'Tanafdour (تانفدور)',
    'Dekara (الدكارة)',
    'Cité 1er Novembre (حي 1 نوفمبر)',
    'Cité 8 Mai (حي 8 ماي)',
    'Zouitna (الزويتنة)',
    'Achmi (أشمي)',
    'Aéroport (المطار)',
  ],
  'El Milia (الميلية)': [
    'Centre Ville (وسط المدينة)',
    'Cité 20 Août (حي 20 أوت)',
    'Bouhadid (بوحديد)',
    'Ouled Ali (أولاد علي)',
    'Tamendjar (تامندجر)',
    'Bellara (بلارة)',
    'Cité 5 Juillet (حي 5 جويلية)',
    'Sedaria (السدارية)',
  ],
  'El Aouana (العوانة)': [
    'Centre Ville (وسط المدينة)',
    'Aftis (أفتيس)',
    'Timizert (تيمزريت)',
    'El Aouana Plage (العوانة الساحل)',
    'Dar El Oued (دار الواد)',
    'Boukrich (بوقريش)',
  ],
  'Emir Abdelkader (الأمير عبد القادر)': [
    'Centre Ville (وسط المدينة)',
    'Oued Kissir (واد الكيسير)',
    'Tassift (تاسيفت)',
    'Meharka (المحارقة)',
    'Taher Ouest (الطاهير الغربي)',
  ],
  'Kaous (قاوس)': [
    'Centre Ville (وسط المدينة)',
    'Beni Ahmed (بني أحمد)',
    'Tamezguida (تامزغيدة)',
    'Cheria (الشريعة)',
    'El Merdj (المرج)',
    'Bouassem (بوعاصم)',
  ],
  'Texenna (تاكسنة)': [
    'Centre Ville (وسط المدينة)',
    'Tamentout (تامنتوت)',
    'Bouafroun (بوعفرون)',
    'Tizi (تيزي)',
    'Ouled Askeur (أولاد عسكر)',
  ],
  'Chekfa (الشقفة)': [
    'Centre Ville (وسط المدينة)',
    'Zouitna (الزويتنة)',
    'Ouled Salah (أولاد صالح)',
    'Tamezguida (تامزغيدة)',
    'Bouachir (بوعشير)',
  ],
  'Ziama Mansouriah (زيامة منصورية)': [
    'Centre Ville (وسط المدينة)',
    'Mansouriah (المنصورية)',
    'Taza (تاذة)',
    'Aftis (أفتيس)',
    'El Ghar El Baz (الغار الباز)',
  ],
  'El Ancer (العنصر)': [
    'Centre Ville (وسط المدينة)',
    'Sidi Ali (سيدي علي)',
    'Oued Zhour (واد زهور)',
    'Bellara (بلارة)',
  ],
  'Sidi Abdelaziz (سيدي عبد العزيز)': [
    'Centre Ville (وسط المدينة)',
    'Sidi Abdelaziz Plage (الساحل)',
    'Ouled Aissa (أولاد عيسى)',
  ],
  'Sidi Maarouf (سيدي معروف)': [
    'Centre Ville (وسط المدينة)',
    'Ouled Ali (أولاد علي)',
    'Bouafia (بوعافية)',
  ],
  'Settara (السطارة)': [
    'Centre Ville (وسط المدينة)',
    'Beni Meslem (بني مسلم)',
    'Dar El Oued (دار الواد)',
  ],
  'Ghebala (غبالة)': [
    'Centre Ville (وسط المدينة)',
    'Ouled Rabah (أولاد رابح)',
    'Beni Fetah (بني فتح)',
  ],
  'Chahna (الشحنة)': [
    'Centre Ville (وسط المدينة)',
    'Beni Yadjis (بني ياجيس)',
    'Ouled Bounar (أولاد بوالنار)',
  ],
  'Oudjana (وجانة)': [
    'Centre Ville (وسط المدينة)',
    'Tassift (تاسيفت)',
    'Dar Ben Yadjis (دار بن ياجيس)',
  ],
  'El Kennar Nouchfi (القنار نشفي)': [
    'Centre Ville (وسط المدينة)',
    'El Kennar (القنار)',
    'Nouchfi (نشفي)',
    'Plage (الساحل)',
  ],
  'Bordj T\'har (برج الطهر)': [
    'Centre Ville (وسط المدينة)',
    'Ouled Aissa (أولاد عيسى)',
    'Tassift (تاسيفت)',
  ],
  'Kheiri Oued Adjoul (خيري واد عجول)': [
    'Centre Ville (وسط المدينة)',
    'Oued Adjoul (واد عجول)',
    'Plage (الساحل)',
  ],
  'Djemaa Beni Habibi (الجمعة بني حبيبي)': [
    'Centre Ville (وسط المدينة)',
    'Beni Habibi (بني حبيبي)',
    'Ouled Salah (أولاد صالح)',
  ],
  'Ouled Yahia Khadrouch (أولاد يحيى خدروش)': [
    'Centre Ville (وسط المدينة)',
    'Khadrouch (خدروش)',
    'Ouled Yahia (أولاد يحيى)',
  ],
  'Ouled Rabah (أولاد رابح)': [
    'Centre Ville (وسط المدينة)',
    'Beni Khattab (بني خطاب)',
  ],
  'Bouraoui Belhadef (بوراوي بلهادف)': [
    'Centre Ville (وسط المدينة)',
    'Belhadef (بلهادف)',
  ],
  'Boudriaa Ben Yadjis (بودريعة بن ياجيس)': [
    'Centre Ville (وسط المدينة)',
    'Ben Yadjis (بن ياجيس)',
  ],
  'Djimla (جيملة)': [
    'Centre Ville (وسط المدينة)',
    'Tamentout (تامنتوت)',
    'Beni Fetah (بني فتح)',
  ],
  'Selma Benziada (سلمى بن زيادة)': [
    'Centre Ville (وسط المدينة)',
    'Benziada (بن زيادة)',
  ],
  'Erraguene (إيراقن سويسي)': [
    'Centre Ville (وسط المدينة)',
    'Souissi (سويسي)',
  ],
  'Boucif Ouled Askeur (بوسيف أولاد عسكر)': [
    'Centre Ville (وسط المدينة)',
    'Ouled Askeur (أولاد عسكر)',
  ],
};

/// Optional 2-step Jijel location picker:
/// 1) Select a Commune (البلدية - اختياري)
/// 2) When a commune is selected, choose a Quartier (الحي)
/// 3) Optional manual text field for custom details or full manual entry.
class JijelLocationField extends StatefulWidget {
  const JijelLocationField({
    super.key,
    required this.controller,
    this.labelText = 'Lieu de livraison (optionnel)',
    this.onSubmitted,
  });

  final TextEditingController controller;
  final String labelText;
  final ValueChanged<String>? onSubmitted;

  @override
  State<JijelLocationField> createState() => _JijelLocationFieldState();
}

class _JijelLocationFieldState extends State<JijelLocationField> {
  String? _selectedCommune;
  String? _selectedQuartier;
  bool _manualMode = false;
  bool _internalWrite = false;

  @override
  void initState() {
    super.initState();
    _syncFromController(widget.controller.text);
    widget.controller.addListener(_onControllerChanged);
  }

  @override
  void dispose() {
    widget.controller.removeListener(_onControllerChanged);
    super.dispose();
  }

  void _onControllerChanged() {
    if (_internalWrite || !mounted) return;
    setState(() {
      _syncFromController(widget.controller.text);
    });
  }

  void _syncFromController(String raw) {
    final text = raw.trim();
    if (text.isEmpty) {
      _selectedCommune = null;
      _selectedQuartier = null;
      return;
    }
    for (final entry in kJijelCommunesMap.entries) {
      if (text == entry.key) {
        _selectedCommune = entry.key;
        _selectedQuartier = null;
        return;
      }
      final prefix = '${entry.key} - ';
      if (text.startsWith(prefix)) {
        final rest = text.substring(prefix.length).trim();
        _selectedCommune = entry.key;
        if (entry.value.contains(rest)) {
          _selectedQuartier = rest;
        } else {
          _selectedQuartier = null;
          _manualMode = true;
        }
        return;
      }
    }
    _selectedCommune = null;
    _selectedQuartier = null;
    _manualMode = true;
  }

  void _writeFormattedLocation() {
    _internalWrite = true;
    try {
      if (_selectedCommune == null) {
        widget.controller.clear();
        return;
      }
      if (_selectedQuartier != null && _selectedQuartier!.isNotEmpty) {
        widget.controller.text = '$_selectedCommune - $_selectedQuartier';
      } else {
        widget.controller.text = _selectedCommune!;
      }
    } finally {
      _internalWrite = false;
    }
  }

  @override
  Widget build(BuildContext context) {
    final quartiers = _selectedCommune != null
        ? (kJijelCommunesMap[_selectedCommune!] ?? const <String>[])
        : const <String>[];

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        // Step 1: Optional Commune dropdown
        DropdownButtonFormField<String?>(
          key: ValueKey('commune_${_selectedCommune ?? ''}'),
          initialValue: _selectedCommune,
          isExpanded: true,
          decoration: InputDecoration(
            labelText: 'Commune / البلدية (optionnel)',
            prefixIcon: const Icon(Icons.location_city_outlined, size: 18),
            isDense: true,
            contentPadding: const EdgeInsets.symmetric(
              horizontal: 10,
              vertical: 10,
            ),
          ),
          items: [
            const DropdownMenuItem<String?>(
              value: null,
              child: Text(
                '— Aucune / بدون تحديد —',
                style: TextStyle(color: Color(0xFF64748B), fontSize: 12),
              ),
            ),
            ...kJijelCommunesMap.keys.map(
              (c) => DropdownMenuItem<String?>(
                value: c,
                child: Text(
                  c,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(fontSize: 12.5),
                ),
              ),
            ),
          ],
          onChanged: (val) {
            setState(() {
              _selectedCommune = val;
              _selectedQuartier = null;
              _manualMode = false;
              _writeFormattedLocation();
            });
          },
        ),

        // Step 2: Quartier dropdown appears automatically once a Commune is selected
        if (_selectedCommune != null) ...[
          const SizedBox(height: 8),
          DropdownButtonFormField<String?>(
            key: ValueKey(_selectedCommune),
            initialValue: _selectedQuartier,
            isExpanded: true,
            decoration: const InputDecoration(
              labelText: 'Quartier / الحي (optionnel)',
              prefixIcon: Icon(Icons.place_outlined, size: 18),
              isDense: true,
              contentPadding: EdgeInsets.symmetric(
                horizontal: 10,
                vertical: 10,
              ),
            ),
            items: [
              const DropdownMenuItem<String?>(
                value: null,
                child: Text(
                  '— Choisir un quartier / اختر الحي —',
                  style: TextStyle(color: Color(0xFF64748B), fontSize: 12),
                ),
              ),
              ...quartiers.map(
                (q) => DropdownMenuItem<String?>(
                  value: q,
                  child: Text(
                    q,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(fontSize: 12.5),
                  ),
                ),
              ),
            ],
            onChanged: (val) {
              setState(() {
                _selectedQuartier = val;
                _writeFormattedLocation();
              });
            },
          ),
        ],

        // Step 3: Toggle or direct manual free-text location input
        const SizedBox(height: 6),
        if (!_manualMode && _selectedCommune == null)
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton.icon(
              style: TextButton.styleFrom(
                visualDensity: VisualDensity.compact,
                padding: const EdgeInsets.symmetric(horizontal: 6),
                foregroundColor: const Color(0xFF007572),
              ),
              onPressed: () => setState(() => _manualMode = true),
              icon: const Icon(Icons.edit_location_alt_outlined, size: 15),
              label: const Text(
                'Saisir l’adresse manuellement / كتابة الموقع يدوياً',
                style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w600),
              ),
            ),
          )
        else
          TextField(
            controller: widget.controller,
            decoration: InputDecoration(
              labelText: 'Adresse / précision manuelle (optionnel)',
              hintText: 'Ex: Rue, repère ou adresse libre...',
              prefixIcon: const Icon(Icons.edit_location_alt_outlined, size: 18),
              suffixIcon: widget.controller.text.isNotEmpty
                  ? IconButton(
                      icon: const Icon(Icons.clear, size: 16),
                      onPressed: () {
                        setState(() {
                          widget.controller.clear();
                          _selectedCommune = null;
                          _selectedQuartier = null;
                        });
                      },
                    )
                  : null,
              isDense: true,
            ),
            textInputAction: TextInputAction.done,
            onChanged: (_) => setState(() {}),
            onSubmitted: widget.onSubmitted,
          ),
      ],
    );
  }
}
