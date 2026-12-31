import 'dart:convert';
import 'dart:io';
import 'dart:math';
import 'package:cryptography/cryptography.dart';

class VaultCodec {
  static const maxBytes = 5 * 1024 * 1024;
  static const version = 2;
  static final _random = Random.secure();
  static List<int> _bytes(int length) => List<int>.generate(length, (_) => _random.nextInt(256));
  static final _aad = utf8.encode('Phoenix client vault v2');

  static Future<SecretKey> _key(String passphrase, List<int> salt, int ver) {
    if (passphrase.trim().isEmpty) throw const FormatException('Passphrase required');
    return Pbkdf2(macAlgorithm: Hmac.sha256(), iterations: ver == 1 ? 200000 : 600000, bits: 256)
        .deriveKey(secretKey: SecretKey(utf8.encode(passphrase)), nonce: salt);
  }

  Future<String> encrypt(Map<String, dynamic> state, String passphrase) async {
    final salt = _bytes(16);
    final nonce = _bytes(12);
    final key = await _key(passphrase, salt, version);
    final box = await AesGcm.with256bits().encrypt(utf8.encode(jsonEncode(state)),
       secretKey: key, nonce: nonce, aad: _aad);
    final envelope = {'v': version, 'salt': base64.encode(salt),
      'nonce': base64.encode(nonce), 'ciphertext': base64.encode([...box.cipherText, ...box.mac.bytes])};
    final result = base64.encode(utf8.encode(jsonEncode(envelope)));
    if (result.length > maxBytes) throw const FormatException('Vault too large');
    return result;
  }

  Future<Map<String, dynamic>> decrypt(String blob, String passphrase) async {
    if (blob.isEmpty || blob.length > maxBytes) throw const FormatException('Invalid vault size');
    final envelope = jsonDecode(utf8.decode(base64.decode(blob)));
    if (envelope is! Map<String, dynamic>) throw const FormatException('Invalid vault envelope');
    final ver = envelope['v'] ?? 1;
    if (ver is! int || (ver != 1 && ver != version)) throw const FormatException('Unsupported vault version');
    final salt = base64.decode(envelope['salt'] as String);
    final nonce = base64.decode(envelope['nonce'] as String);
    final data = base64.decode(envelope['ciphertext'] as String);
    if (salt.length != 16 || nonce.length != 12 || data.length < 16) {
      throw const FormatException('Invalid encryption framing');
    }
    final key = await _key(passphrase, salt, ver);
    final box = SecretBox(data.sublist(0, data.length - 16), nonce: nonce,
        mac: Mac(data.sublist(data.length - 16)));
    final plain = await AesGcm.with256bits().decrypt(box, secretKey: key,
        aad: ver == 1 ? const [] : _aad);
    final state = jsonDecode(utf8.decode(plain));
    if (state is! Map<String, dynamic>) throw const FormatException('Invalid state');
    return state;
  }

  Future<String> fingerprint(String encrypted) async {
    final hash = await Sha256().hash(utf8.encode(encrypted));
    return hash.bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();
  }
}

class VaultDestinationChanged implements Exception {}

class VaultBusy implements Exception {}

// The app writes on one isolate. POSIX byte locks alone do not exclude
// another async operation in the same process.
bool _committing = false;

Future<void> withVaultCommit(File file, Future<void> Function() commit) async {
  if (_committing || file.path.toLowerCase().endsWith('.phoenix-lock')) {
    throw VaultBusy();
  }
  _committing = true;
  try {
    final sidecar = File('${file.path}.phoenix-lock');
    if (await Link(sidecar.path).exists()) throw VaultBusy();
    final handle = await sidecar.open(mode: FileMode.append);
    try {
      try {
        await handle.lock(FileLock.exclusive, 0, 1);
      } on FileSystemException {
        throw VaultBusy();
      }
      await commit();
    } finally {
      await handle.close();
    }
  } finally {
    _committing = false;
  }
}

