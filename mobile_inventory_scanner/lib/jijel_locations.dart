// mobile_inventory_scanner/lib/jijel_locations.dart

import 'package:flutter/material.dart';

/// Structured map of all 28 official communes of Wilaya de Jijel (18)
/// to their verified neighborhoods / villages (الأحياء والقرى).
const Map<String, List<String>> kJijelCommunesMap = {
  'Jijel (جيجل)': [
    'Centre Ville (وسط المدينة)',
    'Cité Moussa (حي موسى)',
    'Cité 5 Juillet (حي 5 جويلية)',
    '40 Hectares (40 هكتار)',
    '300 Logements (300 مسكن)',
    '1000 Logements (1000 مسكن)',
    'Ouled Aïssa (أولاد عيسى)',
    'Ouled Bounar (أولاد بوالنار)',
    'El Akabi (العقيبة)',
    'El Kantara (القنطرة)',
    'Rabta (الرابطة)',
    'Ayouf (أيوف)',
    'Harratene (حراثن)',
    'Mezghitane (مزغيطان)',
    'Beaumarchais / Corniche (بومارشي / الكورنيش)',
    'Camp Chevalier (كامب شوفاليي)',
    'Kotama (كتامة)',
    'El Haddada (الحدادة)',
    'El Djarf (الجرف)',
    'Boughdir (بوغدير)',
    'Boukhenous (بوخنوس)',
    'Amezoui (أمزاوي)',
    'Assoule (أصول)',
    'Beni Ahmed (بني أحمد)',
    'Leghrifet / Grand Phare (لغريفت / المنارة الكبرى)',
    'Thora (ثورة)',
  ],
  'Erraguene (إيراقن سويسي)': [
    'Erraguene Souici (إيراقن سويسي)',
    'Boughdir (بوغدير)',
    'Aïn Diba (عين الديبة)',
    'Aïn Lebna (عين لبنة)',
    'Assoumar (أسومار)',
    'Bouamara (بوعمارة)',
    'El Kouf (الكوف)',
    'Hadjer Ennahl (حجر النحل)',
    'Merdj El Ghoul (مرج الغول)',
    'Ouled Bourenane (أولاد بورنان)',
    'Serghina (سرغينة)',
    'Tighladène (تيغلادان)',
    'Zaouia (الزاوية)',
    'Zenata (زناتة)',
  ],
  'El Aouana (العوانة)': [
    'Centre Ville (وسط المدينة)',
    'Kissir / Oued Kissir (كيسير / واد كيسير)',
    'Aftis (أفتيس)',
    'Timizer (تيمزيرت)',
    'El Khnak (الخنق)',
    'El Hbika (الحبيقة)',
    'Taghnimet (تغنيمت)',
    'Bouyacoub (بويعقوب)',
    'Hamza Beni Kettit (حمزة بني كطيط)',
    'Boughoula (بوغولة)',
    'Laakiba (العقيبة)',
    "T'Boula (طبولة)",
    'Zitouna (زيتونة)',
  ],
  'Ziama Mansouriah (زيامة منصورية)': [
    'Centre Ville (وسط المدينة)',
    'Mansouriah (المنصورية)',
    'Boublatène / Plage Rouge (بوبلاطن / الشاطئ الأحمر)',
    'Taza (تاذة)',
    'Ghar El Baz (غار الباز)',
    'Aït Achour (آيت عاشور)',
    'Aït Saadallah (آيت سعد الله)',
    'Aït Issad (آيت عيساد)',
    'Aït Khalfellah (آيت خلف الله)',
    'Bougherda (بوغردة)',
    'Bir Ghezala (بئر غزالة)',
    'Cheria (الشريعة)',
    'Sahel (الساحل)',
    'Taghzoult (تاغزولت)',
  ],
  'Taher (الطاهير)': [
    'Centre Ville (وسط المدينة)',
    'Bazoul (بازول)',
    'Nouvelle Ville Tassift (المدينة الجديدة تاسيفت)',
    'Port Djen Djen (ميناء جن جن)',
    'Aéroport Ferhat Abbas (المطار)',
    'Dekkara (الدكارة)',
    'Ouled Salah (أولاد صلاح)',
    'Ouled Souici (أولاد سويسي)',
    'Beni Metrane (بني متران)',
    'Tleta (الثلاثة)',
    'Thar Ouassaf (ظهر وصاف)',
    'Bouachir (بوعشير)',
    'Bouazzem (بوعزام)',
    'Dar El Oued (دار الواد)',
    'Merdj El Bir (مرج البير)',
    'Oum Djelal (أم جلال)',
    'Demina (الدمينة)',
    'El Kedia (الكدية)',
    'Cité 1er Novembre (حي 1 نوفمبر)',
    'Cité 8 Mai (حي 8 ماي)',
  ],
  'Emir Abdelkader (الأمير عبد القادر)': [
    'Centre Ville (وسط المدينة)',
    'Tassoust (تاسوست)',
    'El Achouat (الأشواط)',
    'Bouhamdoune (بوحمدون)',
    'Boutro (بوطرو)',
    'Hedjira (هجيرة)',
    'Hemara (حمارة)',
    'Medechra (مدشرة)',
    'Ouled Ali (أولاد علي)',
    'Tamilla (تاميلة)',
    "Zone d'Activité (المنطقة الصناعية)",
  ],
  'Chekfa (الشقفة)': [
    'Centre Ville (وسط المدينة)',
    'Amazit (أمازيت)',
    'Azroud (أزرود)',
    'Ben Amarouche (بن عمروش)',
    'Berkas (بركاس)',
    'Bouasfour (بوعصفور)',
    'Boudekak (بودكاك)',
    'Boumlih (بومليح)',
    'Bounaim (بونعيم)',
    'Boutaleb (بوطالب)',
    'Hidous (حيدوس)',
    'Jnah (الجناح)',
    "K'Siba (القصيبة)",
    'Larbâa (الأربعاء)',
    'Ouled Saïd (أولاد سعيد)',
    'Ouled Zekri (أولاد زكري)',
    'Timelouka (تيملوكة)',
  ],
  'Chahna (الشحنة)': [
    'Centre Ville (وسط المدينة)',
    'Aïalène (عيالان)',
    'Aïn Deffel (عين الدفل)',
    'Aïn Tiri (عين تيري)',
    'Asarès (أساراس)',
    'Boutouil (بوطويل)',
    'Dar Braham (دار براهم)',
    'El Kalaa (القلعة)',
    'El Moudja (الموجة)',
    'Khoula (خولة)',
    'Lahfira (الحفيرة)',
    'Tafrent (تافرنت)',
    'Tamyest (تامياست)',
  ],
  'El Milia (الميلية)': [
    'Centre Ville (وسط المدينة)',
    'Bellara (بلارة)',
    'Tanafdour (تانفدور)',
    'Ouled Ali (أولاد علي)',
    'Ouled Braham (أولاد براهم)',
    'Ouled Arbi (أولاد العربي)',
    'Ouled Annane (أولاد عنان)',
    'Ouled Boufaha (أولاد بوفاحة)',
    'Ouled Bouzid (أولاد بوزيد)',
    'Ouled Djaballah (أولاد جاب الله)',
    'Ouled Yahia (أولاد يحيى)',
    'Beni Ferguène (بني فرقان)',
    'Aïn El Kebira (عين الكبيرة)',
    'El Khemis (الخميس)',
    'El Khenak (الخنق)',
    'El Sahridj (الصهريج)',
    'Remila (الرميلة)',
    'Sidi Yahia (سيدي يحيى)',
    'Tarsat (تارصات)',
    'Zarzour (زرزور)',
    'Cité 20 Août (حي 20 أوت)',
    'Cité 5 Juillet (حي 5 جويلية)',
  ],
  'Sidi Maarouf (سيدي معروف)': [
    'Centre Ville (وسط المدينة)',
    'Sidi Zerrouk (سيدي الزروق)',
    'Beni Ghelb (بني غلب)',
    'Beni Hay (بني حي)',
    'Boulahmame (بولحمام)',
    'Bouzghar (بوزغار)',
    'Chekrida (شكريدة)',
    'Dardar (دردار)',
    'El Akbia (العقبية)',
    'El Kitoune (القيتون)',
    'Er Rouachda (الرواشدة)',
    'Es Sahel (الساحل)',
    'Hamouda (حمودة)',
    'Lebhaïr (البحاير)',
    'Lemroudj (المروج)',
    'Ouled Lehdar (أولاد لحضر)',
    'Sessenane (سسنان)',
  ],
  'Settara (السطارة)': [
    'Centre Ville (وسط المدينة)',
    'Dar El Oued (دار الواد)',
    'Aggouf (أقوف)',
    'Bordj Ali (برج علي)',
    'Boucharef (بوشارف)',
    'Boufara (بوفارة)',
    'Bouketène (بوكاتان)',
    'Boulaarouk (بولعروق)',
    'Bourouh (بوروح)',
    'El Akbia (العقبية)',
    'El Ghech (الغش)',
    'El Kedia (الكدية)',
    'Oudjelil (وجليل)',
    'Tayrou (تايرو)',
  ],
  'El Ancer (العنصر)': [
    'Centre Ville (وسط المدينة)',
    'Belghimouz (بلغيموز)',
    'Tamandjer (تامندجر)',
    'Beni Oudjhane (بني وجان)',
    'Beni Sidhoum (بني سيدهم)',
    'Boulahdaïd (بولحدايد)',
    'Boulbalout (بولبلوط)',
    'El Kaada (القعدة)',
    'El Kaïtoune (القيتون)',
    'El Maharka (المحارقة)',
    'Ezzaouia (الزاوية)',
    'Laâraba (العرابة)',
    'Ouled Amor (أولاد عمر)',
    'Ouled Boukrina (أولاد بوكرينة)',
    'Ouled Chebana (أولاد شبانة)',
    'Ouled Echeli (أولاد الشلي)',
    'Ouled Slimane (أولاد سليمان)',
    'Ouled Zaïd (أولاد زايد)',
  ],
  'Sidi Abdelaziz (سيدي عبد العزيز)': [
    'Centre Ville (وسط المدينة)',
    'Sidi Ali (سيدي علي)',
    'Beni Salah (بني صالح)',
    'Aïn Tafalkout (عين تفلكوت)',
    'Boudjenah (بوجناح)',
    'Bouhader (بوحضر)',
    'Chebouta (شبوطة)',
    'El Azib (العزيب)',
    'El Ma Echerkia (الماء الشرقية)',
    'El Ma El Gharbia (الماء الغربية)',
    'El Oued El Kebir (الواد الكبير)',
    'Laaraba (العرابة)',
    "R'Mila (الرميلة)",
    'Takerbouss (تاكربوص)',
  ],
  'Kaous (قاوس)': [
    'Centre Ville (وسط المدينة)',
    'Beni Ahmed (بني أحمد)',
    'Beni Saber (بني صابر)',
    'Bouhlel (بوهلال)',
    'Bouyassa (بوياسة)',
    'Chaddia (الشادية)',
    'Chemachma (شماشمة)',
    'El Kelaâ El Mroudj (القلعة المروج)',
    'Laayoune (العيون)',
    'Laâïchia (العائشية)',
    'Merabet Moussa (مرابط موسى)',
    'Merchicha (مرشيشة)',
    'Ouled Djaballah (أولاد جاب الله)',
    'Ouled Haroun (أولاد هارون)',
    'Ouled Hank (أولاد حنك)',
    'Souk Larbaa (سوق الأربعاء)',
    'Tadrert (تادررت)',
  ],
  'Ghebala (غبالة)': [
    'Centre Ville (وسط المدينة)',
    'Adjissa (عجيسة)',
    'Andlou (أندلو)',
    'Beni Daoud (بني داود)',
    'Beni Mouya (بني موية)',
    'Beni Sbih (بني صبيح)',
    'Beni Yezzar (بني يزار)',
    'Bouhamed (بوحامد)',
    'Dar Ahmed (دار أحمد)',
    'Dzira (دزيرة)',
    'Hadika (حديقة)',
    'Lakliaa (القلية)',
    'Ouled Aliouane (أولاد عليوان)',
    'Ouled Rabah (أولاد رابح)',
  ],
  'Bouraoui Belhadef (بوراوي بلهادف)': [
    'Centre Ville (وسط المدينة)',
    'Beni Mimoune (بني ميمون)',
    'Bouhamed (بوحامد)',
    'Bousbaa (بوسبع)',
    'Bouyamène (بويامان)',
    'Dar Ahmed (دار أحمد)',
    'El Dechra (الدشرة)',
    'El Kitoune (القيتون)',
    'Es Sebt (السبت)',
    'Ghedir El Kabch (غدير الكبش)',
    'Ouled Amrane (أولاد عمران)',
    'Ouled Khellas (أولاد خلاص)',
    'Ouled Maafi (أولاد معافي)',
    'Ouled Messaouda (أولاد مسعودة)',
    'Ouled Mezni (أولاد مزني)',
  ],
  'Djimla (جيملة)': [
    'Centre Ville (وسط المدينة)',
    'Tamentout (تامنتوت)',
    'Mechtat El Adhama (مشتة العظامة)',
    'Ouled Aïssa (أولاد عيسى)',
    'Ouled Ahssen (أولاد أحسن)',
    'Ouled Boutaleb (أولاد بوطالب)',
    'Ben Daoud (بن داود)',
    'Boudjouada (بوجوادة)',
    'El Kebibat (الكبيبات)',
    'Fedouless (فدولس)',
    'Laïoune (العيون)',
    'Mardj Abd Allah (مرج عبد الله)',
    'Mardj El Oued (مرج الواد)',
    'Stitra (ستيترة)',
  ],
  'Selma Benziada (سلمى بن زيادة)': [
    'Centre Ville (وسط المدينة)',
    'Aïn Aghdou (عين أغدو)',
    'Aïn Foukka (عين فوكة)',
    'Boucerfane (بوسرفان)',
    'Boulechbour (بولشبورة)',
    'Boussafsaf (بوصفصاف)',
    'Djemaâ (الجمعة)',
    'El Ayoun (العيون)',
    'El Ouldja (الولجة)',
    'Kaa El Merdj (قاع المرج)',
    'Kebaba (كبابة)',
    'Mansourah (منصورة)',
    'Nechma (نشمة)',
    'Tamdichet (تامديشت)',
  ],
  'Boucif Ouled Askeur (بوسيف أولاد عسكر)': [
    'Centre Ville (وسط المدينة)',
    'Aïn Barouk (عين باروك)',
    'Dar El Kebir (دار الكبير)',
    'Douilat (دويلات)',
    'El Arta (الأرطى)',
    'El Kaada (القعدة)',
    'El Oued (الواد)',
    'Ighil Moulah (إغيل مولاح)',
    'Nechma (نشمة)',
    'Ouled Allaoua (أولاد علاوة)',
    'Ouled Larbi (أولاد العربي)',
    'Safsaf (صفصاف)',
    'Souk Tleta (سوق الثلاثاء)',
    'Taghast (تاغاست)',
    'Touta (توتة)',
  ],
  'El Kennar Nouchfi (القنار نشفي)': [
    'Centre Ville (وسط المدينة)',
    'El Kennar (القنار)',
    'Nouchfi (نشفي)',
    'Faza (فازة)',
    'Amridj (أمريج)',
    'Beni Hamza (بني حمزة)',
    'Bouazzoun (بوعزون)',
    'Boutouil (بوطويل)',
    'Debbouche (دبوش)',
    'El Chorta (الشرطة)',
    "El M'Zaïr (المزاير)",
    'Ghedir (غدير)',
    'Ras Arssa (رأس عرصة)',
  ],
  'Ouled Yahia Khedrouche (أولاد يحيى خدروش)': [
    'Centre Ville (وسط المدينة)',
    'Achbou (أشبو)',
    'Aghebou (أغبو)',
    'Aïn Ahbil (عين أحبيل)',
    'Assoul (أصول)',
    'Beni Hammou (بني حمو)',
    'Beni Souik (بني سويك)',
    'Bouakba (بوعقبة)',
    'Boumaâd (بومعاد)',
    'Boumendjel (بومنجل)',
    'Boussafsaf (بوصفصاف)',
    'Chouf Letnine (شوف الاثنين)',
    'Messaïka (مسايكة)',
    'Ouled Askri (أولاد عسكري)',
    'Ouled Soltane (أولاد سلطان)',
    'Ouled Zidane (أولاد زيدان)',
    'Talleft (تالفت)',
    'Tamadna (تامدنة)',
  ],
  'Boudriaa Ben Yadjis (بودريعة بن ياجيس)': [
    'Centre Ville (وسط المدينة)',
    'Afoudjou (أفوجو)',
    'Aghaldène (أغالدان)',
    'Agrour (أغرور)',
    'Beni Faren (بني فارن)',
    'Bouchekaïf (بوشكايف)',
    'Boudjouada (بوجوادة)',
    'Boukrama (بوكرامة)',
    "Ghedir M'Sila (غدير مسيلة)",
    'Nador (الناظور)',
    'Ras El Bour (رأس البور)',
    'Sahel (الساحل)',
    'Saïda (سعيدة)',
    'Setitra (ستيترة)',
    'Tamra (تمرة)',
  ],
  'Kheïri Oued Adjoul (خيري واد عجول)': [
    'Centre Ville (وسط المدينة)',
    'Beni Merouane (بني مروان)',
    'Boulahdjar (بولحجار)',
    'El Ghalta (الغلطة)',
    'El Had (الأحد)',
    'El Kharouba (الخروبة)',
    'El Merbaa (المربعة)',
    'Er Rahala (الرحالة)',
    'Er Remila (الرميلة)',
    'Laâzib (العزيب)',
    'Ouled El Hadj (أولاد الحاج)',
    'Ouled Idris (أولاد إدريس)',
    'Ouled Izel (أولاد إيزل)',
    'Ouled Kaïd (أولاد قايد)',
    'Ouled Mebarek (أولاد مبارك)',
    "Ouled M'Hamed (أولاد امحمد)",
    'Ouled Yacoub (أولاد يعقوب)',
  ],
  'Texenna (تاكسنة)': [
    'Centre Ville (وسط المدينة)',
    'Gheriana (غريانة)',
    'Ahebassa (أحباسة)',
    'Aïn Serrak (عين السراق)',
    'Amalou (أمالو)',
    'Assaka (أسكا)',
    'Belaïdène (بلعيدان)',
    'Beni Mehrez (بني محرز)',
    'Boukhlef (بوخلف)',
    'El Gzira (الجزيرة)',
    'El Hammara (الحمارة)',
    'El Hout (الحوت)',
    'El Merdja (المرجة)',
    'El Ouldja (الولجة)',
    'Horma (حرمة)',
    'Ksir Moussa (كسير موسى)',
    'Merdj Youcef (مرج يوسف)',
    'Sidi Saadallah (سيدي سعد الله)',
    'Tazrout (تازروت)',
    'Zaouia (الزاوية)',
  ],
  'Djemaa Beni Habibi (الجمعة بني حبيبي)': [
    'Centre Ville / El Kaada (وسط المدينة / القعدة)',
    'Aïlel (عيلل)',
    'Boulaaneb (بولعنب)',
    'Boualoui (بوعلوي)',
    'El Aouiana (العوينة)',
    'El Bacira (البصيرة)',
    'El Houch (الحوش)',
    'Hamdoun (حمدون)',
    'Ihedadane (إحدادان)',
    'Ouled Moussa (أولاد موسى)',
    'Rouinet (الروينات)',
    'Souk El Djammaa (سوق الجمعة)',
    'Tamezrar (تامزرار)',
    'Zaouia (الزاوية)',
  ],
  'Bordj Tahar (برج الطهر)': [
    'Centre Ville (وسط المدينة)',
    'Acherar (أشرار)',
    'Amerzoui (أمرزوي)',
    'Anchid (أنشيد)',
    'Azrar (أزرار)',
    'Badis (باديس)',
    'Ben Harout (بن حاروت)',
    'Bouhalouane (بوحلوان)',
    'Boumidoul (بوميدول)',
    'Boutabet (بوطابت)',
    'Ksar Ennedjma (قصر النجمة)',
    "M'Sala (مسالة)",
    'Mekhled (مخلد)',
    'Ouled Brihmouche (أولاد بريهموش)',
    'Ouled Chelli (أولاد شلي)',
    'Ouled Moussa (أولاد موسى)',
    'Sidi Brahim (سيدي إبراهيم)',
    'Taghrast (تاغراست)',
  ],
  'Ouled Rabah (أولاد رابح)': [
    'Centre Ville / Larbaa (وسط المدينة / الأربعاء)',
    'Aghaouar (أغوار)',
    'Boumessaoud (بومسعود)',
    'Boutouil (بوطويل)',
    'El Aanab (العناب)',
    'El Belada (البلادة)',
    'El Merdja (المرجة)',
    'Ezzaouya (الزاوية)',
    'Ghar Ed Diba (غار الذيبة)',
    'Ghedir El Kettane (غدير الكتان)',
    'Laïssaoui (العيساوي)',
    'Meriouma (مريومة)',
    'Ras Laâoued (رأس العود)',
    'Tamakhert (تاماخرت)',
  ],
  'Oudjana (وجانة)': [
    'Centre Ville (وسط المدينة)',
    'Oudjana Ancienne (وجانة القديمة)',
    'Aïn Soltane (عين سلطان)',
    'Aïn Lahmam (عين الحمام)',
    'Amzour (أمزار)',
    'Assemar (أسمار)',
    'Ben Khettab (بن خطاب)',
    'Bir Ali (بئر علي)',
    'Bouafroune (بوعفرون)',
    'Dar Braham (دار براهم)',
    'Dar El Hadj (دار الحاج)',
    'Dar El Hocine (دار الحسين)',
    'El Kandoula (القندولة)',
    'El Maïda (المايدة)',
    'El Mersa (المرسى)',
    'Ouled Ali (أولاد علي)',
    'Ouled Rabah (أولاد رابح)',
    'Sahel (الساحل)',
    'Zaouia (الزاوية)',
  ],
};

