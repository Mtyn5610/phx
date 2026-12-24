import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:phoenix_app/main.dart';
import 'package:phoenix_app/phoenix_theme.dart';

void main() {
  test('Phoenix dark palette keeps primary action contrast', () {
    final theme = PhoenixTheme.dark;
    expect(theme.brightness, Brightness.dark);
    expect(theme.scaffoldBackgroundColor, PhoenixTheme.background);
    expect(theme.colorScheme.primary, PhoenixTheme.cyan);
    final foreground = theme.colorScheme.onPrimary.computeLuminance();
    final background = theme.colorScheme.primary.computeLuminance();
    expect((background + 0.05) / (foreground + 0.05), greaterThanOrEqualTo(4.5));
  });

  testWidgets('Owner-inspired theme retains app account controls', (tester) async {
    await tester.pumpWidget(const PhoenixApp());
    final appBar = tester.widget<AppBar>(find.byType(AppBar));
    expect(appBar.bottom, isNotNull);
    expect(find.text('حساب کاربری'), findsOneWidget);
    expect(find.byKey(const Key('status')), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
