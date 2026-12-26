import 'mini_fixture.dart';
import 'dart:ffi';
import 'dart:io';
import 'dart:typed_data';
import 'package:crypto/crypto.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:phoenix_app/mini_page.dart';

void main() {
  testWidgets('local Mini requires opt-in', (tester) async {
    await tester.pumpWidget(const MaterialApp(home:MiniPage()));
    expect(tester.widget<FilledButton>(find.byType(FilledButton)).onPressed,isNull);
    await tester.tap(find.byType(Checkbox));
    await tester.pumpAndSettle();
    expect(tester.widget<FilledButton>(find.byType(FilledButton)).onPressed,isNotNull);
  });

  testWidgets('Android picker cancellation and size failure', (tester) async {
    const channel = MethodChannel('phoenix/mini');
    final messenger = tester.binding.defaultBinaryMessenger;
    var calls = 0;
    messenger.setMockMethodCallHandler(channel, (call) async {
      expect(call.method, 'pick');
      expect(call.arguments, isNull);
      return ++calls == 1 ? null : Uint8List(1);
    });
    addTearDown(() => messenger.setMockMethodCallHandler(channel, null));
    await tester.pumpWidget(const MaterialApp(home: MiniPage(android:true)));
    await tester.enterText(find.byType(TextField).first, 'a' * 64);
    await tester.enterText(find.byType(TextField).last, 'سلام');
    await tester.ensureVisible(find.byType(Checkbox));
    await tester.tap(find.byType(Checkbox));
    await tester.pumpAndSettle();
    expect(calls, 0);
    for (final message in ['انتخاب فایل لغو شد.', rejected]) {
      await tester.ensureVisible(find.byType(FilledButton));
      await tester.pumpAndSettle();
      await tester.tap(find.byType(FilledButton));
      await tester.pumpAndSettle();
      expect(find.text(message), findsOneWidget);
    }
    expect(calls, 2);
  });

  final path = Platform.environment['PHOENIX_TEST_LIB'];
  test('Dart BPE and native greedy decode with synthetic weights', () {
    final lib = DynamicLibrary.open(path!);
    addTearDown(lib.close);
    final data = syntheticMini();
    final pin=sha256.convert(data).toString();
    expect(inferMini(data,pin,'سلام',true,lib),'خروجی مدل: OK');
    expect(inferMini(data,pin,'Hello',false,lib),'خروجی مدل: OK');
    expect(inferMini(data,'','Hello',false,lib),rejected);
    data[4]=255;
    data[5]=255;
    expect(inferMini(data,sha256.convert(data).toString(),'Hello',false,lib),rejected);
  },skip:path==null);
}
