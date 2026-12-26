import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:phoenix_app/main.dart';
import 'package:phoenix_app/phoenix_api.dart';
import 'package:phoenix_app/signup_page.dart';

void main() {
  test('invalid start and cancelled completion never authenticate', () async {
    final response = Completer<Map<String,dynamic>>();
    final api = PhoenixApi('http://127.0.0.1:8080',transport:(method,uri,headers,body) async {
      if (uri.path.endsWith('/start')) return {'access_token':'invalid'};
      return response.future;
    });
    await expectLater(api.beginSignup('test@example.org'),throwsFormatException);
    final future = api.finishSignup('test@example.org','a'*43,'synthetic');
    api.signOut();
    response.complete({'access_token':'synthetic','token_type':'bearer'});
    await expectLater(future,throwsStateError);
    expect(api.signedIn,isFalse);
  });

  testWidgets('open and cancel from home without a request', (tester) async {
    await tester.pumpWidget(const PhoenixApp());
    final account = find.text('حساب کاربری');
    await tester.ensureVisible(account);
    await tester.tap(account);
    await tester.pumpAndSettle();
    final target = find.text('ثبت‌نام با تأیید ایمیل / Verify email');
    await tester.ensureVisible(target);
    await tester.tap(target);
    await tester.pumpAndSettle();
    await tester.tap(find.text('English'));
    await tester.pumpAndSettle();
    expect(find.text('Request code'),findsOneWidget);
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    expect(find.byType(SignupPage),findsNothing);
  });

  testWidgets('start sends email only, locks destination and never downgrades', (tester) async {
    final calls = <String>[];
    var now = DateTime.utc(2026);
    await tester.pumpWidget(MaterialApp(home:SignupPage(
      clock:()=>now,server:'https://example.org',email:'test@example.org',
      transport:(method,uri,headers,body) async {
        calls.add(uri.path);
        expect(headers.containsKey('Authorization'),isFalse);
        if (uri.path.endsWith('/start')) {
          expect(body,{'email':'test@example.org'});
          return {'status':'accepted'};
        }
        throw const ApiException(400);
      })));
    expect(calls,isEmpty);
    await tester.tap(find.text('درخواست کد'));
    await tester.pumpAndSettle();
    final fields=find.byType(TextField);
    expect(tester.widget<TextField>(fields.first).enabled,isFalse);
    expect(tester.widget<OutlinedButton>(find.byType(OutlinedButton)).onPressed,isNull);
    await tester.enterText(fields.at(2),'a'*43);
    await tester.enterText(fields.last,'synthetic password');
    await tester.ensureVisible(find.byType(FilledButton));
    await tester.tap(find.byType(FilledButton));
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(fields.at(2)).controller!.text,isEmpty);
    expect(tester.widget<TextField>(fields.last).controller!.text,isEmpty);
    expect(calls,['/auth/signup/start','/auth/signup/finish']);
    now = now.add(const Duration(seconds:61));
    await tester.pump(const Duration(seconds:1));
    expect(tester.widget<OutlinedButton>(find.byType(OutlinedButton)).onPressed,isNotNull);
    now = now.add(const Duration(minutes:10));
    await tester.pump(const Duration(seconds:1));
    expect(find.byType(TextField),findsNWidgets(2));
    expect(calls.length,2);
    await tester.pumpWidget(const SizedBox.shrink());
  });
}
