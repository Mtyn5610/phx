import 'dart:io';

Future<void> main(List<String> args) async {
  final handle = await File(args.first).open(mode: FileMode.append);
  try {
    try {
      await handle.lock(FileLock.exclusive, 0, 1);
    } on FileSystemException {
      stdout.writeln('busy');
      return;
    }
    stdout.writeln('held');
    await stdout.flush();
    if (args.last == 'hold') stdin.readLineSync();
  } finally {
    await handle.close();
  }
}
