import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:phoenix_app/main.dart';

void main() {
  testWidgets('Phoenix shows account and local vault UI without network', (tester) async {
    await tester.pumpWidget(const PhoenixApp());
    expect(find.text('فونیکس | Phoenix'), findsOneWidget);
    expect(find.text('حساب کاربری'), findsOneWidget);
    expect(find.byType(TextField), findsWidgets);
    expect(find.byKey(const Key('status')), findsOneWidget);
  });
}
