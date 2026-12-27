import 'dart:io';
import 'package:crypto/crypto.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:phoenix_app/build_identity.dart';
import 'package:phoenix_app/main.dart' as app;
import 'package:phoenix_app/mini_page.dart';
import '../test/mini_fixture.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('offline first visit', (tester) async {
    app.main();
    await tester.pumpAndSettle();
    Future<void> tap(Finder target) async {
      await tester.ensureVisible(target);
      await tester.pumpAndSettle();
      await tester.tap(target);
      await tester.pumpAndSettle(const Duration(milliseconds: 100),
          EnginePhase.sendSemanticsUpdate, const Duration(seconds: 30));
    }
    Future<void> back() async {
      await tester.pageBack();
      await tester.pumpAndSettle();
    }

    await tap(find.byTooltip('درباره / About'));
    expect(tester.widget<SelectableText>(find.byType(SelectableText)).data, displayRevision(sourceRevision));
    if (Platform.isWindows && Platform.environment['GITHUB_ACTIONS'] == 'true') {
      expect(sourceRevision, Platform.environment['EXPECTED_SOURCE']);
      expect(displayRevision(sourceRevision), isNot(development));
      debugPrint('OFFLINE_BUILD $sourceRevision');
    }
    await tap(find.text('بستن / Close'));
    await tap(find.text('پرسش آفلاین / Offline'));
    await tester.enterText(find.byType(TextField), '۳٫۵ ساعت به دقیقه');
    await tap(find.text('بررسی / Check'));
    expect(find.text('210 min'), findsOneWidget);
    debugPrint('OFFLINE_ROUTER OK');
    await back();
    await tap(find.text('محاسبه زمان آفلاین'));
    await tap(find.text('کارکرد روزانه'));
    await tap(find.text('درج نمونه'));
    expect(tester.widget<TextField>(find.byType(TextField)).controller!.text,
        '08:30-12:00\n13:00-17:15');
    await tap(find.text('محاسبه'));
    expect(find.text('7:45'), findsOneWidget);
    await tester.enterText(find.byType(TextField), '08:30-12:00\n11:59-17:15');
    await tester.pumpAndSettle();
    await tap(find.text('محاسبه'));
    expect(find.textContaining('سطر 2 — بازه‌ها هم‌پوشانی'), findsOneWidget);
    expect(find.text('7:45'), findsNothing);
    debugPrint('OFFLINE_TIME 7:45 overlap-row-2 OK');
    await back();
    await tap(find.text('تبدیل واحد / Units'));
    await tester.enterText(find.byType(TextField), '۲٫۵ کیلومتر به متر');
    await tap(find.text('تبدیل / Convert'));
    expect(find.text('2500 m'), findsOneWidget);
    debugPrint('OFFLINE_UNITS OK');
    await back();
    await tap(find.text('راهنمای محلی'));
    await tester.enterText(find.byType(TextField), 'کارکرد روزانه');
    await tester.pumpAndSettle();
    await tap(find.text('جست‌وجو / Search'));
    expect(find.text('phx2/phoenix-app/TIME_FA.md'), findsOneWidget);
    debugPrint('OFFLINE_GUIDE OK');
    await back();
    expect(find.text('ورود'), findsNothing);
    expect(find.text('بازیابی از فایل'), findsOneWidget);
    await tap(find.text('ذخیره محلی'));
    expect(find.text('ابتدا یادداشت محلی را وارد کنید.'), findsWidgets);
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();
    await tap(find.text('حساب کاربری'));
    await tap(find.text('ثبت‌نام با تأیید ایمیل / Verify email'));
    await tap(find.text('لغو'));
    await tap(find.text('حساب کاربری'));
    expect(find.text('ورود'), findsNothing);
    debugPrint('OFFLINE_VAULT_GUARD ACCOUNT_CANCEL OK');
    await tap(find.text('آزمایش Mini محلی'));
    expect(tester.widget<FilledButton>(find.byType(FilledButton)).onPressed, isNull);
    await tester.enterText(find.byType(TextField).first, '0' * 64);
    await tester.enterText(find.byType(TextField).last, 'سلام');
    await tester.pumpAndSettle();
    await tap(find.byType(Checkbox));
    final button = find.byType(FilledButton);
    if (Platform.isAndroid) {
      // The emulator harness presses Back only in DocumentsUI.
      await tap(button);
      expect(find.text('انتخاب فایل لغو شد.'), findsOneWidget);
      debugPrint('OFFLINE_PICKER_CANCEL OK');
      return;
    }
    if (!Platform.isWindows || Platform.environment['GITHUB_ACTIONS'] != 'true') return;
    final file = File('${Platform.environment['LOCALAPPDATA']}/Phoenix/mini.pmb');
    expect(file.existsSync(), isFalse);
    await tap(button);
    expect(find.text(missing), findsOneWidget);
    final bytes = syntheticMini();
    file.parent.createSync(recursive:true);
    file.createSync(exclusive:true);
    try {
      file.writeAsBytesSync(bytes);
      await tap(button);
      expect(find.text(rejected), findsOneWidget);
      await tester.enterText(find.byType(TextField).first, sha256.convert(bytes).toString());
      await tester.pumpAndSettle();
      final timer = Stopwatch()..start();
      await tap(button);
      expect(find.text('خروجی مدل: OK'), findsOneWidget);
      debugPrint('OFFLINE_MINI missing bad-hash OK elapsed-with-pumps-ms=${timer.elapsedMilliseconds} rss=${ProcessInfo.currentRss}');
    } finally {
      file.deleteSync();
    }
  });
}