/// Optional hierarchical Wilaya de Jijel (18) location widget:
/// When [communeOnly] is true:
/// - Renders only the Commune (البلدية) dropdown.
/// When [communeOnly] is false (default):
/// 1) Optional Commune (البلدية) dropdown
/// 2) Dynamic Quartier / Village (الحي) dropdown revealed once a Commune is chosen
/// 3) Optional manual text field for custom details or full manual entry.
class JijelLocationField extends StatefulWidget {
  const JijelLocationField({
    super.key,
    required this.controller,
    this.labelText = 'Lieu de livraison (optionnel)',
    this.communeOnly = false,
    this.onSubmitted,
  });

  final TextEditingController controller;
  final String labelText;
  final bool communeOnly;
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
      _manualMode = false;
      return;
    }
    for (final entry in kJijelCommunesMap.entries) {
      if (text == entry.key) {
        _selectedCommune = entry.key;
        _selectedQuartier = null;
        _manualMode = false;
        return;
      }
      final prefix = '${entry.key} - ';
      if (text.startsWith(prefix)) {
        final rest = text.substring(prefix.length).trim();
        _selectedCommune = entry.key;
        if (widget.communeOnly) {
          _selectedQuartier = null;
          _manualMode = false;
        } else if (entry.value.contains(rest)) {
          _selectedQuartier = rest;
          _manualMode = false;
        } else {
          _selectedQuartier = null;
          _manualMode = true;
        }
        return;
      }
    }
    _selectedCommune = null;
    _selectedQuartier = null;
    _manualMode = !widget.communeOnly;
  }

  void _writeFormattedLocation() {
    _internalWrite = true;
    try {
      if (_selectedCommune == null) {
        widget.controller.clear();
        return;
      }
      if (!widget.communeOnly &&
          _selectedQuartier != null &&
          _selectedQuartier!.isNotEmpty) {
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
    final legacyUnmatchedText =
        widget.communeOnly &&
            _selectedCommune == null &&
            widget.controller.text.trim().isNotEmpty
        ? widget.controller.text.trim()
        : null;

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
            helperText: legacyUnmatchedText != null
                ? 'Actuel / الحالي : $legacyUnmatchedText'
                : null,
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

        // Step 2: Quartier dropdown appears automatically once a Commune is selected (unless communeOnly)
        if (!widget.communeOnly && _selectedCommune != null) ...[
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

        // Step 3: Toggle or direct manual free-text location input (hidden when communeOnly)
        if (!widget.communeOnly) ...[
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
                prefixIcon: const Icon(
                  Icons.edit_location_alt_outlined,
                  size: 18,
                ),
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
      ],
    );
  }
}
