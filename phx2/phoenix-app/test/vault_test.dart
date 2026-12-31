import 'dart:io';
import 'package:flutter_test/flutter_test.dart';
import 'package:phoenix_app/vault.dart';

void checkCommitFiles(Directory directory, File target) {
  final lock = File('${target.path}.phoenix-lock');
  expect(lock.lengthSync(), 0);
  expect(directory.listSync().map((entry) => entry.path),
      unorderedEquals([target.path, lock.path]));
}

void main() {
  test('decrypts Python v2 fixture and rejects wrong passphrase', () async {
    // Synthetic fixture encrypted using Python AESGCM + PBKDF2, no user data.
    const fixture = 'eyJ2IjogMiwgInNhbHQiOiAiQUFFQ0F3UUZCZ2NJQ1FvTERBME9Edz09IiwgIm5vbmNlIjogIkFBRUNBd1FGQmdjSUNRb0wiLCAiY2lwaGVydGV4dCI6ICJidXR3dUVmV3hucWJMT05SeXFwV3h6L0trTnhGMzRFK0FJZWdGNXFoaXVHWnVscHJMa3kxZEZJQ3pNRjNtRHdMelNNM1pEaz0ifQ==';
    final codec = VaultCodec();
    final data = await codec.decrypt(fixture, 'test-only native fixture');
    expect(data['history'][0]['content'], 'synthetic');
    await expectLater(codec.decrypt(fixture, 'wrong passphrase'), throwsA(anything));
    final encrypted = await codec.encrypt(data, 'test-only native fixture');
    expect(encrypted, isNot(fixture));
    expect(await codec.decrypt(encrypted, 'test-only native fixture'), data);
    expect((await codec.fingerprint(encrypted)).length, 64);
  }, timeout: const Timeout(Duration(minutes: 2)));

  test('failed rename preserves destination and cleans staging', () async {
    final dir = await Directory.systemTemp.createTemp('phoenix-rename-');
    try {
      final occupied = await Directory('${dir.path}/occupied').create();
      final marker = await File('${occupied.path}/marker').writeAsString('existing');
      final target = LocalVaultFile(File(occupied.path));
      await expectLater(target.write('synthetic-envelope'), throwsA(isA<FileSystemException>()));
      expect(await marker.readAsString(), 'existing');
      checkCommitFiles(dir, target.file);
    } finally {
      await dir.delete(recursive: true);
    }
  });

  test('local file contains only supplied encrypted envelope', () async {
    final dir = await Directory.systemTemp.createTemp('phoenix-test-');
    try {
      final vault = LocalVaultFile(File('${dir.path}/vault.enc'));
      expect(await vault.read(), isNull);
      await vault.write('synthetic-encrypted-envelope');
      expect(await vault.read(), 'synthetic-encrypted-envelope');
      checkCommitFiles(dir, vault.file);
    } finally { await dir.delete(recursive:true); }
  });
}
