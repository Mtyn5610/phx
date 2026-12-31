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
  final second = LocalVaultFile(File(target.file.path));
  final newer = await codec.encrypt({
    ...state, 'preferences': {'language': 'fa'},
  }, password);
  Future<bool> saveDuringConfirmation() async {
    await second.write(newer);
    return true;
  }

  // Control: the old unconditional write after consent loses the second save.
  if (await saveDuringConfirmation()) await target.write(other);
  if (await second.read() != other) throw StateError('control');
  await target.write(source);
  try {
    await restorePortable(target, other, password, saveDuringConfirmation);
    throw StateError('stale restore accepted');
  } on VaultDestinationChanged {
    if (await second.read() != newer) throw StateError('newer save lost');
  }
  if (await restorePortable(target, other, password, deny) ||
      await second.read() != newer) throw StateError('cancel lost newer save');
  var wrongRejected = false;
  try {
    await restorePortable(target, other, 'wrong', () async => true);
  } catch (_) {
    wrongRejected = true;
  }
  if (!wrongRejected || await target.read() != newer) throw StateError('wrong password');
  try {
    await target.write(other, versionGuard: (previous: null,));
    throw StateError('new destination overwritten');
  } on VaultDestinationChanged {
    if (await second.read() != newer) throw StateError('new file lost');
  }
  try {
    await target.write(other, versionGuard: (previous: source,));
    throw StateError('stale save accepted');
  } on VaultDestinationChanged {
    if (await second.read() != newer) throw StateError('lost concurrent edit');
  }
  print('Dart control overwrote concurrent save; guarded restore preserved it');
  if (!await restorePortable(target, other, password, () async => true)) throw StateError('replace');
}
