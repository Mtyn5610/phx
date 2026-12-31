import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:phoenix_app/build_identity.dart';
import 'package:phoenix_app/main.dart';
import 'widget_test.dart' show OfflineGuard;
import 'dart:io';

void main() {
  test('only full lower-case source IDs', () {
    final valid = 'ab' * 20;
    expect(displayRevision(valid), valid);
    for (final value in ['', '0' * 40, valid.toUpperCase(), '$valid\n', 'untrusted']) {
      expect(displayRevision(value), development);
    }
  });

  testWidgets('About is selectable and offline', (tester) async {
    final guard = OfflineGuard();
    await HttpOverrides.runWithHttpOverrides(() async {
      await tester.pumpWidget(const PhoenixApp());
      await tester.tap(find.byTooltip('درباره / About'));
      await tester.pumpAndSettle();
      expect(tester.widget<SelectableText>(find.byType(SelectableText)).data,
          displayRevision(sourceRevision));
      await tester.tap(find.text('بستن / Close'));
      await tester.pumpAndSettle();
      expect(find.byType(BuildIdentity), findsNothing);
    }, guard);
    expect(guard.attempts, 0);
  });
}
