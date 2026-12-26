import 'dart:convert';
import 'dart:ffi';
import 'dart:io';
import 'dart:isolate';
import 'dart:typed_data';
import 'package:crypto/crypto.dart';
import 'package:ffi/ffi.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

typedef _Native = Int32 Function(Pointer<Uint8>, Int32, Pointer<Int32>, Int32, Pointer<Int32>, Int32);
typedef _Call = int Function(Pointer<Uint8>, int, Pointer<Int32>, int, Pointer<Int32>, int);

const missing = 'فایل محلی Mini پیدا نشد.';
const rejected = 'بسته یا اثرانگشت نامعتبر است.';
const incomplete = 'پاسخ کامل و معتبر تولید نشد.';
final _unsafe = RegExp(r'[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff\ufffd]');

String inferMini(Uint8List data, String pin, String question, bool fa, DynamicLibrary library) {
  if (data.length != 880132 || sha256.convert(data).toString() != pin ||
      ascii.decode(data.sublist(0, 4), allowInvalid: true) != 'PMB1') return rejected;
  if (question.trim().isEmpty || question.length > 96 || _unsafe.hasMatch(question) ||
      question.replaceAll(' ', '').contains(RegExp(r'\s|\u0085'))) return 'پرسش کوتاه و تک‌خطی بنویسید.';
  final prompt = fa ? 'کاربر: $question\nدستیار: ' : 'User: $question\nAssistant: ';
  final pieces = RegExp(r'\s+|\S+').allMatches(prompt)
      .map((m) => utf8.encode(m[0]!).toList()).toList();
  final bytes = ByteData.sublistView(data);
  final table = <int,List<int>>{for (var i=0;i<256;i++) i:[i]};
  final seen = <int>{};
  for (var i=0;i<254;i++) {
    final a = bytes.getUint16(4+i*4, Endian.little);
    final b = bytes.getUint16(6+i*4, Endian.little);
    if (!table.containsKey(a) || !table.containsKey(b) || !seen.add(a*512+b)) return rejected;
    final expansion = [...table[a]!, ...table[b]!];
    if (expansion.length > 1024) return rejected;
    table[i+258] = expansion;
    for (final piece in pieces) {
      for (var j=0;j+1<piece.length;j++) {
        if (piece[j]==a && piece[j+1]==b) {
          piece[j]=i+258;
          piece.removeAt(j+1);
        }
      }
    }
  }
  final ids = [256, ...pieces.expand((p)=>p)];
  if (ids.length > 128) return 'پرسش را کوتاه‌تر کنید.';
  final call = library.lookupFunction<_Native,_Call>('phoenix_mini_v1');
  return using((arena) {
    final weights = arena<Uint8>(879112);
    weights.asTypedList(879112).setRange(0,879112,data,1020);
    final input = arena<Int32>(ids.length);
    input.asTypedList(ids.length).setAll(0,ids);
    final out = arena<Int32>(16);
    final n = call(weights,879112,input,ids.length,out,16);
    if (n == -2) return 'زمان اجرای مدل تمام شد.';
    if (n < 0 || n > 16) return rejected;
    if (n < 2 || out[n-1]!=257) return incomplete;
    final result = <int>[];
    for (var i=0;i<n-1;i++) {
      final part = table[out[i]];
      if (part == null || result.length+part.length>512) return incomplete;
      result.addAll(part);
    }
    final text = utf8.decode(result, allowMalformed:true);
    return _unsafe.hasMatch(text) || text.trim().isEmpty ? incomplete : 'خروجی مدل: $text';
  });
}

