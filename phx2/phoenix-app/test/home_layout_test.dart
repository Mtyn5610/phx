import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:phoenix_app/main.dart';
import 'package:phoenix_app/time_page.dart';

void main() {
  for (final width in [320, 375, 768, 1024, 1440]) {
    for (final scale in [1.5, 2.0]) {
      testWidgets('home $width at $scale in both directions', (tester) async {
        await tester.binding.setSurfaceSize(Size(width.toDouble(), 720));
        addTearDown(() => tester.binding.setSurfaceSize(null));
        tester.platformDispatcher.textScaleFactorTestValue = scale;
        addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
        await tester.pumpWidget(const PhoenixApp());
        expect(find.byKey(const Key('tool-rail')),
            width >= 960 && width >= scale * 640 ? findsOneWidget : findsNothing);
        for (final rtl in [true, false]) {
          final time = find.text(rtl ? 'محاسبه زمان آفلاین' : 'Time calculator');
          expect(Directionality.of(tester.element(time)),
              rtl ? TextDirection.rtl : TextDirection.ltr);
          expect(tester.getSize(find.byKey(const Key('time-action'))).height,
              greaterThanOrEqualTo(48));
          expect(find.byType(TextField), findsNWidgets(2));
          expect(tester.takeException(), isNull);
          if (rtl) {
            await tester.tap(find.byKey(const Key('tool-language')));
            await tester.pumpAndSettle();
          }
        }
      });
    }
  }

  testWidgets('resizing keeps the same local editor', (tester) async {
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(const PhoenixApp());
    final editor = find.byType(TextField).last;
    final state = tester.state(editor);
    await tester.binding.setSurfaceSize(const Size(1200, 800));
    await tester.pumpAndSettle();
    expect(tester.state(editor), same(state));
    expect(tester.takeException(), isNull);
  });

  testWidgets('desktop tool has a semantic label and keyboard activation', (tester) async {
    await tester.binding.setSurfaceSize(const Size(1200, 800));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(const PhoenixApp());
    bool timeFocused() {
      final focus = FocusManager.instance.primaryFocus?.context;
      return focus != null && find.descendant(
        of: find.byKey(const Key('time-action')),
        matching: find.byElementPredicate((e) => e == focus),
        matchRoot: true,
      ).evaluate().isNotEmpty;
    }
    expect(find.bySemanticsLabel('محاسبه زمان آفلاین'), findsOneWidget);
    for (var i = 0; i < 12 && !timeFocused(); i++) {
      await tester.sendKeyEvent(LogicalKeyboardKey.tab);
      await tester.pumpAndSettle();
    }
    expect(timeFocused(), isTrue);
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle();
    expect(find.byType(TimePage), findsOneWidget);
  });
}
