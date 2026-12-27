import 'dart:convert';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:phoenix_app/main.dart';
import 'package:phoenix_app/unit_skill.dart';

import 'widget_test.dart' show OfflineGuard;

void main() {
  const path = 'assets/units_v1.json';
  final bytes = File(path).readAsBytesSync();
  test('offline conversions agree with the shared contract', () {
    final table = UnitTable(utf8.decode(bytes));
    for (final row in jsonDecode(File('test/unit_cases.json').readAsStringSync()) as List) {
      expect(table.convert(row[0]), row[1], reason: row[0]);
    }
    expect(table.convert('${' ' * 160}1 m to cm'), isNull);
  });

  testWidgets('home conversion by keyboard and invalidation by touch', (tester) async {
    tester.binding.defaultBinaryMessenger.setMockMessageHandler('flutter/assets', (message) async {
      final key = utf8.decode(message!.buffer.asUint8List(message.offsetInBytes, message.lengthInBytes));
      return key == path ? ByteData.sublistView(bytes) : null;
    });
    final guard = OfflineGuard();
    await HttpOverrides.runWithHttpOverrides(() async {
      await tester.pumpWidget(const PhoenixApp());
      await tester.tap(find.text('تبدیل واحد / Units'));
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField), '32 F to C');
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      expect(find.text('0 C'), findsOneWidget);
      await tester.enterText(find.byType(TextField), '1 kg to h');
      await tester.pump();
      expect(find.text('0 C'), findsNothing);
      await tester.tap(find.text('تبدیل / Convert'));
      await tester.pumpAndSettle();
      expect(find.textContaining('Invalid conversion'), findsOneWidget);
    }, guard);
    expect(guard.attempts, 0);
  });
}