String _local(String pin, String question, bool fa) {
  final dir = Platform.environment['LOCALAPPDATA'];
  if (dir == null || !RegExp(r'^[a-f0-9]{64}$').hasMatch(pin)) return rejected;
  final file = File('$dir/Phoenix/mini.pmb');
  if (FileSystemEntity.typeSync(file.path, followLinks:false)!=FileSystemEntityType.file) return missing;
  final handle = file.openSync();
  try {
    if (handle.lengthSync()!=880132) return rejected;
    final data = handle.readSync(880133);
    final dll = DynamicLibrary.open('${File(Platform.resolvedExecutable).parent.path}/phoenix_mini.dll');
    try {
      return inferMini(data,pin,question,fa,dll);
    } finally {
      dll.close();
    }
  } finally {
    handle.closeSync();
  }
}

Future<String> _worker(String pin,String question,bool fa) =>
    Isolate.run(() => _local(pin,question,fa));

Future<String> _android(String pin, String question, bool fa) async {
  if (!RegExp(r'^[a-f0-9]{64}$').hasMatch(pin)) return rejected;
  const channel = MethodChannel('phoenix/mini');
  final data = await channel.invokeMethod<Uint8List>('pick');
  if (data == null) return 'انتخاب فایل لغو شد.';
  if (data.length != 880132) return rejected;
  return Isolate.run(() {
    final lib = DynamicLibrary.open('libphoenix_mini.so');
    try {
      return inferMini(data, pin, question, fa, lib);
    } finally {
      lib.close();
    }
  });
}

class MiniPage extends StatefulWidget {
  const MiniPage({super.key, this.android});
  final bool? android;
  @override
  State<MiniPage> createState() => _MiniPageState();
}

class _MiniPageState extends State<MiniPage> {
  bool get android => widget.android ?? Platform.isAndroid;
  bool busy=false, consent=false, fa=true;
  String pin='', question='', result='';
  Future<void> run() async {
    if (busy || !consent) return;
    setState(() {busy=true; result='';});
    String reply;
    try {
      reply = android ? await _android(pin.trim(),question,fa)
                      : await _worker(pin.trim(),question,fa);
    } on PlatformException catch (error) {
      reply = switch (error.code) {
        'timeout' => 'مهلت خواندن بسته تمام شد.',
        'busy' => 'خواندن بسته قبلی هنوز پایان نیافته است.',
        'invalid' => rejected,
        _ => 'انتخاب فایل ممکن نشد.',
      };
    } catch (_) {
      reply='خواندن فایل یا اجرای کتابخانهٔ محلی ممکن نشد.';
    }
    if (mounted) setState(() {result=reply; busy=false;});
  }

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: !busy,
    child: Scaffold(appBar: AppBar(title: const Text('Mini INT8')), body: ListView(
      padding: const EdgeInsets.all(20), children: [
        const Text('مدل عصبی آزمایشی، پاسخ قابل اعتماد نیست'),
        if (android)
          const Text('پس از تأیید، فایل شخصی mini.pmb را از حافظهٔ محلی انتخاب کنید.')
        else
          const Text(r'%LOCALAPPDATA%\Phoenix\mini.pmb', textDirection: TextDirection.ltr),
        TextField(enabled: !busy, maxLength:64, textDirection:TextDirection.ltr,
          decoration:const InputDecoration(labelText:'SHA-256 بستهٔ خودتان'),onChanged:(v)=>pin=v),
        SwitchListTile(title:const Text('پرسش فارسی / English when off'),value:fa,
          onChanged:busy?null:(v)=>setState(()=>fa=v)),
        TextField(enableSuggestions:false, autocorrect:false, enabled: !busy, maxLength:96, decoration:const InputDecoration(labelText:'پرسش محلی'),
          onChanged:(v)=>question=v),
        CheckboxListTile(title:const Text('این مدل را خودم آموزش داده‌ام و اجرای محلی را می‌پذیرم'),
          value:consent,onChanged:busy?null:(v)=>setState(()=>consent=v==true)),
        FilledButton(onPressed:consent && !busy ? run : null,child:const Text('اجرای آزمایشی')),
        if (busy) const LinearProgressIndicator(),
        SelectableText(result),
      ])));
}
