// Test-only, loopback Core with synthetic data and a pipe instead of mail.
import 'dart:io';
import '../lib/phoenix_api.dart';

Future<void> main(List<String> args) async {
  final port = int.parse(args.single);
  final api = PhoenixApi('http://127.0.0.1:$port');
  const email = 'signup@example.org';
  await api.beginSignup(email);
  if (api.signedIn) throw StateError('Premature token');
  stdout.writeln('READY');
  final code = stdin.readLineSync()!;
  try {
    await api.finishSignup(email, 'x' * 43, 'synthetic password');
    throw StateError('Unexpected success');
  } on ApiException catch (e) {
    if (e.status != 400 || api.signedIn) rethrow;
  }
  await api.finishSignup(email, code, 'synthetic password');
  if (!api.signedIn || (await api.account())['email'] != email) throw StateError('Wrong session');
  api.signOut();
  try {
    await api.finishSignup(email, code, 'synthetic password');
    throw StateError('Replay accepted');
  } on ApiException catch (e) {
    if (e.status != 400 || api.signedIn) rethrow;
  }
}
