// mobile_inventory_scanner/lib/jijel_locations.dart

import 'package:flutter/material.dart';

/// All 28 official communes of Wilaya de Jijel (18) + major Jijel city areas.
/// Bilingual labels allow searching in either French or Arabic.
const List<String> kJijelLocations = [
  // Jijel Centre & Quartiers
  'Jijel - Centre Ville (جيجل وسط المدينة)',
  'Jijel - Cité Moussa (حي موسى)',
  'Jijel - Cité 5 Juillet (حي 5 جويلية)',
  'Jijel - 40 Hectares (40 هكتار)',
  'Jijel - 300 Logements (300 مسكن)',
  'Jijel - 1000 Logements (1000 مسكن)',
  'Jijel - Ouled Aissa (أولاد عيسى)',
  'Jijel - El Akabi (العقيبة)',
  'Jijel - El Kantara (القنطرة)',
  'Jijel - Rabta (الرابطة)',
  'Jijel - Ayouf (أيوف)',
  'Jijel - Tassift (تاسيفت)',
  'Jijel - Harratene (حراثن)',
  'Jijel - Mezghitane (مزغيطان)',
  'Jijel - Beaumarchais / Corniche (الكورنيش)',
  'Jijel - Camp Chevalier (كامب شوفاليي)',
  'Jijel - Kissir (كيسير)',
  // Les 28 Communes de la Wilaya de Jijel
  'Jijel (جيجل)',
  'El Aouana (العوانة)',
  'Ziama Mansouriah (زيامة منصورية)',
  'Erraguene (إيراقن سويسي)',
  'Selma Benziada (سلمى بن زيادة)',
  'Texenna (تاكسنة)',
  'Kaous (قاوس)',
  'Emir Abdelkader (الأمير عبد القادر)',
  'Taher (الطاهير)',
  'Chekfa (الشقفة)',
  'Chahna (الشحنة)',
  'Oudjana (وجانة)',
  'Sidi Abdelaziz (سيدي عبد العزيز)',
  'El Kennar Nouchfi (القنار نشفي)',
  'Bordj T\'har (برج الطهر)',
  'El Ancer (العنصر)',
  'Kheiri Oued Adjoul (خيري واد عجول)',
  'Djemaa Beni Habibi (الجمعة بني حبيبي)',
  'El Milia (الميلية)',
  'Ouled Yahia Khadrouch (أولاد يحيى خدروش)',
  'Settara (السطارة)',
  'Ghebala (غبالة)',
  'Sidi Maarouf (سيدي معروف)',
  'Ouled Rabah (أولاد رابح)',
  'Bouraoui Belhadef (بوراوي بلهادف)',
  'Boudriaa Ben Yadjis (بودريعة بن ياجيس)',
  'Djimla (جيملة)',
  'Boucif Ouled Askeur (بوسيف أولاد عسكر)',
];

/// Most frequently used Jijel destinations for one-tap selection.
const List<String> kJijelQuickChips = [
  'Jijel - Centre Ville (جيجل وسط المدينة)',
  'Taher (الطاهير)',
  'El Milia (الميلية)',
  'El Aouana (العوانة)',
  'Emir Abdelkader (الأمير عبد القادر)',
  'Kaous (قاوس)',
  'Texenna (تاكسنة)',
  'Chekfa (الشقفة)',
  'Ziama Mansouriah (زيامة منصورية)',
];

/// Lightweight location input with Jijel autocomplete, quick chips, and free manual entry.
class JijelLocationField extends StatefulWidget {
  const JijelLocationField({
    super.key,
    required this.controller,
    this.labelText = 'Lieu de livraison (Jijel ou saisie libre)',
    this.onSubmitted,
  });

  final TextEditingController controller;
  final String labelText;
  final ValueChanged<String>? onSubmitted;

  @override
  State<JijelLocationField> createState() => _JijelLocationFieldState();
}

class _JijelLocationFieldState extends State<JijelLocationField> {
  List<String> _matches = const [];

  void _updateMatches(String raw) {
    final q = raw.trim().toLowerCase();
    if (q.isEmpty) {
      setState(() => _matches = const []);
      return;
    }
    final filtered = kJijelLocations
        .where((loc) => loc.toLowerCase().contains(q))
        .take(6)
        .toList();
    setState(() => _matches = filtered);
  }

  void _pickLocation(String value) {
    widget.controller.text = value;
    widget.controller.selection = TextSelection.collapsed(offset: value.length);
    setState(() => _matches = const []);
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        TextField(
          controller: widget.controller,
          decoration: InputDecoration(
            labelText: widget.labelText,
            hintText: 'Ex: Taher, Cité Moussa, El Milia...',
            prefixIcon: const Icon(Icons.location_on_outlined, size: 18),
            suffixIcon: widget.controller.text.isNotEmpty
                ? IconButton(
                    icon: const Icon(Icons.clear, size: 16),
                    onPressed: () {
                      widget.controller.clear();
                      setState(() => _matches = const []);
                    },
                  )
                : null,
            isDense: true,
          ),
          textInputAction: TextInputAction.done,
          onChanged: _updateMatches,
          onSubmitted: widget.onSubmitted,
        ),
        if (_matches.isNotEmpty) ...[
          const SizedBox(height: 6),
          Container(
            constraints: const BoxConstraints(maxHeight: 150),
            decoration: BoxDecoration(
              color: const Color(0xFFF8FAFC),
              border: Border.all(color: const Color(0xFFCBD5E1)),
              borderRadius: BorderRadius.circular(8),
            ),
            child: ListView.separated(
              shrinkWrap: true,
              padding: EdgeInsets.zero,
              itemCount: _matches.length,
              separatorBuilder: (_, __) => const Divider(height: 1),
              itemBuilder: (_, idx) {
                final loc = _matches[idx];
                return InkWell(
                  onTap: () => _pickLocation(loc),
                  child: Padding(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 10,
                      vertical: 8,
                    ),
                    child: Row(
                      children: [
                        const Icon(
                          Icons.place_outlined,
                          size: 15,
                          color: Color(0xFF007572),
                        ),
                        const SizedBox(width: 6),
                        Expanded(
                          child: Text(
                            loc,
                            style: const TextStyle(fontSize: 12),
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                      ],
                    ),
                  ),
                );
              },
            ),
          ),
        ] else ...[
          const SizedBox(height: 6),
          SizedBox(
            height: 30,
            child: ListView.separated(
              scrollDirection: Axis.horizontal,
              itemCount: kJijelQuickChips.length,
              separatorBuilder: (_, __) => const SizedBox(width: 6),
              itemBuilder: (_, idx) {
                final loc = kJijelQuickChips[idx];
                final shortLabel = loc.split(' (').first;
                return ActionChip(
                  visualDensity: VisualDensity.compact,
                  padding: const EdgeInsets.symmetric(horizontal: 4),
                  backgroundColor: const Color(0xFFE6F4F1),
                  side: const BorderSide(color: Color(0xFF99F6E4)),
                  label: Text(
                    shortLabel,
                    style: const TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w600,
                      color: Color(0xFF005A57),
                    ),
                  ),
                  onPressed: () => _pickLocation(loc),
                );
              },
            ),
          ),
        ],
      ],
    );
  }
}
