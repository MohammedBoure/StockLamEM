// mobile_inventory_scanner/test/widget_test.dart

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:stocklam_inventory_scanner/api_client.dart';
import 'package:stocklam_inventory_scanner/jijel_locations.dart';
import 'package:stocklam_inventory_scanner/main.dart';
import 'package:stocklam_inventory_scanner/models.dart';

void main() {
  test('cleanBaseUrl normalizes bare IP, portless URL, and trailing slashes', () {
    expect(cleanBaseUrl(''), '');
    expect(cleanBaseUrl('   '), '');
    expect(cleanBaseUrl('192.168.1.12'), 'http://192.168.1.12:8787');
    expect(cleanBaseUrl('192.168.1.12:8787'), 'http://192.168.1.12:8787');
    expect(cleanBaseUrl('http://192.168.1.12:8787/'), 'http://192.168.1.12:8787');
    expect(cleanBaseUrl('https://myhost:9000///'), 'https://myhost:9000');
  });

  test('OrderSession keeps clientAddress and deliveryAddress separate', () {
    final session = OrderSession.fromJson({
      'session_id': 'SESSION_2',
      'label': 'Karim',
      'client_id': 7,
      'client_name': 'Karim',
      'client_phone': '0550112233',
      'client_address': 'Jijel (جيجل)',
      'delivery_address': 'Taher (الطاهير) - Bazoul (بازول)',
      'item_count': 1,
      'total_ttc': 50000,
      'is_active': true,
      'created_by': 'Mobile',
      'items': const [],
    });
    expect(session.clientAddress, 'Jijel (جيجل)');
    expect(session.deliveryAddress, 'Taher (الطاهير) - Bazoul (بازول)');
  });

  test('kJijelCommunesMap has all 28 verified Jijel communes', () {
    expect(kJijelCommunesMap.length, 28);
    expect(kJijelCommunesMap['El Milia (الميلية)'], contains('Tanafdour (تانفدور)'));
    expect(kJijelCommunesMap['El Milia (الميلية)'], contains('Bellara (بلارة)'));
    expect(kJijelCommunesMap['Taher (الطاهير)'], contains('Ouled Salah (أولاد صلاح)'));
    expect(kJijelCommunesMap['Djimla (جيملة)'], contains('Tamentout (تامنتوت)'));
    expect(kJijelCommunesMap['El Aouana (العوانة)'], contains('Aftis (أفتيس)'));
  });

  testWidgets('JijelLocationField communeOnly renders only Commune dropdown and handles legacy addresses', (tester) async {
    final ctrl = TextEditingController(text: 'Alger');
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: JijelLocationField(
            controller: ctrl,
            communeOnly: true,
          ),
        ),
      ),
    );

    expect(find.text('Commune / البلدية (optionnel)'), findsOneWidget);
    expect(find.text('Quartier / الحي (optionnel)'), findsNothing);
    expect(find.text('Saisir l’adresse manuellement / كتابة الموقع يدوياً'), findsNothing);
    expect(find.text('Actuel / الحالي : Alger'), findsOneWidget);

    await tester.tap(find.byType(DropdownButtonFormField<String?>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Jijel (جيجل)').last);
    await tester.pumpAndSettle();

    expect(ctrl.text, 'Jijel (جيجل)');
    expect(find.text('Quartier / الحي (optionnel)'), findsNothing);
  });

  testWidgets('renders stocklamEM mobile app with Commandes and Pont PC tabs only', (tester) async {
    SharedPreferences.setMockInitialValues({});

    await tester.pumpWidget(const ModernStockApp());
    await tester.pump(const Duration(milliseconds: 100));

    expect(find.text('stocklamEM'), findsOneWidget);
    expect(find.text('Commandes'), findsOneWidget);
    expect(find.text('Pont PC'), findsOneWidget);
    expect(find.text('Stock'), findsNothing);
    expect(find.text('Rapide'), findsNothing);
    expect(find.text('Inventaire'), findsNothing);
  });
}
