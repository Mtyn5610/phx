import 'dart:convert';

class UnitTable {
  final _units = <String, List<dynamic>>{};

  UnitTable(String json) {
    for (final List<dynamic> row in jsonDecode(json) as List) {
      for (final name in [row[0] as String, ...(row[4] as String).split(' ')]) {
        _units[name] = row;
      }
    }
  }

  String? convert(String input) {
    if (input.length > 160 || utf8.encode(input).length > 160) return null;
    const digits = '۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩';
    final text = input.replaceAllMapped(RegExp('[۰-۹٠-٩]'),
        (m) => (digits.indexOf(m[0]!) % 10).toString())
        .replaceAll('٫', '.').replaceAll('−', '-')
        .replaceAll('ي', 'ی').replaceAll('ك', 'ک');
    final fields = text.split(RegExp(' +')).where((s) => s.isNotEmpty).toList();
    if (fields.length != 4 || !const ['to', 'به'].contains(fields[2])) return null;
    final src = _units[fields[1]];
    final dst = _units[fields[3]];
    if (src == null || dst == null || src[1] != dst[1]) return null;
    final value = fields.first;
    if (!RegExp(r'^[+-]?[0-9]{1,9}(?:\.[0-9]{1,6})?$').hasMatch(value)) return null;
    final parts = value.split('.');
    final fraction = parts.length == 2 ? parts.last : '';
    final amount = BigInt.parse(parts.first + fraction.padRight(6, '0'), radix: 10);
    // Table offsets are scaled by 10^6. Temperature base is nine times Kelvin.
    final base = amount * BigInt.from(src[2] as int) + BigInt.from(src[3] as int);
    if (base.isNegative) return null;
    final delta = base - BigInt.from(dst[3] as int);
    final divisor = BigInt.from(dst[2] as int);
    var rounded = delta.abs() ~/ divisor;
    if ((delta.abs() % divisor) * BigInt.two >= divisor) rounded += BigInt.one;
    final sign = delta.isNegative && rounded != BigInt.zero ? '-' : '';
    final digitsOut = rounded.toString().padLeft(7, '0');
    final cut = digitsOut.length - 6;
    final tail = digitsOut.substring(cut).replaceFirst(RegExp(r'0+$'), '');
    final decimal = tail.isEmpty ? '' : '.$tail';
    return '$sign${digitsOut.substring(0, cut)}$decimal ${dst.first}';
  }
}
