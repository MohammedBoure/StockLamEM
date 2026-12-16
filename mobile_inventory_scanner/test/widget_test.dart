// mobile_inventory_scanner/test/widget_test.dart

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:stocklam_inventory_scanner/api_client.dart';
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
      'client_address': 'Jijel (جيجل) - Centre Ville (وسط المدينة)',
      'delivery_address': 'Taher (الطاهير) - Bazoul (بازول)',
      'item_count': 1,
      'total_ttc': 50000,
      'is_active': true,
      'created_by': 'Mobile',
      'items': const [],
    });
    expect(session.clientAddress, 'Jijel (جيجل) - Centre Ville (وسط المدينة)');
    expect(session.deliveryAddress, 'Taher (الطاهير) - Bazoul (بازول)');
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
