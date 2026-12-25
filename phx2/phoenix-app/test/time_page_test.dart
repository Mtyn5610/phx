import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:phoenix_app/main.dart';

void main() {
  testWidgets('home to offline time calculation with no account', (tester) async {
    await tester.pumpWidget(const PhoenixApp());
    Future<void> tap(String label) async {
      final target = find.text(label);
      await tester.ensureVisible(target);
      await tester.tap(target);
      await tester.pumpAndSettle();
    }

    await tap('محاسبه زمان آفلاین');
    expect(find.text('محاسبه قطعی'), findsOneWidget);
    expect(Directionality.of(tester.element(find.text('محاسبه قطعی'))), TextDirection.rtl);
    await tap('درج نمونه');
    await tap('محاسبه');
    expect(find.text('7:45'), findsOneWidget);
    await tester.enterText(find.byType(TextField), '۸:۳۰-۱۲:۰۰\n11:59-13:00');
    await tester.pumpAndSettle();
    expect(find.text('7:45'), findsNothing);
    await tap('محاسبه');
    expect(find.textContaining('سطر 2'), findsOneWidget);
    await tap('جمع مدت‌ها');
    expect(find.textContaining('سطر 2'), findsNothing);
    await tester.enterText(find.byType(TextField), '۲۳:۳۰ + 2:15');
    await tester.pumpAndSettle();
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pumpAndSettle();
    expect(find.text('25:45'), findsOneWidget);
    await tap('پاک کردن');
    expect(find.text('25:45'), findsNothing);
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.text('حساب کاربری'), findsOneWidget);
  });
}
