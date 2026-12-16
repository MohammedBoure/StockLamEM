import 'package:flutter/foundation.dart';

final ValueNotifier<String> appLangNotifier = ValueNotifier<String>('fr');

bool get isAr => appLangNotifier.value == 'ar';

String trApp(String fr, String ar) => isAr ? ar : fr;
