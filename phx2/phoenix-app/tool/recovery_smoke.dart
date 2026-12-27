import 'dart:io';
import '../lib/vault.dart';

Future<void> main(List<String> args) async {
  const password = 'synthetic فقط';
  final codec = VaultCodec();
  final target = LocalVaultFile(File('${args.first}/fresh.enc'));
  final source = (await LocalVaultFile(File('${args.first}/export.enc')).read())!;
  Future<bool> deny() async => false;
  if (!await restorePortable(target, source, password, deny)) throw StateError('fresh');
  final state = await codec.decrypt((await target.read())!, password);
  if (state['history'][0]['content'] != 'نمونه') throw StateError('history');
  for (final name in ['preferences', 'facts']) {
    final malformed = await LocalVaultFile(File('${args.first}/$name')).read();
    var prompted = false;
    try {
      await restorePortable(target, malformed!, password, () async {
        prompted = true;
        return true;
      });
      throw StateError('invalid metadata accepted');
    } on FormatException {
      if (prompted || await target.read() != source) throw StateError('unsafe restore');
    }
  }
  final other = await codec.encrypt(state, password);
  var active = true;
  final stale = await restorePortable(target, other, password, () async {
    active = false; // Lock while confirmation is visible.
    return true;
  }, active: () => active);
  if (stale || active || await target.read() != source) throw StateError('stale consent');
  try {
    await target.write(other, active: () => false);
    throw Exception('stale write');
  } on StateError {
    if (await target.read() != source) throw StateError('late replace');
  }
  if (await restorePortable(target, other, password, deny)) throw StateError('cancel');
  for (final pair in [(other, 'wrong'), ('${other}!', password)]) {
    var failed = false;
    try {
      await restorePortable(target, pair.$1, pair.$2, () async => true);
    } catch (_) {
      failed = true;
    }
    if (!failed || await target.read() != source) throw StateError('preservation');
  }
  if (!await restorePortable(target, other, password, () async => true)) throw StateError('replace');
}