class LocalVaultFile {
  final File file;
  LocalVaultFile(this.file);

  Future<String?> read() async {
    if (!await file.exists()) return null;
    final size = await file.length();
    if (size == 0 || size > VaultCodec.maxBytes) throw const FormatException('Invalid vault file');
    final content = await file.openRead(0, size).transform(ascii.decoder).join();
    if (content.length != size) throw const FormatException('Incomplete vault');
    return content;
  }

  // Absence is a version too. Do not follow a link during restore.
  Future<String?> _snapshot() async {
    final type = await FileSystemEntity.type(file.path, followLinks: false);
    if (type == FileSystemEntityType.notFound) return null;
    if (type != FileSystemEntityType.file) throw VaultDestinationChanged();
    final content = await read();
    if (content == null) throw VaultDestinationChanged();
    return content;
  }

  Future<void> write(String encrypted, {bool Function()? active,
      ({String? previous})? versionGuard}) async {
    if (encrypted.isEmpty || encrypted.length > VaultCodec.maxBytes) {
      throw const FormatException('Invalid encrypted vault');
    }
    await file.parent.create(recursive: true);
    final staging = await file.parent.createTemp('.phoenix-vault-');
    final tmp = File('${staging.path}/vault.enc');
    try {
      await tmp.writeAsString(encrypted, flush: true);
      await withVaultCommit(file, () async {
        if (versionGuard != null && await _snapshot() != versionGuard.previous) {
          throw VaultDestinationChanged();
        }
        if (active != null && !active()) throw StateError('Vault locked');
        await tmp.rename(file.path);
      });
    } finally {
      try {
        await staging.delete(recursive: true);
      } on FileSystemException {
        // A cleanup failure cannot undo a committed rename. Only ciphertext was staged.
      }
    }
  }
}

// Accept only the two wire encodings emitted by our Python and Dart writers.
Future<void> verifyPortable(String blob, String password) async {
  if (blob.isEmpty || blob.length > VaultCodec.maxBytes) throw const FormatException();
  final bytes = base64.decode(blob);
  if (base64.encode(bytes) != blob) throw const FormatException();
  final raw = ascii.decode(bytes);
  if (raw.contains('[') || raw.lastIndexOf('{') != 0) throw const FormatException();
  final env = jsonDecode(raw) as Map<String, dynamic>;
  if (env.keys.join('|') != 'v|salt|nonce|ciphertext' || env['v'] != 2) {
    throw const FormatException();
  }
  final compact = jsonEncode(env);
  if (raw != compact && raw != compact.replaceAll(':', ': ').replaceAll(',', ', ')) {
    throw const FormatException();
  }
  for (final name in ['salt', 'nonce', 'ciphertext']) {
    final value = env[name] as String;
    if (base64.encode(base64.decode(value)) != value) throw const FormatException();
  }
  validateRecoveryState(await VaultCodec().decrypt(blob, password));
}

void validateRecoveryState(Map<String, dynamic> state) {
  final facts = state.containsKey('facts') ? state['facts'] : const [];
  if ((state.containsKey('preferences') && state['preferences'] is! Map) ||
      facts is! List || facts.any((item) => item is! Map ||
          item['category'] is! String || item['content'] is! String)) {
    throw const FormatException('Invalid vault metadata');
  }
  final history = state['history'];
  if (history is! List || history.any((t) => t is! Map || t['content'] is! String)) {
    throw const FormatException();
  }
}

Future<bool> restorePortable(LocalVaultFile target, String blob, String password,
    Future<bool> Function() confirm, {bool Function()? active}) async {
  await verifyPortable(blob, password);
  final previous = await target._snapshot();
  if (active != null && !active()) return false;
  if (previous != null && !await confirm()) return false;
  if (active != null && !active()) return false;
  await target.write(blob, active: active, versionGuard: (previous: previous,));
  return true;
}
