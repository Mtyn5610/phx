import 'dart:async';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:phoenix_app/main.dart';
import 'package:phoenix_app/vault.dart';

class _Storage extends LocalVaultFile {
  _Storage() : super(File('unused'));
  @override
  Future<String?> read() async => 'synthetic';
}

class _Delayed extends VaultCodec {
  final pending = Completer<Map<String, dynamic>>();
  bool started = false;
  @override
  Future<Map<String, dynamic>> decrypt(String blob, String passphrase) {
    started = true;
    return pending.future;
  }

  void finish() => pending.complete({
    'history': [{'content': 'synthetic note'}],
  });
}

void main() {
  Future<void> start(WidgetTester tester, _Delayed codec,
      {Future<Uint8List?> Function()? picker}) async {
    await tester.binding.setSurfaceSize(const Size(800, 1400));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(MaterialApp(home: PhoenixHome(
      storage: _Storage(), vaultCodec: codec, pickBackup: picker)));
    await tester.enterText(find.byType(TextField).first, 'test phrase');
  }

  Future<void> press(WidgetTester tester, String text) async {
    await tester.tap(find.text(text));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 400));
  }

  Future<void> background(WidgetTester tester) async {
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    await tester.pump();
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pump();
  }

  void empty(WidgetTester tester) {
    final fields = tester.widgetList<TextField>(find.byType(TextField));
    expect(fields.length, 2);
    for (final field in fields) {
      expect(field.controller!.text, isEmpty);
    }
  }

  testWidgets('loaded note locks immediately, draft lock can be cancelled', (tester) async {
    await start(tester, _Delayed()..finish());
    await press(tester, 'خواندن محلی');
    expect(find.text('synthetic note'), findsOneWidget);
    await press(tester, 'قفل خزانه');
    empty(tester);
    await tester.enterText(find.byType(TextField).last, 'draft');
    await press(tester, 'قفل خزانه');
    await press(tester, 'لغو');
    expect(find.text('draft'), findsOneWidget);
    await background(tester);
    empty(tester);
  });

  for (final mode in ['manual', 'background', 'dispose']) {
    testWidgets('late decryption after $mode cannot reveal text', (tester) async {
      final codec = _Delayed();
      await start(tester, codec);
      await press(tester, 'خواندن محلی');
      expect(codec.started, isTrue);
      if (mode == 'manual') {
        await press(tester, 'قفل خزانه');
      } else if (mode == 'background') {
        await background(tester);
      } else {
        await tester.pumpWidget(const SizedBox());
      }
      codec.finish();
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      if (mode != 'dispose') empty(tester);
    });
  }

  for (final cancel in [true, false]) {
    testWidgets('picker pause and return, cancelled=$cancel', (tester) async {
      final result = Completer<Uint8List?>();
      await start(tester, _Delayed(), picker: () => result.future);
      await press(tester, 'بازیابی از فایل');
      await background(tester);
      result.complete(cancel ? null : Uint8List.fromList([65]));
      await tester.pumpAndSettle();
      empty(tester);
      expect(find.text('ادامهٔ بازیابی'), cancel ? findsNothing : findsOneWidget);
      await press(tester, 'قفل خزانه');
      expect(find.text('ادامهٔ بازیابی'), findsNothing);
    });
  }
}
