import 'dart:io';
import '../lib/vault.dart';

Future<void> main(List<String> args) async {
  try {
    await withVaultCommit(File(args.first), () async {
      stdout.writeln('held');
      await stdout.flush();
      if (args.last == 'hold') stdin.readLineSync();
    });
  } on VaultBusy {
    stdout.writeln('busy');
  }
}
