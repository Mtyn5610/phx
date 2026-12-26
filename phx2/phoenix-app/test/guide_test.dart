import 'dart:convert';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:phoenix_app/guide_page.dart';
import 'package:phoenix_app/main.dart';

void main() {
  test('shared offline contract and independent evaluation', () {
    final data = jsonDecode(File('assets/guide_v1.json').readAsStringSync()) as GuideData;
    for (final file in ['guide_cases', 'guide_eval']) {
      var correct = 0;
      for (final pair in jsonDecode(File('test/$file.json').readAsStringSync()) as List) {
        final result = lookup(data, pair[0]);
        final actual = result['id'] ?? result['error'];
        if (file == 'guide_cases' || actual != 'clarify' || pair[1] == 'clarify') {
          expect(actual, pair[1], reason: pair[0]);
        }
        if (result['id'] == pair[1]) correct++;
      }
      if (file == 'guide_eval') expect(correct, 12);
    }
    expect(lookup(data, 'ش' * 257)['error'], 'invalid_input');
    expect(lookup({'version': 9}, 'help')['error'], 'guide_unavailable');
  });

  testWidgets('home to local source, ambiguity, selection and error', (tester) async {
    final bytes = File('assets/guide_v1.json').readAsBytesSync();
    tester.binding.defaultBinaryMessenger.setMockMessageHandler('flutter/assets', (message) async {
      final key = utf8.decode(message!.buffer.asUint8List(message.offsetInBytes, message.lengthInBytes));
      return key == 'assets/guide_v1.json' ? ByteData.sublistView(bytes) : null;
    });
    await tester.pumpWidget(const PhoenixApp());
    await tester.tap(find.text('راهنمای محلی'));
    await tester.pumpAndSettle();
    Future<void> ask(String text) async {
      await tester.enterText(find.byType(TextField), text);
      await tester.pump();
      await tester.tap(find.text('جست‌وجو / Search'));
      await tester.pumpAndSettle();
    }
    await ask('کارکرد روزانه');
    expect(find.text('phx2/phoenix-app/TIME_FA.md'), findsOneWidget);
    await ask('vault or privacy');
    expect(find.text('منبع / Source'), findsNothing);
    await tester.tap(find.text('Vault'));
    await tester.pumpAndSettle();
    expect(find.text('phx2/phoenix-client/VAULT.md'), findsOneWidget);
    await ask('../private');
    expect(find.textContaining('Invalid input'), findsOneWidget);
    expect(find.text('منبع / Source'), findsNothing);
  });
}
