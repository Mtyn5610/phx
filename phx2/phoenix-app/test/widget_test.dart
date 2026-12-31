import 'dart:io';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:phoenix_app/main.dart';

class OfflineGuard extends HttpOverrides {
  int attempts = 0;

  @override
  HttpClient createHttpClient(SecurityContext? context) {
    attempts++;
    throw StateError('Unexpected network client');
  }
}

void main() {
  testWidgets('compact cold start exposes only local fields until opt-in', (tester) async {
    await tester.binding.setSurfaceSize(const Size(320, 560));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final offline = OfflineGuard();
    await HttpOverrides.runWithHttpOverrides(() async {
      await tester.pumpWidget(const PhoenixApp());
      expect(find.text('فونیکس | Phoenix'), findsOneWidget);
      expect(find.text('محاسبه زمان آفلاین').hitTestable(), findsOneWidget);
      expect(find.text('راهنمای محلی').hitTestable(), findsOneWidget);
      expect(find.text('خزانه شخصی رمزنگاری‌شده'), findsOneWidget);
      expect(find.byType(TextField), findsNWidgets(2));
      expect(find.text('ارسال بکاپ به سرور'), findsNothing);
      expect(find.byKey(const Key('status')), findsOneWidget);
      final account = find.text('حساب کاربری');
      await tester.ensureVisible(account);
      await tester.tap(account);
      await tester.pumpAndSettle();
      expect(find.text('ارسال بکاپ به سرور'), findsOneWidget);
      expect(find.text('ورود'), findsOneWidget);
      expect(tester.takeException(), isNull);
    }, offline);
    expect(offline.attempts, 0);
  });
}
