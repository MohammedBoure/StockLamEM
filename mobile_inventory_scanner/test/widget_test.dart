// mobile_inventory_scanner/test/widget_test.dart

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:stocklam_inventory_scanner/main.dart';

void main() {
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
