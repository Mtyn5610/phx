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
    final data = Uint8List(880132);
    final view = ByteData.sublistView(data);
    data.setAll(0,'PMB1'.codeUnits);
    for (var i=0;i<254;i++) {
      view.setUint16(4+i*4,i,Endian.little);
    }
    // Decode token 258 as OK.
    data[4]=79;
    data[6]=75;
    data.setAll(1020,'PHM1'.codeUnits);
    view.setUint32(1024,512,Endian.little);
    // Identity residual layers. Tied embeddings map space -> OK -> EOS.
    for (final id in [32,258,257]) {
      view.setFloat32(1028+4*id,1,Endian.little);
    }
    const base=1028+512*4;
    data[base+128*32]=1;
    data[base+128*258]=2;
    data[base+128*258+1]=2;
    data[base+128*257+1]=6;
    for (var i=1;i<=128;i++) {
      view.setFloat32(data.length-4*i,1,Endian.little);
    }
    final pin=sha256.convert(data).toString();
    expect(inferMini(data,pin,'سلام',true,lib),'خروجی مدل: OK');
    expect(inferMini(data,pin,'Hello',false,lib),'خروجی مدل: OK');
    expect(inferMini(data,'','Hello',false,lib),rejected);
    data[4]=255;
    data[5]=255;
    expect(inferMini(data,sha256.convert(data).toString(),'Hello',false,lib),rejected);
  },skip:path==null);
}
