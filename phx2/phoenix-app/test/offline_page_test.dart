import 'dart:convert';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:phoenix_app/main.dart';
import 'package:phoenix_app/offline_page.dart';
import 'package:phoenix_app/unit_skill.dart';
import 'widget_test.dart' show OfflineGuard;

void main() {
  final assets = {
    for (final path in ['assets/units_v1.json', 'assets/guide_v1.json'])
      path: File(path).readAsBytesSync(),
  };
  test('shared offline routing contract', () {
    final router = OfflineRouter(UnitTable(utf8.decode(assets.values.first)),
        jsonDecode(utf8.decode(assets.values.last)));
    for (final row in jsonDecode(File('test/offline_cases.json').readAsStringSync()) as List) {
      final item = router.route(row[0]);
      expect(item['skill'], row[1], reason: row[0]);
      final key = row[1] == 'guide' ? 'path' : row[1] == null ? 'error' : 'answer';
      expect(item[key], row[2], reason: row[0]);
      if (row[1] == null) expect(item['answer'], isNull);
    }
    expect(router.route('a' * 4097)['error'], 'input_too_large');
  });

  testWidgets('one offline field routes, clears stale answers and refuses mixed requests', (tester) async {
    tester.binding.defaultBinaryMessenger.setMockMessageHandler('flutter/assets', (message) async {
      final key = utf8.decode(message!.buffer.asUint8List(message.offsetInBytes, message.lengthInBytes));
      final data = assets[key];
      return data == null ? null : ByteData.sublistView(data);
    });
    final guard = OfflineGuard();
    await HttpOverrides.runWithHttpOverrides(() async {
      await tester.pumpWidget(const PhoenixApp());
      await tester.tap(find.text('پرسش آفلاین / Offline'));
      await tester.pumpAndSettle();
      Future<void> ask(String text) async {
        await tester.enterText(find.byType(TextField), text);
        await tester.pump();
        await tester.tap(find.text('بررسی / Check'));
        await tester.pumpAndSettle();
      }
      await ask('کارکرد: ۸:۰۰ تا ۱۲:۱۰');
      expect(find.text('4:10'), findsOneWidget);
      await ask('2 km to m');
      expect(find.text('2000 m'), findsOneWidget);
      await ask('guide: features');
      expect(find.text('phx2/phoenix-app/README.md'), findsOneWidget);
      await ask('guide: privacy or vault');
      expect(find.textContaining('Try one'), findsOneWidget);
      expect(find.text('phx2/phoenix-app/README.md'), findsNothing);
    }, guard);
    expect(guard.attempts, 0);
  });
}
