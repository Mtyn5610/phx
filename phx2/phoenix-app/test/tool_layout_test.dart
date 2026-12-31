import 'dart:convert';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:phoenix_app/main.dart';
import 'widget_test.dart' show OfflineGuard;

void main() {
  final assets = {
    for (final path in ['assets/units_v1.json', 'assets/guide_v1.json'])
      path: ByteData.sublistView(File(path).readAsBytesSync()),
  };
  for (final width in [320, 375, 768, 1024, 1440]) {
    for (final scale in [1.5, 2.0]) {
      testWidgets('offline round trips $width / $scale', (tester) async {
        // Cached loadString futures belong to the previous test's FakeAsync zone.
        for (final path in assets.keys) {
          rootBundle.evict(path);
        }
        tester.binding.defaultBinaryMessenger.setMockMessageHandler('flutter/assets', (message) async {
          return assets[utf8.decode(message!.buffer.asUint8List(message.offsetInBytes, message.lengthInBytes))];
        });
        await tester.binding.setSurfaceSize(Size(width.toDouble(), 760));
        addTearDown(() => tester.binding.setSurfaceSize(null));
        tester.platformDispatcher.textScaleFactorTestValue = scale;
        addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
        final guard = OfflineGuard();
        await HttpOverrides.runWithHttpOverrides(() async {
          await tester.pumpWidget(const PhoenixApp());
          Future<void> tap(String label) async {
            final target = find.text(label);
            await tester.ensureVisible(target);
            await tester.pumpAndSettle();
            await tester.tap(target);
            await tester.pumpAndSettle();
          }
          for (final (route, input, button, expected) in [
            ('پرسش آفلاین / Offline', '2 km to m', 'بررسی / Check', '2000 m'),
            ('محاسبه زمان آفلاین', '08:30-12:00\n13:00-17:15', 'محاسبه', '7:45'),
            ('راهنمای محلی', 'کارکرد روزانه', 'جست‌وجو / Search', 'phx2/phoenix-app/TIME_FA.md'),
            ('تبدیل واحد / Units', '32 F to C', '', '0 C'),
          ]) {
            await tap(route);
            final field = find.byType(TextField);
            expect(tester.getSize(field).width, lessThanOrEqualTo(680));
            await tester.enterText(field, input);
            await tester.pumpAndSettle();
            if (button.isEmpty) {
              await tester.testTextInput.receiveAction(TextInputAction.done);
              await tester.pumpAndSettle();
            } else {
              await tap(button);
            }
            await tester.ensureVisible(find.text(expected));
            await tester.pumpAndSettle();
            expect(find.bySemanticsLabel('نتیجه'), findsOneWidget);
            expect(tester.widget<Text>(find.text(expected)).textDirection, TextDirection.ltr);
            expect(tester.takeException(), isNull);
            await tester.pageBack();
            await tester.pumpAndSettle();
            expect(find.byKey(const Key('status')), findsOneWidget);
          }
        }, guard);
        expect(guard.attempts, 0);
      });
    }
  }
}
